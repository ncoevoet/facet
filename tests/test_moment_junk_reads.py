"""Moments and junk detection: no model without work, and vectors read in blocks give the labels of one read."""

import shutil
import sqlite3
import subprocess
import sys
import zlib
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

torch = pytest.importorskip("torch")

import facet  # noqa: E402
from config import ScoringConfig  # noqa: E402
from db.schema import init_database  # noqa: E402
from models import moment_smoothing  # noqa: E402
from models.moment_classifier import MomentClassifier, OTHER  # noqa: E402
from tests.conftest import insert_photo  # noqa: E402
from utils.date_utils import parse_date  # noqa: E402
from utils.embedding import embedding_to_bytes  # noqa: E402

DIM = 16
PHOTOS = 340
ROOT = Path(__file__).parents[1]
CONFIG_PATH = str(ROOT / "config/scoring_config.default.json")
CONFIG = ScoringConfig(CONFIG_PATH, validate=False)
MOMENTS = facet.run_moment_detection
JUNK = facet.run_junk_detection


def _vector(seed):
    return np.random.default_rng(seed).normal(size=DIM).astype(np.float32)


class _TextTower:
    """encode_text_prompts stand-in: a vector depends on its text and a little on what is encoded with it."""

    def __init__(self):
        self.batches = []

    def __call__(self, _model, _name, _backend, _device, texts):
        self.batches.append(len(texts))
        together = _vector(zlib.crc32("|".join(texts).encode()))
        return torch.tensor(np.stack([_vector(zlib.crc32(t.encode())) + together / 50 for t in texts]))


@pytest.fixture
def tower(monkeypatch):
    tower = _TextTower()
    monkeypatch.setattr("models.tagger.encode_text_prompts", tower)
    return tower


def _manager(while_loading=lambda: None):
    def load_text_encoder():
        while_loading()
        return {"model": None, "model_name": "m", "backend": "transformers", "embedding_dim": DIM}
    return SimpleNamespace(device="cpu", load_text_encoder=load_text_encoder)


def _sql(db, statement, values=()):
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(statement, values).fetchall()
        conn.commit()
    return rows


def _photo(n):
    """Bursts of five equal dates, newest first, with a night in between; every 17th photo has no date."""
    slot = (PHOTOS - n) // 5
    row = {
        "path": f"/p/{n * 77 % PHOTOS:03d}.jpg", "filename": f"{n}.jpg", "clip_embedding": embedding_to_bytes(_vector(n)),
        "date_taken": None if n % 17 == 0 else f"2024:06:{15 + slot // 40:02d} 10:{slot % 40:02d}:00",
        "caption": f"picture {n}" if n % 5 else ("" if n % 2 else None),
        "face_count": n % 4, "face_ratio": n % 4 / 10, "is_group_portrait": int(n % 4 == 3),
        "tags": "beach,sunset" if n % 3 else None,
    }
    if n % 50 == 1:
        row["caption_embedding"] = embedding_to_bytes(_vector(PHOTOS + n))
    if n % 50 == 10:
        row["clip_embedding"] = embedding_to_bytes(_vector(n)[:8])   # another model's length
    if n % 50 == 20:
        row["narrative_moment"], row["junk_kind"] = "beach", "document"
    return row


@pytest.fixture(scope="module")
def template_db(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("detection") / "template.db")
    init_database(path)
    with closing(sqlite3.connect(path)) as conn:
        for n in range(PHOTOS):
            insert_photo(conn, _photo(n))
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return path


@pytest.fixture
def new_library(template_db, tmp_path):
    return lambda name="photos.db": shutil.copyfile(template_db, str(tmp_path / name))


def _stored(db):
    return [tuple(r) for r in _sql(db, "SELECT path, narrative_moment, narrative_moment_confidence, caption_embedding, "
                                       "junk_kind FROM photos ORDER BY path")]


@pytest.mark.parametrize("given", [True, False])
@pytest.mark.parametrize("run, column, nothing", [
    (MOMENTS, "narrative_moment", {"labeled": 0, "spread": {}}),
    (JUNK, "junk_kind", {"labeled": 0, "junk_count": 0, "spread": {}}),
])
def test_nothing_to_label_loads_nothing(new_library, monkeypatch, given, run, column, nothing):
    db = new_library()
    _sql(db, f"UPDATE photos SET {column} = 'x'")
    monkeypatch.setattr("models.model_manager.ModelManager", mock.Mock(side_effect=AssertionError("model loaded")))
    manager = mock.Mock() if given else None
    assert run(db, CONFIG, model_manager=manager) == nothing
    assert not given or manager.mock_calls == []


def _one_read(db, tower, only_missing, limit):
    """What one read of whole rows, vectors included, gives: probabilities, dates and the stored columns."""
    rows = _sql(db, "SELECT path, clip_embedding, caption, caption_embedding, face_count, face_ratio, is_group_portrait, "
                    "tags, date_taken, narrative_moment FROM photos ORDER BY date_taken, path")
    new = [r["path"] for r in rows if not only_missing or r["narrative_moment"] is None][:limit]
    # a labelled photo counts unless a gap in the library parts it from every new one
    shoots = [rows[a:b] for a, b in moment_smoothing.segment_ranges([parse_date(r["date_taken"]) for r in rows])]
    near = {r["path"] for shoot in shoots if any(r["path"] in new for r in shoot) for r in shoot}
    rows = [r for r in rows if r["path"] in new
            or only_missing and r["narrative_moment"] and r["date_taken"] and r["path"] in near]
    texts = [(r["path"], r["caption"]) for r in rows if r["path"] in new and r["caption"] and r["caption_embedding"] is None]
    captions = {}
    for start in range(0, len(texts), 256):
        names, prompts = zip(*texts[start:start + 256])
        captions.update(zip(names, map(embedding_to_bytes, tower(None, None, None, None, prompts).numpy())))

    classifier = MomentClassifier(None, "cpu", CONFIG, "m", "transformers", DIM)
    scored = []
    for r in rows:
        caption = captions.get(r["path"], r["caption_embedding"])
        scored.append(classifier.classify_with_probs(
            caption or r["clip_embedding"], dict(r), signal="caption" if caption else "image"))
    probs = [p for p, _ in scored]
    dates = [parse_date(r["date_taken"]) for r in rows]

    stored = {path: columns for path, *columns in _stored(db)}
    for path, vector in captions.items():
        stored[path][2] = vector
    smoothed = moment_smoothing.smooth(probs, dates, CONFIG.get_moment_transitions())
    for r, (_, label), (state, confidence) in zip(rows, scored, smoothed):
        if r["path"] not in new:
            continue
        if label == OTHER:
            stored[r["path"]][:2] = OTHER, 0.5
        elif label is not None:
            stored[r["path"]][:2] = classifier.moments[state], round(confidence, 4)
    labeled = sum(p is not None and r["path"] in new for r, p in zip(rows, probs))
    return probs, dates, labeled, [(path, *columns) for path, columns in stored.items()]


@pytest.mark.parametrize("analyzed", [False, True])
@pytest.mark.parametrize("limit", [None, 23])
@pytest.mark.parametrize("only_missing", [True, False])
@pytest.mark.parametrize("block", [1, 2, 3, 128, 10_000])
def test_blocks_label_like_one_read(new_library, tower, monkeypatch, block, only_missing, limit, analyzed):
    db = new_library()
    if analyzed:
        _sql(db, "ANALYZE")
    probs, dates, labeled, expected = _one_read(db, tower, only_missing, limit)
    batches, tower.batches = tower.batches, []
    smooth = mock.Mock(side_effect=moment_smoothing.smooth)
    monkeypatch.setattr("models.moment_smoothing.smooth", smooth)
    monkeypatch.setattr(facet, "VECTOR_READ_ROWS", block)
    monkeypatch.setattr(facet, "MOMENT_CONTEXT_PHOTOS", PHOTOS)

    result = MOMENTS(db, CONFIG, model_manager=_manager(), only_missing=only_missing, limit=limit)

    [(seen, seen_dates, _)] = [call.args for call in smooth.call_args_list]
    assert [None if p is None else p.tobytes() for p in seen] == [None if p is None else p.tobytes() for p in probs]
    assert seen_dates == dates
    assert _stored(db) == expected
    assert sorted(tower.batches) == sorted(batches)
    assert result["labeled"] == labeled
    if not limit:
        assert 256 in batches and len(result["spread"]) > 5


@pytest.mark.parametrize("analyzed", [False, True])
@pytest.mark.parametrize("limit", [None, 23])
@pytest.mark.parametrize("only_missing", [True, False])
def test_junk_blocks_follow_the_query(new_library, tower, monkeypatch, only_missing, limit, analyzed):
    db = new_library()
    if analyzed:
        _sql(db, "ANALYZE")
    where = "clip_embedding IS NOT NULL" + (" AND junk_kind IS NULL" if only_missing else "")
    query = f"SELECT path, clip_embedding FROM photos WHERE {where}" + (f" LIMIT {limit}" if limit else "")
    expected = [bytes(r["clip_embedding"]) for r in _sql(db, query)]
    monkeypatch.setattr(facet, "VECTOR_READ_ROWS", 7)
    scored = []

    def classify(_self, embedding):
        scored.append(embedding)
        return ("receipt" if embedding[0] % 2 else "not_junk"), 0.5

    monkeypatch.setattr("models.junk_classifier.JunkClassifier.classify", classify)
    result = JUNK(db, CONFIG, model_manager=_manager(), only_missing=only_missing, limit=limit)

    assert scored == expected
    assert result["labeled"] == len(expected)
    assert result["junk_count"] == sum(e[0] % 2 for e in expected) > 0


@pytest.mark.parametrize("run", [MOMENTS, JUNK])
def test_dry_run_reports_the_labels_and_writes_nothing(new_library, tower, run):
    db = new_library()
    before = _stored(db), Path(db).read_bytes()
    preview = run(db, CONFIG, model_manager=_manager(), dry_run=True)
    assert (_stored(db), Path(db).read_bytes()) == before
    result = run(db, CONFIG, model_manager=_manager())
    assert preview["labeled"] == 0
    assert preview["would_label"] == result["labeled"] > 300
    assert preview["spread"] == result["spread"]


@pytest.mark.parametrize("runs", [(MOMENTS, JUNK), (JUNK, MOMENTS)])
def test_a_photo_changed_while_the_model_loads(new_library, tower, monkeypatch, runs):
    monkeypatch.setattr(facet, "VECTOR_READ_ROWS", 3)

    def change(db):
        _sql(db, "DELETE FROM photos WHERE filename IN ('100.jpg', '101.jpg', '102.jpg')")
        _sql(db, "UPDATE photos SET clip_embedding = ? WHERE filename = '105.jpg'", [embedding_to_bytes(_vector(999))])
        _sql(db, "UPDATE photos SET clip_embedding = NULL WHERE filename = '115.jpg'")

    early, late = new_library("early.db"), new_library("late.db")
    for db in (early, late):   # a deleted caption would change what is encoded with the others
        _sql(db, "UPDATE photos SET caption = NULL")
    change(early)
    for run in runs:
        run(early, CONFIG, model_manager=_manager())
    runs[0](late, CONFIG, model_manager=_manager(lambda: change(late)))
    runs[1](late, CONFIG, model_manager=_manager())
    assert _stored(late) == _stored(early)


@pytest.mark.parametrize("only_missing", [True, False])
def test_a_photo_kept_while_the_model_loads_stays_kept(new_library, tower, only_missing):
    db, other = new_library(), new_library("other.db")
    JUNK(other, CONFIG, model_manager=_manager())
    path, kind = _sql(other, "SELECT path, junk_kind FROM photos WHERE junk_kind NOT IN ('not_junk', 'document') LIMIT 1")[0]
    keep = "UPDATE photos SET junk_kind = 'not_junk' WHERE path = ?"
    JUNK(db, CONFIG, only_missing=only_missing, model_manager=_manager(lambda: _sql(db, keep, [path])))
    stored = _sql(db, "SELECT junk_kind FROM photos WHERE path = ?", [path])[0][0]
    assert stored == ("not_junk" if only_missing else kind)


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("text", ["another text", "", None])
def test_a_caption_changed_while_the_model_loads_is_not_scored_on_its_old_text(
        new_library, tower, monkeypatch, text, dry_run):
    db = new_library()
    changed, untouched = _photo(103), _photo(104)
    signals = {}
    classify = MomentClassifier.classify_with_probs

    def record(self, embedding, photo, signal):
        signals[embedding] = signal
        return classify(self, embedding, photo, signal=signal)

    monkeypatch.setattr(MomentClassifier, "classify_with_probs", record)

    def change():
        _sql(db, "UPDATE photos SET caption = ? WHERE path = ?", [text, changed["path"]])

    MOMENTS(db, CONFIG, model_manager=_manager(change), dry_run=dry_run)

    assert signals.get(changed["clip_embedding"]) == "image"
    assert untouched["clip_embedding"] not in signals   # scored on its caption
    stored = {path: vector is not None for path, _, _, vector, _ in _stored(db)}
    assert not stored[changed["path"]]
    assert stored[untouched["path"]] == (not dry_run)


def test_caption_vectors_are_saved_as_they_are_encoded(new_library, tower, monkeypatch):
    db = new_library()
    had = _sql(db, "SELECT count(caption_embedding) FROM photos")[0][0]

    def fail_after_the_first_captions(*args):
        if 256 in tower.batches:
            raise RuntimeError("stopped")
        return tower(*args)

    monkeypatch.setattr("models.tagger.encode_text_prompts", fail_after_the_first_captions)
    with pytest.raises(RuntimeError, match="stopped"):
        MOMENTS(db, CONFIG, model_manager=_manager())
    assert _sql(db, "SELECT count(caption_embedding) FROM photos")[0][0] == had + 256


SCAN_STEPS = """
import sys
from types import SimpleNamespace
import torch
import facet
from config import ScoringConfig
from db.scoring_overrides import get_photo_scoring_overrides
from models import tagger

db, config = sys.argv[1], ScoringConfig(sys.argv[2], validate=False)
tagger.encode_text_prompts = lambda *args: torch.ones(len(args[-1]), 16)
clip = {"model": None, "model_name": "m", "backend": "transformers", "embedding_dim": 16}
manager = SimpleNamespace(device="cpu", load_text_encoder=lambda: clip)
get_photo_scoring_overrides(db, paths=["/p/001.jpg"])
assert facet.run_moment_detection(db, config, model_manager=manager)["labeled"]
assert facet.run_junk_detection(db, config, model_manager=manager)["labeled"]
print("viewer modules:", [name for name in ("api", "fastapi") if name in sys.modules])
"""


def test_the_scan_steps_do_not_load_the_viewer(new_library):
    """It takes time and memory, and its import may write the viewer's secret file."""
    done = subprocess.run([sys.executable, "-c", SCAN_STEPS, new_library(), CONFIG_PATH],
                          cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "viewer modules: []"
