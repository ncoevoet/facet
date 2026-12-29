"""photo_tags stays equal to parse(photos.tags) after every tag-writing batch.

Readers prefer the photo_tags lookup as soon as it holds a row
(``api.db_helpers.is_photo_tags_available``), so a scan or re-tag that rewrites
``photos.tags`` without touching the lookup leaves tag filters answering from
stale rows. The incremental sync must never BOOTSTRAP the table, though: a
partly-filled table would flip the readers over and hide every photo that was
never synced. Bootstrapping stays with ``database.py --migrate-tags``.
"""

import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("imagehash")
pytest.importorskip("cv2")

from config.category_filter import SORTED_VISION_TAGS  # noqa: E402
from db import get_connection, init_database  # noqa: E402
import db.tags as db_tags  # noqa: E402
from db.tags import migrate_tags_to_lookup  # noqa: E402
from db.thumbnails import save_thumbnails  # noqa: E402
from models.tagger import VisionTagSorter  # noqa: E402
from processing.scorer import Facet, _load_image_modules  # noqa: E402

_load_image_modules()
_IMG = Image.new('RGB', (64, 64), (120, 120, 120))


def _result(path, tags):
    """A full scored-photo dict carrying every named column the batch save binds."""
    return {
        'path': path, 'filename': os.path.basename(path), 'category': 'landscape',
        'image_width': 64, 'image_height': 64, 'date_taken': '2026:01:01 00:00:00',
        'camera_model': 'X', 'lens_model': 'Y', 'iso': 100, 'f_stop': 2.8,
        'shutter_speed': '1/250', 'focal_length': 50.0, 'focal_length_35mm': 75.0,
        'aesthetic': 5.0, 'face_count': 0, 'face_quality': None, 'eye_sharpness': None,
        'face_sharpness': None, 'face_ratio': None, 'tech_sharpness': 5.0,
        'color_score': 5.0, 'exposure_score': 5.0, 'comp_score': 5.0,
        'isolation_bonus': None, 'is_blink': 0, 'phash': 'abc', 'aggregate': 6.0,
        'thumbnail': b'x', 'clip_embedding': None, 'raw_sharpness_variance': 1.0,
        'histogram_data': None, 'histogram_spread': 1.0, 'mean_luminance': 0.5,
        'histogram_bimodality': 0.0, 'power_point_score': 5.0, 'raw_color_entropy': 1.0,
        'raw_eye_sharpness': None, 'config_version': 'v1', 'shadow_clipped': 0,
        'highlight_clipped': 0, 'is_silhouette': 0, 'is_group_portrait': 0,
        'leading_lines_score': 5.0, 'face_confidence': None, 'is_monochrome': 0,
        'mean_saturation': 0.4, 'dynamic_range_stops': 8.0, 'noise_sigma': 2.0,
        'contrast_score': 5.0, 'tags': tags, 'quality_score': 5.0,
        'topiq_score': 5.0, 'composition_explanation': '', 'scoring_model': 'test',
        'composition_pattern': 'center', 'aesthetic_iaa': 5.0, 'face_quality_iqa': None,
        'liqe_score': 5.0, 'qrealign_score': None, 'aesthetic_v25': None, 'deqa_score': None,
        'subject_sharpness': None, 'subject_prominence': None, 'subject_placement': None,
        'bg_separation': None, 'gps_latitude': None, 'gps_longitude': None,
        'face_details': [],
    }


@pytest.fixture()
def lib(tmp_path):
    """A real-schema DB, a save-capable Facet and two resolved photo paths."""
    db = str(tmp_path / "tags.db")
    init_database(db)
    facet = Facet.__new__(Facet)  # bypass the model-loading __init__
    facet._pending_centroid_persons = set()
    facet.db_path = db
    facet.config = SimpleNamespace(version_hash='v1')
    a = str(Path(tmp_path / 'a.jpg').resolve())
    b = str(Path(tmp_path / 'b.jpg').resolve())
    return SimpleNamespace(db=db, facet=facet, a=a, b=b, tmp=tmp_path)


def _rows(db):
    with get_connection(db, row_factory=False) as conn:
        return set(conn.execute("SELECT photo_path, tag FROM photo_tags").fetchall())


def _parsed(db):
    """The oracle: every (path, tag) pair photos.tags says should exist."""
    with get_connection(db, row_factory=False) as conn:
        rows = conn.execute("SELECT path, tags FROM photos").fetchall()
    return {pair for path, tags in rows for pair in db_tags.iter_tag_pairs(path, tags)}


def _populate(lib, tags_a='a, b'):
    """Photo A scanned with ``tags_a`` and the lookup bootstrapped the supported way."""
    lib.facet.save_photos_batch([_result(lib.a, tags_a)])
    migrate_tags_to_lookup(lib.db)
    assert _rows(lib.db) == set(db_tags.iter_tag_pairs(lib.a, tags_a))


def test_an_interrupted_migration_keeps_the_previous_lookup(lib):
    """Readers take a non-empty lookup as complete, so a rebuild must land whole or not at all."""
    _populate(lib)
    before = _rows(lib.db)
    with get_connection(lib.db) as conn:
        conn.execute("UPDATE photos SET tags = 'c, stop'")
        conn.commit()
        conn.execute("CREATE TRIGGER stop BEFORE INSERT ON photo_tags WHEN NEW.tag = 'stop' "
                     "BEGIN SELECT RAISE(ABORT, 'stopped'); END")
    with pytest.raises(sqlite3.IntegrityError, match="stopped"):
        migrate_tags_to_lookup(lib.db)
    assert _rows(lib.db) == before


def test_batch_save_syncs_photo_tags(lib):
    _populate(lib)
    lib.facet.save_photos_batch([
        _result(lib.a, 'c'),
        _result(lib.b, 'x, y'),
    ])
    assert _rows(lib.db) == {(lib.a, 'c'), (lib.b, 'x'), (lib.b, 'y')}


def test_rescan_with_no_tags_clears_rows(lib):
    _populate(lib)
    lib.facet.save_photos_batch([
        _result(lib.a, None),
        _result(lib.b, 'keep'),
    ])
    assert _rows(lib.db) == {(lib.b, 'keep')}


def test_partial_save_syncs_only_when_tags_computed(lib):
    _populate(lib)
    with get_connection(lib.db, row_factory=False) as conn:
        # A stale row the partial save must leave alone unless it computes tags.
        conn.execute("INSERT INTO photo_tags (photo_path, tag) VALUES (?, 'stale')", (lib.a,))
        conn.commit()

    other = {'path': lib.a, 'liqe_score': 3.3}
    lib.facet.save_photos_partial([(dict(_result(lib.a, 'a, b'), **other), _IMG, ('liqe_score',))],
                                  refresh_faces=False)
    assert (lib.a, 'stale') in _rows(lib.db)

    lib.facet.save_photos_partial([(_result(lib.a, 'z'), _IMG, ('tags',))], refresh_faces=False)
    assert _rows(lib.db) == {(lib.a, 'z')}


def test_missing_or_empty_table_is_not_created_or_filled(lib):
    """The partial-table trap: a sync that bootstraps would hide un-synced photos."""
    from api import db_helpers

    lib.facet.save_photos_batch([_result(lib.a, 'a, b')])

    # Empty table: stays empty through a batch save and a direct write.
    lib.facet.save_photos_batch([_result(lib.b, 'x')])
    with get_connection(lib.db, row_factory=False) as conn:
        db_tags.write_photo_tags(conn, [(lib.a, 'q')])
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM photo_tags").fetchone()[0] == 0
        db_helpers._photo_tags_available = None
        assert db_helpers.is_photo_tags_available(conn) is False

    # Absent table: stays absent.
    with get_connection(lib.db, row_factory=False) as conn:
        conn.execute("DROP TABLE photo_tags")
        conn.commit()
    lib.facet.save_photos_batch([_result(lib.b, 'y')])
    with get_connection(lib.db, row_factory=False) as conn:
        assert db_tags.sync_photo_tags(conn, [lib.a, lib.b]) == 0
        db_tags.write_photo_tags(conn, [(lib.b, 'w')])
        conn.commit()
        assert conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name = 'photo_tags'"
        ).fetchone()[0] == 0
        db_helpers._photo_tags_available = None
        assert db_helpers.is_photo_tags_available(conn) is False
    db_helpers._photo_tags_available = None


def test_tag_untagged_photos_syncs(lib):
    from tag_existing import tag_untagged_photos

    _populate(lib)
    lib.facet.save_photos_batch([_result(lib.b, None)])
    with get_connection(lib.db, row_factory=False) as conn:
        conn.execute("UPDATE photos SET clip_embedding = ? WHERE path = ?", (b'\x00' * 16, lib.b))
        conn.commit()

    class _Tagger:
        model_name = 'ViT-L-14'

        def get_tags_from_embedding(self, _blob, threshold=None, max_tags=None):
            return ['sunset', 'beach']

    assert tag_untagged_photos(lib.db, _Tagger(), 0.08, 5) == 1
    assert _rows(lib.db) == {(lib.a, 'a'), (lib.a, 'b'), (lib.b, 'sunset'), (lib.b, 'beach')}


# --- The four facet.py re-tag sites, driven in-process through facet.main() ---

class _FakeImageTagger:
    batch_size = 4

    def tag_batch(self, images, max_tags=5):
        return [['vlmtag'] for _ in images]

    def tag_image(self, _img, max_tags=5):
        return ['ramtag']


class _FakeModelManager:
    def __init__(self, *_a, **_k):
        pass

    def load_model_only(self, _key):
        return _FakeImageTagger()

    def unload_all(self, keep_cached=()):
        pass


class _FakeClipFacet:
    def __init__(self, *_a, **_k):
        self.tagger = SimpleNamespace(
            model_name='ViT-L-14', get_tags_from_embedding=lambda *_a, **_k: ['cliptag'])


def _scratch_config(tmp_path, tagging_model, siglip=False, vram_profile="legacy"):
    """The legacy profile (no graphics card is looked for) with another tagger, or with SigLIP 2 too.

    Another ``vram_profile`` is the shipped one, with vectors as long as ``_PHOTO_VECTOR``.
    """
    import json

    profile, clip = {"tagging_model": tagging_model}, {}
    if siglip:
        profile["clip_config"], clip["embedding_dim"] = "clip", len(_PHOTO_VECTOR)
    path = tmp_path / f"cfg_{tagging_model.replace('+', 'p').replace('.', '_')}.json"
    path.write_text(json.dumps({"models": {
        "vram_profile": vram_profile, "clip": clip,
        "profiles": {"legacy": profile} if vram_profile == "legacy" else {},
    }}), encoding="utf-8")
    return str(path)


# The photos look like a sunset, a little like a beach and not at all like a dog.
_PHOTO_VECTOR = np.array([1, 0.5, 0], dtype=np.float32)


def _sorter():
    return VisionTagSorter(["sunset", "beach", "dog"], np.eye(3, dtype=np.float32))


def _run_facet(monkeypatch, *argv):
    """``facet.py`` in this process; the library lock is released as at the end of a real run."""
    import facet as facet_cli

    locks, acquire = [], facet_cli._acquire_library_lock
    with monkeypatch.context() as patch:
        patch.delenv("FACET_VRAM_PROFILE", raising=False)
        patch.setattr(sys, "argv", ["facet.py", *argv])
        patch.setattr(facet_cli, "_acquire_library_lock", lambda *args: locks.append(acquire(*args)))
        with pytest.raises(SystemExit) as raised:
            facet_cli.main()
    for lock in locks:
        lock.release()
    assert not raised.value.code


def _stored(db):
    with get_connection(db, row_factory=False) as conn:
        return dict((path, (tags, model)) for path, tags, model in conn.execute(
            "SELECT path, tags, tag_model FROM photos"))


@pytest.mark.parametrize("flag, tagging_model, expected", [
    ("--recompute-tags", "clip", "cliptag"),
    ("--recompute-tags", "ram++", "ramtag"),
    ("--recompute-tags", "qwen3.5-2b", "vlmtag"),
    ("--recompute-tags-vlm", "qwen3.5-2b", "vlmtag"),
])
def test_recompute_tags_sites_sync(lib, monkeypatch, flag, tagging_model, expected):
    from utils.image_transforms import generate_photo_thumbnail

    _populate(lib)
    lib.facet.save_photos_batch([_result(lib.b, 'old')])
    with get_connection(lib.db, row_factory=False) as conn:
        conn.execute("UPDATE photos SET clip_embedding = ?, tag_model = 'older'", (b'\x00' * 16,))
        save_thumbnails(conn, [(path, generate_photo_thumbnail(_IMG)) for path in (lib.a, lib.b)])
        conn.commit()

    monkeypatch.setattr("processing.scorer.Facet", _FakeClipFacet)
    monkeypatch.setattr("models.model_manager.ModelManager", _FakeModelManager)
    monkeypatch.setattr("models.vlm_backend.create_remote_vlm_tagger",
                        lambda *_a, **_k: _FakeImageTagger())
    monkeypatch.setattr("utils.load_image_from_path", lambda _p, *a, **k: (_IMG, {}))
    _run_facet(monkeypatch, flag, "--db", lib.db, "--config", _scratch_config(lib.tmp, tagging_model))

    assert _rows(lib.db) == {(lib.a, expected), (lib.b, expected)}
    assert _rows(lib.db) == _parsed(lib.db)
    # Only CLIP ranks its tags; a vision model must clear what CLIP recorded.
    ranked_by = 'ViT-L-14' if expected == 'cliptag' else None
    with get_connection(lib.db, row_factory=False) as conn:
        assert conn.execute("SELECT DISTINCT tag_model FROM photos").fetchall() == [(ranked_by,)]


@pytest.fixture
def text_half(monkeypatch):
    """The real sorter and the real choice of the text encoder by profile, on a 16 GB card.

    Only the models are stand-ins. Returns what was loaded and unloaded, in order.
    """
    torch = pytest.importorskip("torch")
    from config.scoring_config import ScoringConfig
    from models.model_manager import ModelManager

    events = []

    def load(_self, name):
        events.append(f"load {name}")
        return {"model": name}

    def encode(model, _model_name, _backend, _device, _name, text_lists):
        if model != "clip_text":
            raise AttributeError(f"{model} has no get_text_features")
        return [torch.tensor([[word in text for word in ("sunset", "beach", "dog")] for text in texts]).float()
                for texts in text_lists]

    monkeypatch.setattr(ScoringConfig, "detect_gpu_vram_gb", staticmethod(lambda: 16.0))
    monkeypatch.setattr(ModelManager, "load_model_only", load)
    monkeypatch.setattr(ModelManager, "unload_model", lambda _self, name, **_k: events.append(f"unload {name}"))
    monkeypatch.setattr("models.tagger.stored_vocabulary", lambda *_a: None)
    monkeypatch.setattr("models.tagger.encode_vocabulary", encode)
    return events


def _vision_tagger():
    return SimpleNamespace(batch_size=4, tag_batch=lambda images, max_tags: [
        ["dog", "beach", "harbour", "sunset"] for _ in images])


def _seed_two_vectors(lib):
    """Photo A with a vector SigLIP 2 can sort by, photo B with one of CLIP; what is stored after sorting."""
    _populate(lib)
    lib.facet.save_photos_batch([_result(lib.b, None)])
    with get_connection(lib.db, row_factory=False) as conn:
        for path, vector in ((lib.a, _PHOTO_VECTOR), (lib.b, np.ones(768, dtype=np.float32))):
            conn.execute("UPDATE photos SET clip_embedding = ? WHERE path = ?", (vector.tobytes(), path))
        conn.commit()
    return {lib.a: ("sunset,beach,dog,harbour", SORTED_VISION_TAGS), lib.b: ("dog,beach,harbour,sunset", None)}


@pytest.mark.parametrize("vram_profile", ["16gb", "auto"])
def test_a_remote_vision_model_gets_its_tags_sorted(lib, monkeypatch, text_half, vram_profile):
    expected = _seed_two_vectors(lib)
    monkeypatch.setattr("models.vlm_backend.create_remote_vlm_tagger", lambda *_a: _vision_tagger())
    monkeypatch.setattr("utils.load_image_from_path", lambda _p, *a, **k: (_IMG, {}))
    _run_facet(monkeypatch, "--recompute-tags-vlm", "--db", lib.db, "--config",
               _scratch_config(lib.tmp, "qwen3.5-2b", siglip=True, vram_profile=vram_profile))

    assert text_half == ["load clip_text", "unload clip_text"]
    assert _stored(lib.db) == expected
    assert _rows(lib.db) == _parsed(lib.db)


@pytest.mark.parametrize("flag", ["--recompute-tags", "--recompute-tags-vlm"])
def test_recompute_tags_sorts_what_a_vision_model_wrote(lib, monkeypatch, flag):
    expected = _seed_two_vectors(lib)
    events = []

    class Manager(_FakeModelManager):
        def load_model_only(self, key):
            events.append(key)
            return _vision_tagger()

    monkeypatch.setattr("models.model_manager.ModelManager", Manager)
    monkeypatch.setattr("models.tagger.build_vision_tag_sorter", lambda *_a: events.append("sorter") or _sorter())
    monkeypatch.setattr("utils.load_image_from_path", lambda _p, *a, **k: (_IMG, {}))
    _run_facet(monkeypatch, flag, "--db", lib.db, "--config", _scratch_config(lib.tmp, "qwen3.5-2b", siglip=True))

    assert events == ["sorter", "qwen3_5_tagger"]   # never both in memory
    assert _stored(lib.db) == expected
    assert _rows(lib.db) == _parsed(lib.db)


def _seed_scanned_before(lib):
    """Photos of every kind ``--tag-untagged`` meets; ``{path: (tags, tag_model)}`` and the sorted ones."""
    fits, other = _PHOTO_VECTOR.tobytes(), np.ones(768, dtype=np.float32).tobytes()
    rows = [("/old1.jpg", "dog,sunset", None, fits), ("/old2.jpg", "sunset,dog", None, fits),
            ("/clip.jpg", "dog,sunset", "ViT-L-14", fits), ("/siglip.jpg", "dog,sunset", "google/siglip2", fits),
            ("/768.jpg", "dog,sunset", None, other), ("/no_vector.jpg", "dog,sunset", None, None)]
    with get_connection(lib.db, row_factory=False) as conn:
        conn.executemany("INSERT INTO photos (path, tags, tag_model, clip_embedding) VALUES (?, ?, ?, ?)", rows)
        conn.execute("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES ('/old1.jpg', 'grandma', 'user')")
        conn.execute("CREATE TABLE written (path)")
        conn.execute("CREATE TRIGGER note_writes AFTER UPDATE ON photos BEGIN "
                     "INSERT INTO written VALUES (NEW.path); END")
        conn.commit()
    return {path: (tags, model) for path, tags, model, _ in rows}


def _written(db):
    with get_connection(db, row_factory=False) as conn:
        return sorted(path for path, in conn.execute("SELECT path FROM written"))


def test_tag_untagged_sorts_the_tags_of_photos_scanned_before(lib, monkeypatch):
    before = _seed_scanned_before(lib)
    migrate_tags_to_lookup(lib.db)
    built = []
    monkeypatch.setattr("models.model_manager.ModelManager", _FakeModelManager)
    monkeypatch.setattr("tag_existing.build_vision_tag_sorter", lambda *_a: built.append(1) or _sorter())
    monkeypatch.setattr("tag_existing._TAG_BATCH_SIZE", 1)
    argv = ["--tag-untagged", "--db", lib.db, "--config", _scratch_config(lib.tmp, "qwen3.5-2b", siglip=True)]

    _run_facet(monkeypatch, *argv)
    after = before | {path: ("sunset,dog", SORTED_VISION_TAGS) for path in ("/old1.jpg", "/old2.jpg")}
    assert _stored(lib.db) == after
    assert _written(lib.db) == ["/old1.jpg", "/old2.jpg"]
    assert _rows(lib.db) == _parsed(lib.db)
    with get_connection(lib.db, row_factory=False) as conn:
        assert conn.execute("SELECT photo_path, tag FROM photo_manual_tags").fetchall() == [("/old1.jpg", "grandma")]

    _run_facet(monkeypatch, *argv)
    assert _stored(lib.db) == after
    assert _written(lib.db) == ["/old1.jpg", "/old2.jpg"]   # the second run wrote nothing
    assert built == [1]                                     # and loaded nothing


def test_tag_untagged_never_holds_two_text_encoders(lib, monkeypatch, text_half):
    before = _seed_scanned_before(lib)
    with get_connection(lib.db, row_factory=False) as conn:
        conn.execute("INSERT INTO photos (path, clip_embedding) VALUES ('/new.jpg', ?)", (_PHOTO_VECTOR.tobytes(),))
        conn.commit()

    def build_clip_tagger(_config):
        text_half.append("load for the untagged photo")
        return SimpleNamespace(model_name="google/siglip2", get_tags_from_embedding=lambda *_a, **_k: ["beach"])

    monkeypatch.setattr("tag_existing.build_clip_tagger", build_clip_tagger)
    _run_facet(monkeypatch, "--tag-untagged", "--db", lib.db,
               "--config", _scratch_config(lib.tmp, "qwen3.5-2b", siglip=True, vram_profile="16gb"))
    assert text_half == ["load clip_text", "unload clip_text", "load for the untagged photo"]
    assert _stored(lib.db) == before | {
        path: ("sunset,dog", SORTED_VISION_TAGS) for path in ("/old1.jpg", "/old2.jpg")
    } | {"/new.jpg": ("beach", "google/siglip2")}


@pytest.mark.parametrize("tagging_model, siglip, sorter", [
    ("clip", True, _sorter),            # its own tags, already sorted
    ("qwen3.5-2b", False, _sorter),     # CLIP embeddings
    ("qwen3.5-2b", True, lambda: None),  # the text half did not load
    ("qwen3.5-2b", True, lambda: VisionTagSorter(["sunset", "dog"], np.eye(2))),  # vectors of another length
])
def test_tag_untagged_leaves_the_tags_when_they_cannot_be_sorted(lib, monkeypatch, tagging_model, siglip, sorter):
    before = _seed_scanned_before(lib)
    monkeypatch.setattr("models.model_manager.ModelManager", _FakeModelManager)
    monkeypatch.setattr("tag_existing.build_vision_tag_sorter", lambda *_a: sorter())
    _run_facet(monkeypatch, "--tag-untagged", "--db", lib.db,
               "--config", _scratch_config(lib.tmp, tagging_model, siglip))
    assert _stored(lib.db) == before
    assert _written(lib.db) == []


def test_photo_tags_equals_parsed_tags_after_mixed_writes(lib):
    c = str(Path(lib.tmp / 'c.jpg').resolve())
    _populate(lib, 'one, two')
    lib.facet.save_photos_batch([_result(lib.b, 'x,  y ,,x'), _result(c, '')])
    lib.facet.save_photos_partial([(_result(c, 'p, q'), _IMG, ('tags',))], refresh_faces=False)
    lib.facet.save_photos_partial([(_result(lib.b, 'ignored'), _IMG, ('liqe_score',))],
                                  refresh_faces=False)
    with get_connection(lib.db, row_factory=False) as conn:
        db_tags.write_photo_tags(conn, [(lib.a, 'three'), (lib.b, None)])
        conn.commit()
    lib.facet.save_photos_batch([_result(lib.a, 'four, five')])  # rescan

    assert _rows(lib.db) == _parsed(lib.db)
    assert _rows(lib.db) == {(lib.a, 'four'), (lib.a, 'five'), (c, 'p'), (c, 'q')}


def test_sync_handles_more_paths_than_one_sql_chunk(lib):
    """More paths than SQLite's 999-variable cap on old builds: chunked, not raised."""
    _populate(lib)
    many = [f"/many/{i}.jpg" for i in range(2100)]
    with get_connection(lib.db, row_factory=False) as conn:
        conn.executemany("INSERT INTO photos (path, filename) VALUES (?, ?)",
                         [(p, os.path.basename(p)) for p in many])
        db_tags.write_photo_tags(conn, [(p, 't') for p in many])
        conn.commit()
    assert len(_rows(lib.db)) == 2100 + 2


def test_no_raw_tag_update_outside_db_tags():
    """`UPDATE photos SET tags` is written in exactly one place: db/tags.py."""
    root = Path(__file__).resolve().parent.parent
    skip = {'tests', 'conda', 'venv', 'node_modules', 'client'}
    hits = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip and not d.startswith('.')]
        for name in filenames:
            if not name.endswith('.py'):
                continue
            full = Path(dirpath) / name
            if 'UPDATE photos SET tags' in full.read_text(encoding='utf-8', errors='replace'):
                hits.append(full.relative_to(root).as_posix())
    assert hits == ['db/tags.py']


def test_iter_tag_pairs_matches_the_migration_parser():
    assert list(db_tags.iter_tag_pairs('/p', ' a, b ,, a ,')) == [('/p', 'a'), ('/p', 'b'), ('/p', 'a')]
    assert list(db_tags.iter_tag_pairs('/p', None)) == []
    assert list(db_tags.iter_tag_pairs('/p', '')) == []


def test_sync_on_closed_connection_raises_not_swallows(lib):
    """A real database error must surface: the caller's transaction is at stake."""
    _populate(lib)
    conn = sqlite3.connect(lib.db)
    conn.close()
    with pytest.raises(sqlite3.ProgrammingError):
        db_tags.sync_photo_tags(conn, [lib.a])
