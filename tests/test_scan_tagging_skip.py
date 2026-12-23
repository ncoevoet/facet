"""S7: the scan's post-scan tagging step loads no model when nothing needs tags.

Step 6 of ``facet._run_scan`` used to call ``resolve_scan_tagger`` (which loads the
profile's SigLIP/CLIP model) before ``run_tagging`` looked at ``tagging.enabled`` or
counted pending rows. It now decides first, on the exact predicate the tagging query
uses (``tag_existing.UNTAGGED_PREDICATE``), so skipping can never skip a photo the
query would have tagged.
"""

import contextlib
import inspect
import sqlite3
import struct
import sys
from types import SimpleNamespace

import pytest
from PIL import Image

import facet
import tag_existing
from config import ScoringConfig
from db.connection import get_connection
from db.schema import init_database
from db.tags import migrate_tags_to_lookup

_EMB = b"\x00\x01\x02\x03"


def _insert(conn, path, tags, embedding):
    conn.execute(
        "INSERT INTO photos (path, filename, tags, clip_embedding) VALUES (?, ?, ?, ?)",
        (path, path.rsplit("/", 1)[-1], tags, embedding),
    )


def _seed_mixed(db_path):
    """tags NULL, tags '', tagged, and two rows without an embedding."""
    init_database(db_path)
    with sqlite3.connect(db_path) as conn:
        _insert(conn, "/lib/null_tags.jpg", None, _EMB)
        _insert(conn, "/lib/empty_tags.jpg", "", _EMB)
        _insert(conn, "/lib/tagged.jpg", "sky,beach", _EMB)
        _insert(conn, "/lib/no_emb_null.jpg", None, None)
        _insert(conn, "/lib/no_emb_empty.jpg", "", None)
        conn.commit()


def _snapshot(db_path):
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            "SELECT path, tags, clip_embedding FROM photos ORDER BY path"
        ).fetchall()


class _AlwaysTags:
    """Tagger stand-in: every stored embedding yields one tag."""

    model_name = "ViT-L-14"

    def get_tags_from_embedding(self, embedding, threshold=0.22, max_tags=5):
        return ["sky"]


def test_tagging_commits_each_page_with_its_lookup_and_resumes(tmp_path, monkeypatch):
    db = str(tmp_path / "batches.db")
    init_database(db)
    monkeypatch.setattr(tag_existing, "_TAG_BATCH_SIZE", 2)
    paths = [f"/lib/{n}.jpg" for n in range(5)]
    with get_connection(db) as conn:
        _insert(conn, "/lib/old.jpg", "beach", None)
        for n, path in enumerate(paths):
            _insert(conn, path, None, struct.pack("f", n))
        conn.commit()
    migrate_tags_to_lookup(db)
    with get_connection(db) as conn:
        conn.execute("""
            CREATE TRIGGER fail_lookup BEFORE INSERT ON photo_tags
            WHEN NEW.photo_path = '/lib/3.jpg'
            BEGIN SELECT RAISE(ABORT, 'lookup failed'); END
        """)

    with pytest.raises(sqlite3.IntegrityError, match="lookup failed"):
        tag_existing.tag_untagged_photos(db, _AlwaysTags())

    with get_connection(db, row_factory=False) as conn:
        assert conn.execute("SELECT tags FROM photos WHERE clip_embedding IS NOT NULL ORDER BY rowid").fetchall() == [
            ("sky",), ("sky",), (None,), (None,), (None,)
        ]
        assert set(conn.execute("SELECT photo_path, tag FROM photo_tags")) == {
            ("/lib/old.jpg", "beach"), (paths[0], "sky"), (paths[1], "sky")
        }
        conn.execute("DROP TRIGGER fail_lookup")

    assert tag_existing.tag_untagged_photos(db, _AlwaysTags()) == 3
    assert tag_existing.count_untagged(db) == 0
    with get_connection(db, row_factory=False) as conn:
        assert set(conn.execute("SELECT photo_path FROM photo_tags WHERE tag='sky'")) == {(p,) for p in paths}


@pytest.mark.parametrize("force", [False, True])
def test_tagging_advances_past_an_empty_page_and_keeps_the_tail(tmp_path, monkeypatch, force):
    db = str(tmp_path / "empty.db")
    init_database(db)
    monkeypatch.setattr(tag_existing, "_TAG_BATCH_SIZE", 2)
    with get_connection(db) as conn:
        for n in range(4):
            _insert(conn, f"/lib/{n}.jpg", "old" if n == 3 else "", struct.pack("f", n))
        conn.commit()

    seen = []

    class Tagger:
        model_name = "ViT-L-14"

        def get_tags_from_embedding(self, embedding, threshold, max_tags):
            (index,) = struct.unpack("f", embedding)
            if not seen:
                # A second connection can write during inference. The next page
                # must read the new embedding, not one prefetched at startup.
                with get_connection(db) as writer:
                    writer.execute("UPDATE photos SET clip_embedding=? WHERE path='/lib/2.jpg'",
                                   (struct.pack("f", 42),))
                    writer.commit()
            assert index not in seen
            seen.append(index)
            return ["sky"] if index >= 2 else []

    assert tag_existing.tag_untagged_photos(db, Tagger(), force=force) == (2 if force else 1)
    assert seen == ([0, 1, 42, 3] if force else [0, 1, 42])
    assert [tags for _, tags, _ in _snapshot(db)] == ["", "", "sky", "sky" if force else "old"]


def test_untagged_pages_do_not_rescan_the_remaining_rows(tmp_path, monkeypatch):
    """An embedding that never clears the threshold stays untagged. Each page must
    still cost the same, or the post-scan step grows quadratically with the library."""
    monkeypatch.setattr(tag_existing, "_TAG_BATCH_SIZE", 10)
    real_connection = tag_existing.get_connection
    steps = []

    @contextlib.contextmanager
    def counted(path):
        with real_connection(path) as conn:
            conn.set_progress_handler(lambda: steps.append(1) and 0, 1)
            yield conn

    monkeypatch.setattr(tag_existing, "get_connection", counted)

    class NeverTags:
        model_name = "ViT-L-14"

        def get_tags_from_embedding(self, embedding, threshold, max_tags):
            return []

    def vm_steps(n):
        db = str(tmp_path / f"{n}.db")
        init_database(db)
        with get_connection(db) as conn:
            for i in range(n):
                _insert(conn, f"/lib/{i}.jpg", "", _EMB)
            conn.commit()
        steps.clear()
        assert tag_existing.tag_untagged_photos(db, NeverTags()) == 0
        return len(steps)

    # Linear paging doubles the work; re-reading the untagged tail quadruples it.
    assert vm_steps(800) < 2.5 * vm_steps(400)


class TestSharedPredicate:
    def test_count_untagged_matches_the_rows_the_tagging_query_selects(self, tmp_path):
        db_path = str(tmp_path / "t.db")
        _seed_mixed(db_path)

        pending = tag_existing.count_untagged(db_path)
        tagged = tag_existing.tag_untagged_photos(db_path, _AlwaysTags())

        # NULL-tag and empty-tag rows with an embedding: exactly two.
        assert pending == 2
        assert tagged == pending

    def test_an_empty_string_tag_row_counts_and_is_tagged(self, tmp_path):
        db_path = str(tmp_path / "t.db")
        init_database(db_path)
        with sqlite3.connect(db_path) as conn:
            _insert(conn, "/lib/only_empty.jpg", "", _EMB)
            conn.commit()

        assert tag_existing.count_untagged(db_path) == 1
        assert tag_existing.tag_untagged_photos(db_path, _AlwaysTags()) == 1
        assert dict((p, t) for p, t, _ in _snapshot(db_path))["/lib/only_empty.jpg"] == "sky"

    def test_a_fully_tagged_library_has_nothing_pending(self, tmp_path):
        db_path = str(tmp_path / "t.db")
        init_database(db_path)
        with sqlite3.connect(db_path) as conn:
            _insert(conn, "/lib/a.jpg", "sky", _EMB)
            _insert(conn, "/lib/b.jpg", None, None)
            conn.commit()

        assert tag_existing.count_untagged(db_path) == 0

    def test_all_three_sql_sites_use_the_one_constant(self):
        assert "tags = ''" in tag_existing.UNTAGGED_PREDICATE
        for fn in (tag_existing.tag_untagged_photos, tag_existing.main,
                   tag_existing.count_untagged):
            source = inspect.getsource(fn)
            assert "UNTAGGED_PREDICATE" in source, fn.__name__
            assert "tags IS NULL" not in source, fn.__name__


class _FakeFacet:
    def __init__(self, db_path=None, config_path=None, multi_pass=False):
        self.db_path = db_path
        self.config = ScoringConfig(config_path)
        self.model_manager = None

    def filter_unscanned_paths(self, paths):
        return set(paths)

    def commit(self):
        pass


class _NoopProcessor:
    def __init__(self, *args, **kwargs):
        self.metrics = {'photos_saved': 1}

    def process_directory(self, paths):
        pass


def _drive_scan(tmp_path, monkeypatch, *, seed, tagging_enabled=True):
    """Run ``facet.main`` over one tiny photo with the heavy pieces stubbed.

    Returns ``(db_path, calls)`` where ``calls`` counts the two model-loading entry
    points of step 6.
    """
    db_path = str(tmp_path / "scan.db")
    seed(db_path)

    photo_dir = tmp_path / "photos"
    photo_dir.mkdir()
    Image.new("RGB", (8, 8), (120, 120, 120)).save(photo_dir / "a.jpg", "JPEG")

    calls = {"resolve_scan_tagger": 0, "run_tagging": 0}

    def _resolve(scorer):
        calls["resolve_scan_tagger"] += 1
        return object()

    def _run(db, tagger, config):
        calls["run_tagging"] += 1
        return 0

    monkeypatch.setattr("processing.scorer.Facet", _FakeFacet)
    monkeypatch.setattr("processing.multi_pass.ChunkedMultiPassProcessor", _NoopProcessor)
    monkeypatch.setattr("models.model_manager.ModelManager",
                        lambda *a, **k: SimpleNamespace(text_encoder_name="clip"))
    monkeypatch.setattr("plugins.init_global_plugin_manager", lambda *a, **k: None)
    monkeypatch.setattr("processing.scorer.process_bursts", lambda *a, **k: None)
    monkeypatch.setattr("tag_existing.resolve_scan_tagger", _resolve)
    monkeypatch.setattr("tag_existing.run_tagging", _run)
    monkeypatch.setattr("db.vec.populate_vec_table", lambda *a, **k: None)
    monkeypatch.setattr(facet, "run_moment_detection", lambda *a, **k: {})
    monkeypatch.setattr(facet, "run_junk_detection", lambda *a, **k: {})
    monkeypatch.setattr(facet, "_print_scan_summary", lambda *a, **k: None)
    if not tagging_enabled:
        monkeypatch.setattr(
            ScoringConfig, "get_tagging_settings",
            lambda self: {"enabled": False, "max_tags": 5},
        )
    monkeypatch.setattr(sys, "argv", ["facet.py", str(photo_dir), "--db", db_path])

    facet.main()
    return db_path, calls


def _seed_all_tagged(db_path):
    init_database(db_path)
    with sqlite3.connect(db_path) as conn:
        _insert(conn, "/lib/a.jpg", "sky", _EMB)
        _insert(conn, "/lib/b.jpg", "beach", _EMB)
        _insert(conn, "/lib/c.jpg", None, None)
        conn.commit()


@pytest.mark.timeout(60)
class TestScanStep6:
    def test_nothing_pending_loads_no_model_and_leaves_the_tags_alone(
            self, tmp_path, monkeypatch, caplog):
        before = []

        def seed(db_path):
            _seed_all_tagged(db_path)
            before.extend(_snapshot(db_path))

        with caplog.at_level("INFO"):
            db_path, calls = _drive_scan(tmp_path, monkeypatch, seed=seed)

        assert calls == {"resolve_scan_tagger": 0, "run_tagging": 0}
        assert _snapshot(db_path) == before
        assert "No new tags assigned" in caplog.text

    def test_pending_photos_load_the_tagger_and_run_tagging_once(
            self, tmp_path, monkeypatch):
        db_path, calls = _drive_scan(tmp_path, monkeypatch, seed=_seed_mixed)

        assert calls == {"resolve_scan_tagger": 1, "run_tagging": 1}

    def test_a_photo_with_an_empty_string_tag_still_triggers_the_load(
            self, tmp_path, monkeypatch):
        def seed(db_path):
            init_database(db_path)
            with sqlite3.connect(db_path) as conn:
                _insert(conn, "/lib/a.jpg", "sky", _EMB)
                _insert(conn, "/lib/b.jpg", "", _EMB)
                conn.commit()

        _, calls = _drive_scan(tmp_path, monkeypatch, seed=seed)

        assert calls == {"resolve_scan_tagger": 1, "run_tagging": 1}

    def test_tagging_disabled_loads_nothing_even_with_pending_photos(
            self, tmp_path, monkeypatch, caplog):
        before = []

        def seed(db_path):
            _seed_mixed(db_path)
            before.extend(_snapshot(db_path))

        with caplog.at_level("INFO"):
            db_path, calls = _drive_scan(
                tmp_path, monkeypatch, seed=seed, tagging_enabled=False)

        assert calls == {"resolve_scan_tagger": 0, "run_tagging": 0}
        assert _snapshot(db_path) == before
        assert "Tagging is disabled" in caplog.text
