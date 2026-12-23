"""``--compute-recommendations`` compares the averages of the stored categories.

Its advice is information only: ``--apply-recommendations`` writes nothing for it, and
the summary counts the same categories.
"""

import contextlib
import logging
import sqlite3
from types import SimpleNamespace

import pytest

import config.percentile_normalizer as normalizer_module
from config.percentile_normalizer import PercentileNormalizer
from config.scoring_config import ScoringConfig
from config_resolve import defaults_path
from db import get_connection
from db.schema import init_database
from tests.conftest import insert_photo

GROUP = 60          # the advice needs more than 50 photos of a category


def _add(conn, group, category, aggregate, face_ratio=0.0):
    for i in range(GROUP):
        insert_photo(conn, {'path': f'/advice/{group}/{i}.jpg', 'filename': f'{i}.jpg', 'category': category,
                            'aggregate': aggregate, 'face_ratio': face_ratio, 'face_count': int(face_ratio > 0)})


@pytest.fixture()
def library(tmp_path):
    """60 weak food photos and 60 strong portraits; their mean is 6.00."""
    path = str(tmp_path / 'library.db')
    init_database(path)
    with contextlib.closing(sqlite3.connect(path)) as conn, conn:
        _add(conn, 'food', 'food', 4.0)
        _add(conn, 'portrait', 'portrait', 8.0, face_ratio=0.2)
    return path


@pytest.fixture()
def cfg():
    return ScoringConfig(defaults_path(), validate=False)


def _recommendations(library, cfg, **options):
    return PercentileNormalizer(library).print_database_statistics(
        config=cfg, return_recommendations=True, **options)


def _advice(library, cfg):
    found = [r for r in _recommendations(library, cfg) if r['issue_type'] == 'category_imbalance']
    return ' | '.join(f"{r['description']} {r['explanation']}" for r in found)


def test_the_advice_names_the_stored_category(library, cfg):
    advice = _advice(library, cfg)
    assert f"food 4.00 (60 photos, bonus {cfg.get_weights('food')['bonus']})" in advice
    assert 'portrait 8.00 (60 photos' in advice
    assert '(6.00)' in advice
    assert 'default' not in advice


def test_photos_without_a_category_and_gone_photos_do_not_count(library, cfg):
    with contextlib.closing(sqlite3.connect(library)) as conn, conn:
        _add(conn, 'none', None, 10.0)
        _add(conn, 'gone', 'wildlife', 10.0)
        conn.execute("INSERT INTO photo_file_state (photo_path, state) "
                     "SELECT path, 'trashed' FROM photos WHERE category = 'wildlife'")
    advice = _advice(library, cfg)
    assert '(6.00)' in advice
    assert 'wildlife' not in advice


def test_the_distance_counts_the_same_below_and_above_the_mean(library, cfg):
    with contextlib.closing(sqlite3.connect(library)) as conn, conn:
        conn.execute("UPDATE photos SET aggregate = 5.4 WHERE category = 'food'")
        conn.execute("UPDATE photos SET aggregate = 6.6 WHERE category = 'portrait'")
        _add(conn, 'art', 'art', 6.0)
    advice = _advice(library, cfg)
    assert '2 of 3 categories' in advice
    assert 'food 5.40' in advice and 'portrait 6.60' in advice and 'art ' not in advice


def test_close_averages_give_no_advice(library, cfg):
    with contextlib.closing(sqlite3.connect(library)) as conn, conn:
        conn.execute("UPDATE photos SET aggregate = CASE category WHEN 'food' THEN 5.6 ELSE 6.4 END")
    assert _advice(library, cfg) == ''


@pytest.mark.parametrize('issue_type, location, offered', [
    ('metric_disagreement', 'scoring_config.json -> weights.food.color_percent', True),
    ('metric_disagreement', 'scoring_config.json -> weights', False),
    ('category_imbalance', 'Viewer', False),
])
def test_auto_apply_is_offered_only_for_a_proposal_that_names_a_key(
        library, cfg, caplog, monkeypatch, issue_type, location, offered):
    issue = {'issue_type': issue_type, 'description': 'd', 'estimated_impact': 'i', 'confidence': 'high',
             'priority': 1, 'proposals': [{'location': location, 'change': '10% -> 5%'}]}
    monkeypatch.setattr(PercentileNormalizer, '_analyze_scoring_issues', lambda *args, **kwargs: [issue])
    with caplog.at_level(logging.INFO, logger='facet.normalizer'):
        PercentileNormalizer(library).print_database_statistics(config=cfg)
    assert ('Auto-apply' in caplog.text) is offered
    assert ('Use --apply-recommendations' in caplog.text) is offered


def test_the_advice_is_never_applied(library, cfg, tmp_path, caplog):
    config_path = tmp_path / 'scoring_config.json'
    config_path.write_text('{}')
    with caplog.at_level(logging.INFO, logger='facet.normalizer'):
        recommendations = _recommendations(library, cfg)
        backup = PercentileNormalizer(library).apply_recommendations(
            recommendations, SimpleNamespace(config_path=str(config_path), version_hash='x'))
    assert 'category_imbalance' in {r['issue_type'] for r in recommendations}
    assert backup is None
    assert config_path.read_text() == '{}'
    assert 'Auto-apply' not in caplog.text


def test_the_summary_counts_the_stored_categories(library, cfg, caplog):
    with contextlib.closing(sqlite3.connect(library)) as conn, conn:
        _add(conn, 'none', None, 5.0)
        _add(conn, 'unscored', None, None)
        _add(conn, 'gone', 'wildlife', 10.0)
        conn.execute("INSERT INTO photo_file_state (photo_path, state) "
                     "SELECT path, 'trashed' FROM photos WHERE category = 'wildlife'")
    with caplog.at_level(logging.INFO, logger='facet.normalizer'):
        _recommendations(library, cfg, verbose=True)
    line = next(r.getMessage() for r in caplog.records if r.getMessage().startswith('  Categories: '))
    assert sorted(line.removeprefix('  Categories: ').split(', ')) == [
        'food 33.3%', 'not categorized 33.3%', 'portrait 33.3%']
    rows = [f"  {name:<16} {count:>6}" in caplog.text for name, count in [('food', 60), ('wildlife', 60)]]
    assert rows == [True, False]  # the details table


def test_the_category_reads_stay_in_an_index(library, cfg, monkeypatch):
    statements = []

    @contextlib.contextmanager
    def traced(*args, **kwargs):
        with get_connection(*args, **kwargs) as conn:
            conn.set_trace_callback(statements.append)
            yield conn

    monkeypatch.setattr(normalizer_module, 'get_connection', traced)
    _recommendations(library, cfg)
    reads = [sql for sql in statements if 'GROUP BY' in sql and 'AVG(aggregate)' in sql]
    assert len(reads) == 2
    with contextlib.closing(sqlite3.connect(library)) as conn:
        for sql in reads:
            steps = [row[3] for row in conn.execute('EXPLAIN QUERY PLAN ' + sql) if ' photos' in row[3]]
            assert steps and all('COVERING INDEX' in step for step in steps), steps
