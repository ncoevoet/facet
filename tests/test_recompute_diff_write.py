"""``--recompute-average`` writes only the rows whose stored result differs, and decides each category once.

Private ``init_database`` databases: the pass touches the whole library.
"""
import json
import random
import sqlite3
from contextlib import closing

import numpy as np
import pytest

from config import PercentileNormalizer
from db.schema import init_database
from db.scoring_overrides import set_photo_scoring_override
from processing.scorer import SERVED_ROW_COLUMNS, Facet
from tests._write_log import log_writes, take_writes
from utils.histogram import pack_histogram, unpack_histogram

RESULT = ('aggregate', 'config_version', 'category', 'is_group_portrait', 'exposure_score')
PATHS = [f'/lib/{n:02d}.jpg' for n in range(24)]
GROUP, NO_HISTOGRAM, PLAIN = PATHS[0], PATHS[1], PATHS[2]


def _histogram(rng):
    channels = [np.array([rng.randrange(1, 5000) for _ in range(256)], dtype=np.float64) for _ in range(4)]
    return pack_histogram(*channels)


def _row(rng, path):
    faces = rng.choice([0, 1, 2, 5])
    return {
        'path': path, 'filename': path[-6:], 'aesthetic': rng.uniform(2, 9), 'comp_score': rng.uniform(2, 9),
        'face_count': faces, 'face_ratio': rng.uniform(0.05, 0.4) if faces else 0.0, 'is_group_portrait': int(faces >= 4),
        'tags': rng.choice(['landscape', 'street', 'food', '', None]), 'iso': 100, 'f_stop': 4.0,
        'shutter_speed': 0.01, 'mean_luminance': 0.5, 'raw_sharpness_variance': rng.uniform(10, 900),
        'raw_color_entropy': rng.uniform(3, 7), 'raw_eye_sharpness': rng.uniform(5, 90) if faces else None,
        'histogram_bimodality': rng.uniform(0, 2), 'histogram_data': _histogram(rng),
    }


@pytest.fixture
def library(tmp_path):
    """A connection to a library whose rows are all stored as the last recompute left them."""
    db_path, rng = str(tmp_path / 'library.db'), random.Random(5)
    init_database(db_path)
    rows = {path: _row(rng, path) for path in PATHS}
    rows[GROUP].update(face_count=5, face_ratio=0.3, is_group_portrait=0, tags='')
    rows[NO_HISTOGRAM].update(histogram_data=None, exposure_score=None)
    rows[PLAIN].update(face_count=0, face_ratio=0.0, is_group_portrait=0, tags='')
    with closing(sqlite3.connect(db_path)) as conn:
        columns = list(rows[PLAIN])
        for row in rows.values():
            conn.execute(f"INSERT INTO photos ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)})",
                         {column: row.get(column) for column in columns})
        conn.commit()
        log_writes(conn)
        yield _Library(db_path, conn, tmp_path)


class _Library:
    def __init__(self, db_path, conn, tmp_path):
        self.db_path, self.conn, self.config = db_path, conn, tmp_path / 'config.json'
        self.config.write_text('{}')

    def recompute(self):
        """One pass; returns the paths it wrote."""
        take_writes(self.conn)
        scorer = Facet(db_path=self.db_path, config_path=str(self.config), lightweight=True)
        normalizer = PercentileNormalizer(self.db_path, per_category=False)
        normalizer.compute_percentiles()
        scorer.update_all_aggregates(use_embeddings=False, normalizer=normalizer)
        return take_writes(self.conn)

    def results(self):
        return {row[0]: row[1:] for row in self.conn.execute(f"SELECT path, {', '.join(RESULT)} FROM photos")}

    def set(self, path, column, value):
        self.conn.execute(f'UPDATE photos SET {column} = ? WHERE path = ?', (value, path))
        self.conn.commit()


def test_a_second_pass_writes_nothing(library):
    assert library.recompute() == PATHS
    before = library.results()

    assert library.recompute() == []
    assert library.results() == before
    assert before[NO_HISTOGRAM][RESULT.index('exposure_score')] is None


@pytest.mark.parametrize('column, value', [
    ('aggregate', None), ('aggregate', 0.01),
    ('config_version', None), ('config_version', 'older'),
    ('category', None), ('category', 'street'),
    ('is_group_portrait', None), ('is_group_portrait', 1),
    ('exposure_score', None), ('exposure_score', 5.00001),
])
def test_each_stale_result_is_rewritten_alone(library, column, value):
    library.recompute()
    before = library.results()
    assert before[PLAIN][RESULT.index(column)] != value
    library.set(PLAIN, column, value)

    assert library.recompute() == [PLAIN]
    assert library.results() == before


def test_a_settings_change_stamps_every_row_with_its_version(library):
    library.recompute()
    before = library.results()
    library.config.write_text(json.dumps({'viewer': {'defaults': {'hide_bursts': False}}}))

    assert library.recompute() == PATHS
    after = library.results()
    version = RESULT.index('config_version')
    assert len({row[version] for row in after.values()} | {before[PLAIN][version]}) == 2
    assert {p: r[:version] + r[version + 1:] for p, r in after.items()} == {
        p: r[:version] + r[version + 1:] for p, r in before.items()}


def test_a_category_override_is_the_only_row_written(library):
    library.recompute()
    category = RESULT.index('category')
    assert library.results()[PLAIN][category] != 'macro'

    set_photo_scoring_override(library.db_path, PLAIN, category_override='macro', source='manual')
    assert library.recompute() == [PLAIN]
    assert library.results()[PLAIN][category] == 'macro'

    library.conn.execute('DELETE FROM photo_scoring_overrides')
    library.conn.commit()
    assert library.recompute() == [PLAIN]
    assert library.results()[PLAIN][category] != 'macro'


def test_the_category_is_decided_once_unless_the_group_flag_moves(library, monkeypatch):
    calls = []
    decide = Facet._determine_photo_category

    def spy(row, cfg):
        calls.append(row['path'])
        return decide(row, cfg)

    monkeypatch.setattr(Facet, '_determine_photo_category', staticmethod(spy))
    library.set(PLAIN, 'is_group_portrait', None)
    library.recompute()
    assert sorted(calls) == sorted([*PATHS, GROUP, PLAIN])
    # Stored as no group portrait, five faces today: the second answer is the one that counts.
    assert library.results()[GROUP][RESULT.index('category')] == 'group_portrait'


def test_the_results_are_those_of_an_unhurried_scorer(library):
    """Every row against the preparation and the scoring run one after the other, each on its own."""
    stored = {row['path']: row for row in _rows(library)}
    library.recompute()
    scorer = Facet(db_path=library.db_path, config_path=str(library.config), lightweight=True)
    normalizer = PercentileNormalizer(library.db_path, per_category=False)
    normalizer.compute_percentiles()
    for path, result in library.results().items():
        row = Facet.prepare_scoring_row(dict(stored[path]), scorer.config, normalizer)
        score, category = scorer.calculate_aggregate_logic(row)
        exposure = row['exposure_score']
        assert result == (round(score, 2), scorer.config.version_hash, category, row['is_group_portrait'],
                          None if exposure is None else round(exposure, 4))


def _rows(library):
    with closing(sqlite3.connect(library.db_path)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(f"SELECT {', '.join(SERVED_ROW_COLUMNS)} FROM photos")]


def _exposure_bin_by_bin(row):
    """The exposure formula, one bin at a time."""
    hist = unpack_histogram(row['histogram_data'])['luma']
    share = (hist / float(hist.sum())).tolist()
    mean = sum(i * share[i] for i in range(256)) / 255.0
    spread = (sum(((i / 255.0 - mean) ** 2) * share[i] for i in range(256)) ** 0.5) * 255.0
    shadows, highlights = sum(share[i] for i in range(30)), sum(share[i] for i in range(225, 256))
    clipping = 0 if row['is_silhouette'] else shadows * 4.0 + highlights * 5.0
    return max(0, min(10.0, 7.0 - abs(mean - 0.5) * 8 + min(4.0, spread / 20.0)
                      - max(0, row['histogram_bimodality'] - 1.0) * 0.6 - clipping))


def test_the_exposure_is_exactly_the_bin_by_bin_sum(tmp_path):
    rng = random.Random(9)
    cfg = Facet(db_path=str(tmp_path / 'x.db'), lightweight=True).config
    for n in range(200):
        peak, width = rng.uniform(0, 255), rng.uniform(4, 90)
        luma = np.exp(-((np.arange(256) - peak) ** 2) / (2 * width ** 2)) * rng.uniform(1, 90000)
        blob = pack_histogram(luma, luma, luma, luma) if n % 3 else luma.astype('<f4').tobytes()
        row = {'histogram_data': blob, 'histogram_bimodality': rng.uniform(0, 3), 'is_silhouette': n % 5 == 0}
        assert Facet.prepare_scoring_row(dict(row), cfg, None)['exposure_score'] == _exposure_bin_by_bin(row)
