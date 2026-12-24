"""Tests for POST /api/cull/apply (api/routers/export.py).

Data-safety is the whole point: copy is additive and dry-run by default;
move/trash are destructive and pass through the same validated allow-list;
trashing is OS-trash gated behind viewer.cull.allow_trash; and the op is bounded
server-side to the action's actual reject state (copy=keeps, move/trash=rejects)
so a buggy client can never act outside the user's reject set. A real temp DB
backs get_db; real files under tmp_path let resolve_photo_disk_path resolve to
disk (no scan dirs in tests -> file-exists check only).
"""

import os
import shutil
import sqlite3
import stat
from pathlib import Path
from contextlib import contextmanager
from unittest import mock

import pytest

from db.schema import init_database
from db.thumbnails import save_thumbnails
from api.routers import export
from api.routers import gallery as gallery_module

_EXPORT_MODULE = "api.routers.export"
_GALLERY_MODULE = "api.routers.gallery"


@pytest.fixture()
def client(edition_client):
    return edition_client


def _db_cm(db_path):
    @contextmanager
    def _cm():
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
    return _cm


def _db(tmp_path, photos):
    """photos: list of (path, is_rejected) or (path, is_rejected, extra).

    ``extra`` is an optional dict of sequence columns (sequence_kind,
    sequence_group_id, is_sequence_lead, sequence_ev_offset, date_taken) for
    bracket/panorama fixtures.

    The schema comes from ``db.schema.init_database``, never a hand-rolled
    CREATE TABLE: ``build_photo_select_columns`` intersects the optional column
    list with the columns the database actually has, so a short fixture makes
    the endpoint legitimately drop a field and the assertion pass vacuously --
    the test stops testing instead of failing. ``date_taken`` used to be one
    such omission here, and only surfaced as an OperationalError.
    """
    db = str(tmp_path / "t.db")
    init_database(db)
    conn = sqlite3.connect(db)
    for entry in photos:
        path, rejected = entry[0], entry[1]
        extra = entry[2] if len(entry) > 2 else {}
        conn.execute(
            "INSERT INTO photos (path, filename, is_rejected, sequence_kind, "
            "sequence_group_id, is_sequence_lead, sequence_ev_offset, date_taken) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (path, path.split("/")[-1], rejected,
             extra.get("sequence_kind"), extra.get("sequence_group_id"),
             extra.get("is_sequence_lead", 0), extra.get("sequence_ev_offset"),
             extra.get("date_taken")),
        )
    conn.commit()
    conn.close()
    return db


def _lead_paths(db, kind, group_id):
    """Paths carrying ``is_sequence_lead = 1`` for a (kind, group_id) pair."""
    conn = sqlite3.connect(db)
    try:
        rows = conn.execute(
            "SELECT path FROM photos WHERE sequence_kind = ? AND sequence_group_id = ? "
            "AND is_sequence_lead = 1",
            (kind, group_id),
        ).fetchall()
    finally:
        conn.close()
    return [r[0] for r in rows]


def _make_file(tmp_path, name, content=b"DATA"):
    p = tmp_path / name
    p.write_bytes(content)
    return str(p)


class TestCullApply:
    @pytest.mark.parametrize('logical_rejected', [False, True])
    @pytest.mark.parametrize('filtered', [False, True])
    @pytest.mark.parametrize('personal', [False, True])
    @pytest.mark.parametrize('action', ['move_rejects', 'copy_keeps'])
    def test_cull_uses_logical_decision_without_rewriting_file_labels(self, client, tmp_path, monkeypatch, logical_rejected, filtered, personal, action):
        from db import logical_assets, logical_review
        from api import config as api_config

        owner = 'test' if personal else ''
        if personal:
            monkeypatch.setitem(api_config._FULL_CONFIG, 'users', {
                'test': {'role': 'admin', 'directories': [str(tmp_path)]},
                'other': {'role': 'user', 'directories': [str(tmp_path)]},
            })

        path = _make_file(tmp_path, 'logical.jpg', b'JPEG')
        raw = _make_file(tmp_path, 'logical.cr2', b'RAW')
        physical_rejected = int(not logical_rejected)
        db = _db(tmp_path, [(path, physical_rejected), (raw, physical_rejected)])
        labels = {p: dict(star_rating=0, is_favorite=0, is_rejected=physical_rejected, is_kept=0) for p in (path, raw)}
        with sqlite3.connect(db) as conn:
            conn.execute('BEGIN IMMEDIATE')
            key = logical_assets.create(conn, [path, raw], path, visibility_sql='1=1')
            logical_review.seed(conn, key, path, 1, visibility_sql='1=1')
            state = logical_review.read(conn, key, owner, labels)
            logical_review.set_fields(conn, key, owner, 1, state['revision'],
                {'is_rejected': int(logical_rejected), 'is_kept': int(not logical_rejected)},
                origin='user', visibility_sql='1=1', file_labels=labels, input_token=state['input_token'])
        target = tmp_path / 'rejects'
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}._allowed_export_roots', return_value=[str(tmp_path)]),
        ):
            response = client.post('/api/cull/apply', json={
                **({'filters': {'type': '', 'hide_rejected': 'false'}} if filtered else {'paths': [path]}),
                'action': action, 'target_dir': str(target),
                'dry_run': False, 'include_companions': False,
            })
        assert response.status_code == 200, response.text
        qualifies = logical_rejected if action == 'move_rejects' else not logical_rejected
        assert response.json()['matched'] == int(qualifies)
        assert response.json()['excluded_by_state'] == int(not qualifies)
        assert response.json()['moved' if action == 'move_rejects' else 'copied'] == int(qualifies)
        assert Path(path).exists() is (not qualifies or action == 'copy_keeps')
        assert (target / 'logical.jpg').exists() is qualifies
        assert Path(raw).read_bytes() == b'RAW'
        with sqlite3.connect(db) as conn:
            assert dict(conn.execute('SELECT path,is_rejected FROM photos')) == {path: physical_rejected, raw: physical_rejected}

    def test_logical_cull_refuses_hidden_companion_before_moving_any_file(self, client, tmp_path, monkeypatch):
        from api import config as api_config
        from db import logical_assets

        visible = tmp_path / 'visible'
        hidden = tmp_path / 'hidden'
        visible.mkdir()
        hidden.mkdir()
        path = _make_file(visible, 'pair.jpg', b'JPEG')
        raw = _make_file(hidden, 'private.cr2', b'RAW')
        db = _db(tmp_path, [(path, 1), (raw, 1)])
        with sqlite3.connect(db) as conn:
            conn.execute('BEGIN IMMEDIATE')
            logical_assets.create(conn, [path, raw], path, visibility_sql='1=1')
        monkeypatch.setitem(api_config._FULL_CONFIG, 'users', {
            'test': {'role': 'user', 'directories': [str(visible)]},
            'other': {'role': 'admin', 'directories': [str(tmp_path)]},
        })
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}._allowed_export_roots', return_value=[str(tmp_path)]),
        ):
            response = client.post('/api/cull/apply', json={
                'paths': [path], 'action': 'move_rejects', 'target_dir': str(tmp_path / 'out'),
                'dry_run': False, 'include_companions': False,
            })
        assert response.status_code == 404, response.text
        assert raw not in response.text and 'private.cr2' not in response.text
        assert Path(path).read_bytes() == b'JPEG'
        assert Path(raw).read_bytes() == b'RAW'
        assert not (tmp_path / 'out').exists()

    @pytest.mark.parametrize('exclude_alias', [False, True])
    def test_sequence_expansion_uses_primaries_and_respects_alias_exclusion(self, client, tmp_path, exclude_alias):
        from db import logical_assets, logical_review

        paths = [_make_file(tmp_path, name, name.encode()) for name in ('a.jpg', 'a.cr2', 'b.jpg', 'b.cr2')]
        extra = {'sequence_kind': 'panorama', 'sequence_group_id': 7, 'is_sequence_lead': 1}
        db = _db(tmp_path, [(path, 1, extra) for path in paths])
        with sqlite3.connect(db) as conn:
            conn.execute('BEGIN IMMEDIATE')
            for jpg, raw in (paths[:2], paths[2:]):
                key = logical_assets.create(conn, [jpg, raw], jpg, visibility_sql='1=1')
                logical_review.seed(conn, key, jpg, 1, visibility_sql='1=1')
        target = tmp_path / 'out'
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}._allowed_export_roots', return_value=[str(tmp_path)]),
        ):
            response = client.post('/api/cull/apply', json={
                'paths': [paths[0]], 'exclude': [paths[3]] if exclude_alias else [],
                'action': 'move_rejects', 'target_dir': str(target), 'dry_run': False,
                'include_companions': False, 'include_sequence_siblings': True,
            })
        assert response.status_code == 200, response.text
        assert response.json()['moved'] == (1 if exclude_alias else 2)
        assert (target / 'a.jpg').read_bytes() == b'a.jpg'
        assert (target / 'b.jpg').exists() is not exclude_alias
        assert Path(paths[1]).read_bytes() == b'a.cr2'
        assert Path(paths[3]).read_bytes() == b'b.cr2'
        if exclude_alias:
            assert Path(paths[2]).read_bytes() == b'b.jpg'

    @pytest.mark.parametrize('reason', ['hidden', 'missing_primary'])
    @pytest.mark.parametrize('expand', [False, True])
    def test_declined_sequence_expansion_needs_no_sibling_write_authority(self, client, tmp_path, monkeypatch, reason, expand):
        from api import config as api_config
        from db import logical_assets, logical_review

        visible = tmp_path / 'visible'
        other = tmp_path / 'other'
        visible.mkdir()
        other.mkdir()
        selected = _make_file(visible, 'selected.jpg', b'SELECTED')
        jpg = _make_file(visible, 'sibling.jpg', b'JPEG')
        raw = _make_file(other if reason == 'hidden' else visible, 'sibling.cr2', b'RAW')
        extra = {'sequence_kind': 'panorama', 'sequence_group_id': 7, 'is_sequence_lead': 1}
        db = _db(tmp_path, [(path, 1, extra) for path in (selected, jpg, raw)])
        with sqlite3.connect(db) as conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.executemany('INSERT INTO user_preferences(user_id,photo_path,is_rejected,is_kept) VALUES (?,?,1,0)',
                             [('test', path) for path in (selected, jpg, raw)])
            key = logical_assets.create(conn, [jpg, raw], jpg, visibility_sql='1=1')
            logical_review.seed(conn, key, jpg, 1, visibility_sql='1=1')
            if reason == 'missing_primary':
                conn.execute('UPDATE logical_assets SET primary_path=NULL,revision=revision+1 WHERE id=?', (key,))
        monkeypatch.setitem(api_config._FULL_CONFIG, 'users', {
            'test': {'role': 'user', 'directories': [str(visible)]},
            'other': {'role': 'admin', 'directories': [str(tmp_path)]},
        })
        target = tmp_path / 'out'
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}._allowed_export_roots', return_value=[str(tmp_path)]),
        ):
            response = client.post('/api/cull/apply', json={
                'paths': [selected], 'action': 'move_rejects', 'target_dir': str(target),
                'dry_run': False, 'include_companions': False, 'include_sequence_siblings': expand,
            })
        if expand:
            assert response.status_code == (404 if reason == 'hidden' else 409), response.text
            assert Path(selected).read_bytes() == b'SELECTED'
            assert not target.exists()
        else:
            assert response.status_code == 200, response.text
            assert response.json()['moved'] == 1
            assert (target / 'selected.jpg').read_bytes() == b'SELECTED'
        assert Path(jpg).read_bytes() == b'JPEG'
        assert Path(raw).read_bytes() == b'RAW'

    def test_mapped_preview_preserves_disk_targets_and_authorized_thumbnail_identity(self, client, tmp_path):
        from io import BytesIO
        from PIL import Image
        from api import config

        disk = _make_file(tmp_path, 'mapped.jpg')
        companion = _make_file(tmp_path, 'mapped.xmp')
        stored = '/remote/library/mapped.jpg'
        kept = '/remote/library/kept.jpg'
        db = _db(tmp_path, [(stored, 1), (kept, 0)])
        buffer = BytesIO()
        Image.new('RGB', (20, 20), 'red').save(buffer, format='JPEG')
        blob = buffer.getvalue()
        with sqlite3.connect(db) as conn:
            save_thumbnails(conn, [(stored, blob)])
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch('api.routers.thumbnails.get_read_db', _db_cm(db)),
            mock.patch.dict(config.VIEWER_CONFIG, {'path_mapping': {'/remote/library': str(tmp_path)},
                                                 'scan_directories': [str(tmp_path)]}),
            mock.patch(f'{_EXPORT_MODULE}._allowed_export_roots', return_value=[str(tmp_path)]),
        ):
            response = client.post('/api/cull/apply', json={
                'paths': [stored, kept], 'action': 'move_rejects', 'target_dir': str(tmp_path / 'out'),
                'include_companions': True,
            })
            assert response.status_code == 200
            preview = response.json()
            real = os.path.realpath(disk)
            assert preview['would_move'] == [real, os.path.realpath(companion)]
            [item] = preview['items']
            assert item['path'] == stored
            assert item['files'] == [real, os.path.realpath(companion)]
            assert item['size_bytes'] == os.path.getsize(real) + os.path.getsize(companion)
            assert preview['excluded_by_state'] == 1
            thumb = client.get('/thumbnail', params={'path': item['path'], 'size': 320})
            assert thumb.status_code == 200
            assert thumb.content == blob
        assert Path(disk).read_bytes() == b'DATA'
        assert Path(companion).read_bytes() == b'DATA'
        assert not (tmp_path / 'out').exists()

    def test_copy_keeps_dry_run_writes_nothing(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        target = str(tmp_path / "keepers")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [path], "action": "copy_keeps", "target_dir": target,
                "dry_run": True, "include_companions": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["dry_run"] is True
        assert body["would_copy"] == [path]
        assert body["excluded_by_state"] == 0
        assert not os.path.exists(target)

    def test_copy_keeps_real_copies_and_keeps_original(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        target = str(tmp_path / "keepers")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [path], "action": "copy_keeps", "target_dir": target,
                "dry_run": False, "include_companions": False,
            })
        assert resp.status_code == 200
        assert resp.json()["copied"] == 1
        assert os.path.isfile(os.path.join(target, "a.jpg"))
        assert os.path.isfile(path)  # original untouched

    def test_companions_included_in_preview(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        raw = _make_file(tmp_path, "a.cr2")
        sidecar = _make_file(tmp_path, "a.jpg.xmp")
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [path], "action": "copy_keeps", "target_dir": str(tmp_path / "k"),
                "dry_run": True, "include_companions": True,
            })
        assert resp.status_code == 200
        would = set(resp.json()["would_copy"])
        assert {path, raw, sidecar} <= would

    @pytest.mark.parametrize("action, rejected", [("copy_keeps", 0), ("move_rejects", 1)])
    def test_a_photo_and_its_sidecars_get_the_same_new_name(self, client, tmp_path, action, rejected):
        """Another program finds `shot.raf.xmp` by the name of `shot.raf`: beside the `shot.raf` of
        another photo it would give that photo these edits."""
        source, target = tmp_path / "source", tmp_path / "target"
        source.mkdir()
        target.mkdir()
        names = ("shot.jpg", "shot.raf", "shot.xmp", "shot.jpg.xmp", "shot.raf.xmp", "shot.raf.dtdata")
        for name in names:
            _make_file(source, name, name.encode())
        other = _make_file(target, "shot.raf", b"another photo")
        photo = str(source / "shot.jpg")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(_db(tmp_path, [(photo, rejected)]))),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [photo], "action": action, "target_dir": str(target),
                "dry_run": False, "include_companions": True,
            })
        assert resp.status_code == 200, resp.text
        assert Path(other).read_bytes() == b"another photo"
        assert {p.name: p.read_bytes() for p in target.iterdir() if str(p) != other} == {
            name.replace("shot", "shot_1"): name.encode() for name in names}

    @pytest.mark.parametrize("action", ["move_rejects", "trash_rejects", "delete"])
    def test_a_raw_that_cannot_be_removed_keeps_its_sidecars(self, client, tmp_path, action):
        """The RAW stays in the library (locked by another program), so its edits stay beside it."""
        source, target = tmp_path / "source", tmp_path / "target"
        source.mkdir()
        target.mkdir()
        for name in ("shot.jpg", "shot.raf", "shot.xmp", "shot.jpg.xmp", "shot.raf.xmp", "shot.raf.dtdata"):
            _make_file(source, name)
        photo = str(source / "shot.jpg")

        def remove(src, dest=None):
            if src.endswith(".raf"):
                raise PermissionError("in use")
            Path(src).replace(dest or target / Path(src).name)

        body = {"paths": [photo], "dry_run": False, "include_companions": True}
        if action != "delete":
            body |= {"action": action, "target_dir": str(target)}
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(_db(tmp_path, [(photo, 1)]))),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
            mock.patch(f"{_EXPORT_MODULE}.shutil.move", side_effect=remove),
            mock.patch.dict("sys.modules", {"send2trash": mock.Mock(send2trash=remove)}),
        ):
            resp = client.post("/api/photo/delete" if action == "delete" else "/api/cull/apply", json=body)
        assert resp.status_code == 200, resp.text
        result = resp.json()
        assert result["moved" if action == "move_rejects" else "trashed"] == 2
        assert result["errors"] == ({str(source / "shot.raf"): "in use"} if action == "delete" else 1)
        assert sorted(p.name for p in target.iterdir()) == ["shot.jpg", "shot.jpg.xmp"]
        assert sorted(p.name for p in source.iterdir()) == [
            "shot.raf", "shot.raf.dtdata", "shot.raf.xmp", "shot.xmp"]

    @pytest.mark.parametrize("action, rejected, stays", [
        ("copy_keeps", 0, ["shot.acr", "shot.dtdata", "shot.raf", "shot.xmp"]),
        ("trash_rejects", 1, ["shot.xmp"]),
    ])
    def test_a_locked_sidecar_does_not_hold_back_the_others(self, client, tmp_path, action, rejected, stays):
        """All three are named after the photo without its extension; only the photo decides over them."""
        source, target = tmp_path / "source", tmp_path / "target"
        source.mkdir()
        target.mkdir()
        for name in ("shot.raf", "shot.acr", "shot.dtdata", "shot.xmp"):
            _make_file(source, name)
        photo = str(source / "shot.raf")
        copy = shutil.copyfile

        def refuse_xmp(src, dest=None):
            if src.endswith(".xmp"):
                raise PermissionError("in use")
            copy(src, dest or target / os.path.basename(src))
            if dest is None:
                os.unlink(src)

        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(_db(tmp_path, [(photo, rejected)]))),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
            mock.patch.multiple(f"{_EXPORT_MODULE}.shutil", copy2=refuse_xmp, copyfile=refuse_xmp),
            mock.patch.dict("sys.modules", {"send2trash": mock.Mock(send2trash=refuse_xmp)}),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [photo], "action": action, "target_dir": str(target),
                "dry_run": False, "include_companions": True,
            })
        assert resp.status_code == 200, resp.text
        assert resp.json()["errors"] == 1
        assert sorted(p.name for p in target.iterdir()) == ["shot.acr", "shot.dtdata", "shot.raf"]
        assert sorted(p.name for p in source.iterdir()) == stays

    @pytest.mark.parametrize('protected', [False, True])
    def test_a_photo_that_cannot_be_deleted_leaves_no_copy_in_the_target(self, client, tmp_path, protected):
        """Windows, photo open in a program or write-protected: the move copies it and then cannot delete it."""
        photo = _make_file(tmp_path, "open.jpg")
        if protected:
            os.chmod(photo, stat.S_IREAD)
        target = tmp_path / "rejects"
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(_db(tmp_path, [(photo, 1)]))),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
            mock.patch("shutil.os.rename", side_effect=PermissionError("in use")),
            mock.patch("shutil.os.unlink", side_effect=PermissionError("in use")),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [photo], "action": "move_rejects", "target_dir": str(target), "dry_run": False,
            })
        assert resp.status_code == 200, resp.text
        assert (resp.json()["moved"], resp.json()["errors"]) == (0, 1)
        assert Path(photo).read_bytes() == b"DATA"
        assert list(target.iterdir()) == []

    def test_the_copy_of_a_photo_locked_on_a_mac_is_deleted_too(self, tmp_path, monkeypatch):
        copy, delete, locks = _make_file(tmp_path, "locked.jpg"), os.remove, ["uchg"]

        def delete_unlocked(path):
            if locks:
                raise PermissionError("locked")
            delete(path)
        monkeypatch.setattr(os, "remove", delete_unlocked)
        monkeypatch.setattr(os, "chflags", lambda path, flags: locks.clear(), raising=False)
        export._remove_copy(copy)
        assert not os.path.exists(copy)

    def test_the_moved_photo_stays_when_the_move_fails_after_the_delete(self, tmp_path, monkeypatch):
        photo, dest = Path(_make_file(tmp_path, "a.jpg")), tmp_path / "b.jpg"
        move = shutil.move

        def move_then_fail(src, target):
            move(src, target)
            raise OSError("lost the drive")
        monkeypatch.setattr(shutil, "move", move_then_fail)
        with pytest.raises(OSError, match="lost the drive"):
            export._move_file(str(photo), str(dest))
        assert (photo.exists(), dest.read_bytes()) == (False, b"DATA")

    def test_copy_keeps_excludes_rejected_photos(self, client, tmp_path):
        keep = _make_file(tmp_path, "keep.jpg")
        reject = _make_file(tmp_path, "reject.jpg")
        db = _db(tmp_path, [(keep, 0), (reject, 1)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [keep, reject], "action": "copy_keeps", "target_dir": str(tmp_path / "k"),
                "dry_run": True, "include_companions": False,
            })
        body = resp.json()
        assert body["would_copy"] == [keep]  # the rejected one is excluded
        assert body["excluded_by_state"] == 1

    def test_move_only_acts_on_rejected_photos(self, client, tmp_path):
        keep = _make_file(tmp_path, "keep.jpg")
        reject = _make_file(tmp_path, "reject.jpg")
        db = _db(tmp_path, [(keep, 0), (reject, 1)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [keep, reject], "action": "move_rejects",
                "target_dir": str(tmp_path / "out"), "dry_run": True,
            })
        body = resp.json()
        assert body["would_move"] == [reject]  # the kept one is never moved
        assert body["excluded_by_state"] == 1

    def test_move_outside_allowlist_403(self, client, tmp_path):
        """The 403 names the config key and the resolved roots so a container
        user hitting 'Cull to folder' can fix their own config instead of
        getting a bare 'Access denied' (see discussion #106)."""
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 1)])
        allowed = str(tmp_path / "allowed")
        evil = str(tmp_path / "evil")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[allowed]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [path], "action": "move_rejects", "target_dir": evil,
                "dry_run": False,
            })
        assert resp.status_code == 403
        assert os.path.isfile(path)  # never moved
        detail = resp.json()["detail"]
        assert "viewer.export.allowed_target_dirs" in detail
        assert allowed in detail

    def test_move_requires_target_dir(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 1)])
        with mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)):
            resp = client.post("/api/cull/apply", json={
                "paths": [path], "action": "move_rejects", "dry_run": True,
            })
        assert resp.status_code == 400

    def test_trash_disabled_by_default_403(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 1)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": False}}),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [path], "action": "trash_rejects", "dry_run": True,
            })
        assert resp.status_code == 403
        assert os.path.isfile(path)

    def test_trash_without_send2trash_400(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 1)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": None}),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [path], "action": "trash_rejects", "dry_run": True,
            })
        assert resp.status_code == 400
        assert os.path.isfile(path)
        # Fix 8: pin the remedy text, not just the status code, so a
        # regression to a stale or broken message is visible -- export.py's
        # restart guidance (Fix 9) depends on this substring surviving.
        assert "pip install send2trash" in resp.json()["detail"]

    def test_requires_paths_or_filters(self, client, tmp_path):
        db = _db(tmp_path, [])
        with mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)):
            resp = client.post("/api/cull/apply", json={"action": "copy_keeps"})
        assert resp.status_code == 400

    def test_not_visible_paths_are_counted_separately_from_excluded_by_state(self, client, tmp_path):
        """A5#4: a path that isn't in the DB at all (or isn't visible to this
        user) used to vanish from every count -- neither acted on nor
        reported, so matching + excluded_by_state never reconciled with
        len(paths). It must show up as not_visible instead."""
        keep = _make_file(tmp_path, "keep.jpg")
        reject = _make_file(tmp_path, "reject.jpg")
        missing = str(tmp_path / "never_scanned.jpg")  # not in the DB at all
        db = _db(tmp_path, [(keep, 0), (reject, 1)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [keep, reject, missing], "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
                "include_companions": False,
            })
        body = resp.json()
        assert body["would_copy"] == [keep]
        assert body["excluded_by_state"] == 1  # reject
        assert body["not_visible"] == 1  # missing
        # The three counts now reconcile with the request's own path count.
        assert len(body["would_copy"]) + body["excluded_by_state"] + body["not_visible"] == 3


_BRACKET = "bracket"
_PANORAMA = "panorama"


class TestCullApplyFilterScope:
    """The ``filters`` branch must resolve the rows the gallery would show.

    The client used to send an explicit path list here, so this branch was
    never exercised and its resolver skipped ``_prepare_gallery_params`` -- the
    step that expands the Photo Type presets. ``type=aerial`` therefore reached
    ``_build_gallery_where`` as an unknown key, was dropped, and the cull
    resolved to the WHOLE library view on an endpoint that moves and trashes
    files.
    """

    @staticmethod
    def _categorised_db(tmp_path, rows):
        """``rows``: (path, category) pairs. Schema from ``init_database``."""
        db = str(tmp_path / "cat.db")
        init_database(db)
        conn = sqlite3.connect(db)
        for path, category in rows:
            conn.execute(
                "INSERT INTO photos (path, filename, category, is_rejected) "
                "VALUES (?, ?, ?, 0)",
                (path, os.path.basename(path), category),
            )
        conn.commit()
        conn.close()
        return db

    def test_a_photo_type_preset_narrows_the_cull(self, client, tmp_path):
        aerial = _make_file(tmp_path, "aerial.jpg")
        field = _make_file(tmp_path, "field.jpg")
        street = _make_file(tmp_path, "street.jpg")
        db = self._categorised_db(tmp_path, [
            (aerial, "aerial"), (field, "landscape"), (street, "street"),
        ])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"type": "aerial"}, "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["would_copy"] == [aerial]
        assert body["matched"] == 1

    def test_a_filter_the_where_builder_knows_still_narrows(self, client, tmp_path):
        aerial = _make_file(tmp_path, "aerial.jpg")
        field = _make_file(tmp_path, "field.jpg")
        db = self._categorised_db(tmp_path, [(aerial, "aerial"), (field, "landscape")])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"category": "landscape"}, "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
            })
        assert resp.status_code == 200
        assert resp.json()["would_copy"] == [field]

    def test_the_darkroom_all_rejects_scope_reaches_hidden_rejects_only(self, client, tmp_path):
        """The darkroom's "Trash rejects" button sends this scope (``ALL_REJECTS_SCOPE``
        in burst-culling.component.ts); a rejected non-lead burst frame, hidden by
        default, must still be reached, and no kept photo may enter the scope."""
        kept = _make_file(tmp_path, "kept.jpg")
        rejected = _make_file(tmp_path, "rejected.jpg")
        burst_reject = _make_file(tmp_path, "burst.jpg")
        db = str(tmp_path / "rejects.db")
        init_database(db)
        conn = sqlite3.connect(db)
        conn.executemany(
            "INSERT INTO photos (path, filename, is_rejected, burst_group_id, is_burst_lead) "
            "VALUES (?, ?, ?, ?, ?)",
            [(kept, "kept.jpg", 0, 1, 1), (rejected, "rejected.jpg", 1, None, 0),
             (burst_reject, "burst.jpg", 1, 1, 0)],
        )
        conn.commit()
        conn.close()
        scope = {"show_rejected": "1", "type": "", "hide_blinks": "false", "hide_bursts": "false",
                 "hide_duplicates": "false", "hide_brackets": "false", "hide_panoramas": "false"}
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch.dict(gallery_module.VIEWER_CONFIG, {
                'defaults': {**gallery_module.VIEWER_CONFIG['defaults'], 'type': 'restricted-default'},
            }),
            mock.patch.dict(gallery_module.TYPE_FILTERS, {'restricted-default': {'camera': 'Canon'}}),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": scope, "action": "move_rejects",
                "target_dir": str(tmp_path / "out"), "dry_run": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert sorted(body["would_move"]) == sorted([rejected, burst_reject])
        assert body["excluded_by_state"] == 0

    def test_all_rejects_trash_apply_uses_callers_state_and_preserves_library_rows(
        self, client, tmp_path, monkeypatch,
    ):
        """A culling reject remains actionable even when it is rated/favourited.

        Files are shared, while reject state belongs to the authenticated caller:
        another user's reject alone must not qualify, and another user's Keep
        does not veto a caller's reject under the existing cull policy.
        """
        from api import config as api_config

        plain = _make_file(tmp_path, 'plain-reject.jpg', b'plain')
        rated = _make_file(tmp_path, 'rated-reject.jpg', b'rated')
        shared = _make_file(tmp_path, 'shared-reject.jpg', b'shared')
        other_only = _make_file(tmp_path, 'other-user-reject.jpg', b'other')
        kept = _make_file(tmp_path, 'kept.jpg', b'kept')
        paths = [plain, rated, shared, other_only, kept]
        db = _db(tmp_path, [(path, 1) for path in paths])
        monkeypatch.setitem(api_config._FULL_CONFIG, 'users', {
            'test': {'role': 'admin', 'directories': [str(tmp_path)]},
            'other': {'role': 'user', 'directories': [str(tmp_path)]},
        })
        with sqlite3.connect(db) as conn:
            conn.executemany(
                'INSERT INTO user_preferences '
                '(user_id, photo_path, is_rejected, is_kept, is_favorite, star_rating) '
                'VALUES (?, ?, ?, ?, ?, ?)',
                [('test', plain, 1, 0, 0, 0), ('test', rated, 1, 0, 1, 5),
                 ('test', shared, 1, 0, 0, 0), ('test', other_only, 0, 1, 0, 0),
                 ('test', kept, 0, 1, 1, 4), ('other', other_only, 1, 0, 0, 0),
                 ('other', shared, 0, 1, 1, 5)],
            )
            original_preferences = conn.execute(
                'SELECT * FROM user_preferences ORDER BY user_id, photo_path',
            ).fetchall()
        trash_dir = tmp_path / 'fake-os-trash'
        trash_dir.mkdir()
        send = mock.Mock(side_effect=lambda path: Path(path).replace(trash_dir / Path(path).name))
        request = {
            'filters': {'show_rejected': '1', 'type': '', 'hide_blinks': 'false',
                        'hide_bursts': 'false', 'hide_duplicates': 'false',
                        'hide_brackets': 'false', 'hide_panoramas': 'false'},
            'action': 'trash_rejects', 'include_companions': False,
        }
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
            mock.patch.dict('sys.modules', {'send2trash': mock.Mock(send2trash=send)}),
        ):
            preview = client.post('/api/cull/apply', json=request)
            assert preview.status_code == 200, preview.text
            assert set(preview.json()['would_trash']) == {plain, rated, shared}
            send.assert_not_called()
            assert all(Path(path).is_file() for path in paths)
            result = client.post('/api/cull/apply', json={
                **request, 'dry_run': False, 'preview_digest': preview.json()['preview_digest'],
            })
        assert result.status_code == 200, result.text
        assert result.json()['trashed'] == 3
        assert result.json()['errors'] == 0
        assert [call.args[0] for call in send.call_args_list].count(rated) == 1
        assert set(call.args[0] for call in send.call_args_list) == {plain, rated, shared}
        for path, content in ((plain, b'plain'), (rated, b'rated'), (shared, b'shared')):
            assert not Path(path).exists()
            assert (trash_dir / Path(path).name).read_bytes() == content
        assert Path(other_only).read_bytes() == b'other'
        assert Path(kept).read_bytes() == b'kept'
        assert _remaining_paths(db) == set(paths)
        with sqlite3.connect(db) as conn:
            assert conn.execute(
                'SELECT * FROM user_preferences ORDER BY user_id, photo_path',
            ).fetchall() == original_preferences

    def test_exclude_narrows_the_filter_set(self, client, tmp_path):
        keep = _make_file(tmp_path, "keep.jpg")
        drop = _make_file(tmp_path, "drop.jpg")
        db = self._categorised_db(tmp_path, [(keep, "aerial"), (drop, "aerial")])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"type": "aerial"}, "exclude": [drop],
                "action": "copy_keeps", "target_dir": str(tmp_path / "k"),
                "dry_run": True,
            })
        assert resp.status_code == 200
        assert resp.json()["would_copy"] == [keep]

    def test_exclude_can_only_narrow_a_destructive_action(self, client, tmp_path):
        rejected = _make_file(tmp_path, "r.jpg")
        db = self._categorised_db(tmp_path, [(rejected, "aerial")])
        conn = sqlite3.connect(db)
        conn.execute("UPDATE photos SET is_rejected = 1")
        conn.commit()
        conn.close()
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"type": "aerial"}, "exclude": [rejected],
                "action": "move_rejects", "target_dir": str(tmp_path / "k"),
                "dry_run": False,
            })
        assert resp.status_code == 200
        assert resp.json()["moved"] == 0
        assert os.path.isfile(rejected)

    def test_a_malformed_filter_set_is_422_not_500(self, client, tmp_path):
        photo = _make_file(tmp_path, "a.jpg")
        db = self._categorised_db(tmp_path, [(photo, "aerial")])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"per_page": "99999"}, "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
            })
        assert resp.status_code == 422

    @staticmethod
    def _album_db(tmp_path, member_paths, other_paths):
        """Photos split between album 1 and no album at all."""
        db = str(tmp_path / "album.db")
        init_database(db)
        conn = sqlite3.connect(db)
        for path in member_paths + other_paths:
            conn.execute(
                "INSERT INTO photos (path, filename, is_rejected) VALUES (?, ?, 0)",
                (path, os.path.basename(path)),
            )
        conn.execute("INSERT INTO albums (id, user_id, name) VALUES (1, NULL, 'trip')")
        conn.executemany(
            "INSERT INTO album_photos (album_id, photo_path) VALUES (1, ?)",
            [(p,) for p in member_paths],
        )
        conn.commit()
        conn.close()
        return db

    def test_an_album_scoped_cull_is_narrowed_to_its_members(self, client, tmp_path):
        """The album filter must scope the destructive path like it scopes the grid."""
        inside = _make_file(tmp_path, "inside.jpg")
        outside = _make_file(tmp_path, "outside.jpg")
        db = self._album_db(tmp_path, [inside], [outside])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"album_id": "1"}, "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
            })
        assert resp.status_code == 200, resp.text
        assert resp.json()["would_copy"] == [inside]

    def test_an_unknown_album_is_404_like_the_gallery_get(self, client, tmp_path):
        """The album access check guarded the READ paths only.

        ``gallery_scope_sql`` was reached here directly, so a POST body naming
        an album the caller cannot open resolved its rows anyway -- on the
        endpoint that moves and trashes files. Same status as
        ``GET /api/photos?album_id=99`` (tests/test_gallery.py), and no file
        touched.
        """
        inside = _make_file(tmp_path, "inside.jpg")
        db = self._album_db(tmp_path, [inside], [])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"album_id": "99"}, "action": "move_rejects",
                "target_dir": str(tmp_path / "k"), "dry_run": False,
            })
        assert resp.status_code == 404, resp.text
        assert os.path.isfile(inside)
        assert not os.path.exists(str(tmp_path / "k"))


class TestCullApplyOnlyFilters:
    """A whole-view cull of ``blinks_only`` / ``duplicates_only`` / ``show_rejected``
    must resolve the rows ``GET /api/photos`` shows for the same filters: the
    default-on hide toggles would otherwise drop members of the set the filter
    names, on an endpoint that moves and trashes files. Every case asserts both
    the explicit expected set and equality with the grid's own path set. The seed
    mirrors ``tests/test_gallery.py::TestOnlyFilters._seed`` (plus a rejected
    burst member), which pins the grid side.

    Rows go into the shared session database through ``seed_photos_prefix``
    under a per-test ``tmp_path`` prefix, so the real files the cull needs
    on disk and the rows live under one prefix and are cleaned up together.
    """

    @staticmethod
    def _seed(tmp_path, seed_photos_prefix):
        extras = {
            "plain": {},
            "blink": {"is_blink": 1},
            "dup_lead": {"duplicate_group_id": 7, "is_duplicate_lead": 1},
            "dup_copy": {"duplicate_group_id": 7, "is_duplicate_lead": 0},
            "dup_burst": {"duplicate_group_id": 7, "is_duplicate_lead": 0,
                          "burst_group_id": 3, "is_burst_lead": 0},
            "rejected": {"is_rejected": 1},
            "burst_reject": {"is_rejected": 1, "burst_group_id": 4, "is_burst_lead": 0},
            # the burst lead, so burst_reject is a hidden non-lead member
            "lead": {"burst_group_id": 4, "is_burst_lead": 1},
        }
        paths = {n: _make_file(tmp_path, n + ".jpg") for n in extras}
        seed_photos_prefix(os.path.join(str(tmp_path), ""), [
            {"path": paths[n], "filename": n + ".jpg", **extra} for n, extra in extras.items()
        ])
        return paths

    def _check(self, client, tmp_path, action, filters, expected):
        prefix = os.path.join(str(tmp_path), "")
        filters = {"hide_blinks": "1", **filters}
        with mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]):
            resp = client.post("/api/cull/apply", json={
                "filters": filters, "action": action,
                "target_dir": str(tmp_path / "k"), "dry_run": True,
            })
        assert resp.status_code == 200, resp.text
        body = resp.json()
        culled = set(body["would_copy"] if action == "copy_keeps" else body["would_move"])
        grid = client.get("/api/photos", params={**filters, "per_page": 100})
        assert grid.status_code == 200, grid.text
        shown = {p["path"] for p in grid.json()["photos"] if p["path"].startswith(prefix)}
        assert culled == expected
        assert shown == expected, "the grid disagrees with the cull scope"

    def test_blinks_only_resolves_the_blink_rows(self, client, tmp_path, seed_photos_prefix):
        p = self._seed(tmp_path, seed_photos_prefix)
        self._check(client, tmp_path, "copy_keeps", {"blinks_only": "1"}, {p["blink"]})

    def test_blinks_only_accepts_the_boolean_spelling(self, client, tmp_path, seed_photos_prefix):
        p = self._seed(tmp_path, seed_photos_prefix)
        self._check(client, tmp_path, "copy_keeps", {"blinks_only": "true"}, {p["blink"]})

    def test_duplicates_only_overrides_the_hide_toggles(self, client, tmp_path, seed_photos_prefix):
        p = self._seed(tmp_path, seed_photos_prefix)
        want = {p["dup_lead"], p["dup_copy"], p["dup_burst"]}
        self._check(client, tmp_path, "copy_keeps", {"duplicates_only": "1"}, want)
        self._check(client, tmp_path, "copy_keeps",
                    {"duplicates_only": "1", "hide_bursts": "1", "hide_duplicates": "1"}, want)

    def test_show_rejected_reaches_a_hidden_burst_member(self, client, tmp_path, seed_photos_prefix):
        p = self._seed(tmp_path, seed_photos_prefix)
        self._check(client, tmp_path, "move_rejects",
                    {"show_rejected": "true", "hide_bursts": "1"},
                    {p["rejected"], p["burst_reject"]})

    def test_only_filters_combine_with_other_filters(self, client, tmp_path, seed_photos_prefix):
        p = self._seed(tmp_path, seed_photos_prefix)
        conn = sqlite3.connect(os.environ["DB_PATH"])
        conn.execute("UPDATE photos SET category = 'street' WHERE path = ?", (p["dup_copy"],))
        conn.commit()
        conn.close()
        self._check(client, tmp_path, "copy_keeps",
                    {"duplicates_only": "1", "category": "street"}, {p["dup_copy"]})


class TestCullApplyFilterScopeIsBounded:
    """The ``filters`` branch must be bounded, like the sidecar export branch.

    ``_selected_paths`` was called here with no cap at all, so a whole-library
    filter set resolved to every path the library holds on an endpoint that
    moves and trashes files. Mirrors
    ``tests.test_export.TestExportSidecarsFilterScopeIsBounded``, with its own
    cap constant (``_CULL_FILTER_MAX``) rather than reusing the sidecar one:
    the per-photo cost that justifies a cap differs (cull does one
    ``shutil.move``/``copy2`` or ``send2trash`` call per photo rather than two
    ``exiftool`` subprocesses), even though both caps are 10000 today.
    """

    def test_the_cap_matches_the_explicit_path_limit(self):
        """Both request forms bound the same work, so both bound it the same."""
        from api.routers.export import CullApplyRequest, _CULL_FILTER_MAX

        paths_max = CullApplyRequest.model_fields["paths"].metadata[0].max_length
        assert _CULL_FILTER_MAX == paths_max == 10000

    def test_a_view_over_the_cap_is_refused_even_as_a_dry_run(self, client, tmp_path):
        paths = [_make_file(tmp_path, f"cap{i}.jpg") for i in range(3)]
        db = TestCullApplyFilterScope._categorised_db(
            tmp_path, [(p, "capped") for p in paths]
        )
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
            mock.patch(f"{_EXPORT_MODULE}._CULL_FILTER_MAX", 2),
        ):
            # dry_run True (the endpoint's own default) so an over-cap preview
            # cannot be used to do the unbounded work the real run is refused for.
            resp = client.post("/api/cull/apply", json={
                "filters": {"category": "capped"}, "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
            })
        assert resp.status_code == 412, resp.text
        detail = resp.json()["detail"]
        # Names the count AND the limit: "too many" alone leaves the user with
        # no idea how far to narrow.
        assert "3" in detail and "2" in detail
        # Refused before any I/O, dry-run or not.
        assert not os.path.exists(str(tmp_path / "k"))

    def test_a_view_at_the_cap_still_proceeds(self, client, tmp_path):
        paths = [_make_file(tmp_path, f"cap{i}.jpg") for i in range(2)]
        db = TestCullApplyFilterScope._categorised_db(
            tmp_path, [(p, "capped") for p in paths]
        )
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
            mock.patch(f"{_EXPORT_MODULE}._CULL_FILTER_MAX", 2),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"category": "capped"}, "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
            })
        assert resp.status_code == 200, resp.text
        assert sorted(resp.json()["would_copy"]) == sorted(paths)


class TestCullApplyTargetIsExactlyOne:
    """``paths`` and ``filters`` name the same set two ways; never both.

    Both-are-set used to resolve silently in ``paths``' favour --
    ``_selected_paths`` returns before ``filters`` is read -- so a stale path
    list alongside a whole-view filter set dropped the scope on an endpoint
    that moves and trashes files. The twin of ``TestBatchTargetIsExactlyOne``
    in tests/test_batch_photo_writes.py. ``exclude`` is no longer part of this
    pair: it narrows whichever target is sent (see
    ``TestCullApplyExcludeNarrowsEitherTarget``).
    """

    def test_both_targets_is_422(self, client, tmp_path):
        named = _make_file(tmp_path, "named.jpg")
        filtered = _make_file(tmp_path, "filtered.jpg")
        db = _db(tmp_path, [(named, 1), (filtered, 1)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [named], "filters": {"category": "aerial"},
                "exclude": [filtered],
                "action": "move_rejects", "target_dir": str(tmp_path / "k"),
                "dry_run": False,
            })
        assert resp.status_code == 422, resp.text
        assert os.path.isfile(named)
        assert os.path.isfile(filtered)

    def test_neither_target_is_still_400(self, client, tmp_path):
        """The pre-existing status for a request with no target at all."""
        db = _db(tmp_path, [])
        with mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)):
            resp = client.post("/api/cull/apply", json={"action": "copy_keeps"})
        assert resp.status_code == 400, resp.text


class TestCullApplyExcludeNarrowsEitherTarget:
    """``exclude`` narrows a named path list too, not only a filter set.

    ``_selected_paths`` returned ``body.paths`` before ``body.exclude`` was
    ever read, so a ``{paths, exclude}`` request moved or OS-trashed the very
    files the caller had listed as exceptions -- silently, on the project's
    most destructive endpoint, and the only thing bounding it was the client
    (cull-dialog.component.ts sends ``exclude`` only alongside ``filters``).
    The bound belongs server-side: "destructive endpoints are bounded
    server-side, not by the client."
    """

    def _rejected_pair(self, tmp_path):
        doomed = _make_file(tmp_path, "doomed.jpg")
        spared = _make_file(tmp_path, "spared.jpg")
        return doomed, spared, _db(tmp_path, [(doomed, 1), (spared, 1)])

    def test_an_excluded_path_is_not_moved(self, client, tmp_path):
        """The real, destructive run — not a dry run: the files must survive."""
        doomed, spared, db = self._rejected_pair(tmp_path)
        target = str(tmp_path / "out")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [doomed, spared], "exclude": [spared],
                "action": "move_rejects", "target_dir": target, "dry_run": False,
            })
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["moved"] == 1
        # The counts have to reflect the narrowing too, or the response says a
        # photo was considered when it never was.
        assert body["matched"] == 1
        assert body["excluded_by_state"] == 0
        assert os.path.isfile(spared), "the excluded file was moved anyway"
        assert not os.path.exists(doomed)
        assert os.path.isfile(os.path.join(target, "doomed.jpg"))
        assert not os.path.exists(os.path.join(target, "spared.jpg"))

    def test_an_excluded_path_is_not_previewed_either(self, client, tmp_path):
        """A preview that lists a spared file is a preview the user cannot trust."""
        doomed, spared, db = self._rejected_pair(tmp_path)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [doomed, spared], "exclude": [spared],
                "action": "move_rejects", "target_dir": str(tmp_path / "out"),
                "dry_run": True,
            })
        assert resp.status_code == 200, resp.text
        assert resp.json()["would_move"] == [doomed]

    def test_an_empty_exclude_is_a_no_op(self, client, tmp_path):
        """The client sends ``exclude: []`` freely; it must not narrow anything."""
        doomed, spared, db = self._rejected_pair(tmp_path)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [doomed, spared], "exclude": [],
                "action": "move_rejects", "target_dir": str(tmp_path / "out"),
                "dry_run": True,
            })
        assert resp.status_code == 200, resp.text
        assert sorted(resp.json()["would_move"]) == sorted([doomed, spared])

    def test_excluding_every_named_path_acts_on_nothing(self, client, tmp_path):
        """Still a target set, simply an empty one — not the no-target 400."""
        doomed, spared, db = self._rejected_pair(tmp_path)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [doomed, spared], "exclude": [doomed, spared],
                "action": "move_rejects", "target_dir": str(tmp_path / "out"),
                "dry_run": False,
            })
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["moved"] == 0
        assert body["matched"] == 0
        assert os.path.isfile(doomed) and os.path.isfile(spared)

    def _rejected_bracket(self, tmp_path):
        """Two rejected frames of one bracket group, both on disk."""
        a = _make_file(tmp_path, "frame_a.jpg")
        b = _make_file(tmp_path, "frame_b.jpg")
        db = _db(tmp_path, [
            (a, 1, {"sequence_kind": _BRACKET, "sequence_group_id": 7,
                    "is_sequence_lead": 1, "sequence_ev_offset": 0.0}),
            (b, 1, {"sequence_kind": _BRACKET, "sequence_group_id": 7,
                    "sequence_ev_offset": 2.0}),
        ])
        return a, b, db

    def test_an_excluded_frame_is_not_re_added_as_a_sequence_sibling(self, client, tmp_path):
        """``exclude`` narrowed the target set and the sibling pass then
        widened it straight back: ``_sequence_siblings`` re-derived every frame
        sharing ``(sequence_kind, sequence_group_id)`` with a matching frame and
        subtracted only ``matching``, so an excluded frame of the same bracket
        returned as a sibling, passed the reject-state check and was moved --
        while the response counted it as a sibling rather than as excluded.
        "Only ever narrows" has to hold through the sibling pass too."""
        a, b, db = self._rejected_bracket(tmp_path)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [a, b], "exclude": [b],
                "action": "move_rejects", "target_dir": str(tmp_path / "out"),
                "dry_run": True, "include_sequence_siblings": True,
            })
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["would_move"] == [a], "the excluded frame came back as a sibling"
        # An excluded frame is not a sibling for this request at all, so it is
        # counted nowhere rather than double-counted as excluded_by_state.
        assert body["sequence_siblings"] == 0
        assert body["excluded_by_state"] == 0

    def test_an_excluded_frame_is_not_a_sibling_on_the_filter_branch_either(self, client, tmp_path):
        """Same widening through the branch the client actually sends: the cull
        dialog pairs ``exclude`` with ``filters``, and the sibling checkbox is
        only reachable once the user turns off hide_brackets/hide_panoramas."""
        a, b, db = self._rejected_bracket(tmp_path)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "filters": {"hide_brackets": "0", "hide_panoramas": "0"},
                "exclude": [b],
                "action": "move_rejects", "target_dir": str(tmp_path / "out"),
                "dry_run": True, "include_sequence_siblings": True,
            })
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["would_move"] == [a], "the excluded frame came back as a sibling"
        assert body["sequence_siblings"] == 0


class TestCullApplySequences:
    def test_copy_keeps_bracket_siblings_reported_and_included_when_flag_on(self, client, tmp_path):
        """A5#1: a 5-frame bracket contributes ONE selected path (the gallery
        hides the rest by default), so 'Copy keeps to folder' used to copy one
        file and the sibling count went unreported. It must always be
        reported, and only pulled into the copy when the flag is set."""
        lead = _make_file(tmp_path, "lead.jpg")
        siblings = [_make_file(tmp_path, f"sib{i}.jpg") for i in range(4)]
        photos = [(lead, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                              "sequence_ev_offset": 0.0})]
        for i, sib in enumerate(siblings):
            photos.append((sib, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                                     "sequence_ev_offset": float(i + 1)}))
        db = _db(tmp_path, photos)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp_off = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "copy_keeps", "target_dir": str(tmp_path / "k"),
                "dry_run": True, "include_companions": False,
                "include_sequence_siblings": False,
            })
            resp_on = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "copy_keeps", "target_dir": str(tmp_path / "k"),
                "dry_run": True, "include_companions": False,
                "include_sequence_siblings": True,
            })
        body_off = resp_off.json()
        assert body_off["would_copy"] == [lead]
        assert body_off["sequence_siblings"] == 4  # reported even though flag is off

        body_on = resp_on.json()
        assert set(body_on["would_copy"]) == {lead, *siblings}
        assert len(body_on["would_copy"]) == 5
        assert body_on["sequence_siblings"] == 4

    def test_a_sibling_already_gone_is_not_counted_or_excluded(self, client, tmp_path):
        from db import file_state
        from db.file_state import FileState
        lead = _make_file(tmp_path, "lead.jpg")
        kept, gone = _make_file(tmp_path, "kept.jpg"), str(tmp_path / "gone.jpg")
        pano = {"sequence_kind": _PANORAMA, "sequence_group_id": 1}
        db = _db(tmp_path, [(lead, 1, {**pano, "is_sequence_lead": 1}),
                            (kept, 1, {**pano, "is_sequence_lead": 0}), (gone, 0, {**pano, "is_sequence_lead": 0})])
        with sqlite3.connect(db) as conn:
            file_state.record(conn, [(gone, FileState.TRASHED, None)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": mock.Mock()}),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "trash_rejects", "dry_run": True,
                "include_companions": False, "include_sequence_siblings": True,
            })
        body = resp.json()
        assert resp.status_code == 200, resp.text
        assert body["sequence_siblings"] == 1
        assert body["excluded_by_state"] == 0
        assert set(body["would_trash"]) == {lead, kept}

    def test_move_rejects_panorama_lead_reassigns_surviving_frame(self, client, tmp_path):
        """A5#2 + #3: move/trash never wrote to the DB, so a moved panorama
        lead kept satisfying HIDE_PANORAMAS_SQL (and kept serving its stored
        thumbnail) until a rescan pruned it -- at which point every surviving
        frame had is_sequence_lead = 0 and the whole set vanished. A surviving
        frame must be promoted instead, and the two un-moved siblings must be
        reported rather than silently orphaned."""
        lead = _make_file(tmp_path, "lead.jpg")
        f1 = _make_file(tmp_path, "f1.jpg")
        f2 = _make_file(tmp_path, "f2.jpg")
        db = _db(tmp_path, [
            (lead, 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (f1, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (f2, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        target = str(tmp_path / "out")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "move_rejects", "target_dir": target,
                "dry_run": False, "include_companions": False,
                "include_sequence_siblings": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["moved"] == 1
        assert body["sequence_siblings"] == 2  # f1, f2 reported, not silently orphaned
        leads = _lead_paths(db, _PANORAMA, 1)
        assert len(leads) == 1
        assert leads[0] in (f1, f2)  # exactly one surviving frame promoted

    def test_promoted_lead_is_the_middle_surviving_frame_not_the_first(self, client, tmp_path):
        """The detector marks the MIDDLE frame of a sweep as its representative
        (utils/panorama.py: "a sweep has no best frame, and the middle one is
        the likeliest to hold the subject"), so a replacement picked off the
        edge would represent the set in the gallery by its least
        representative tile. Ordered by capture time, the way the detector saw
        the segment -- promoting by path happened to pass a 3-frame fixture
        where the only survivor was also the middle one.
        """
        frames = []
        for i in range(5):
            f = _make_file(tmp_path, f"pan_{i}.jpg")
            frames.append(f)
        # Lead is the middle frame, as the detector would have left it.
        db = _db(tmp_path, [
            (f, 1 if i == 2 else 0,
             {"sequence_kind": _PANORAMA, "sequence_group_id": 1,
              "is_sequence_lead": 1 if i == 2 else 0,
              "date_taken": f"2026:03:01 12:00:0{i}"})
            for i, f in enumerate(frames)
        ])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [frames[2]], "action": "move_rejects",
                "target_dir": str(tmp_path / "out"), "dry_run": False,
                "include_companions": False, "include_sequence_siblings": False,
            })
        assert resp.status_code == 200
        # Survivors in capture order are 0,1,3,4 -- the middle of four is index 2,
        # i.e. frame 3. Frame 0 is what a first-survivor promotion would pick.
        assert _lead_paths(db, _PANORAMA, 1) == [frames[3]]

    def test_sequence_groups_scoped_by_kind_not_just_group_id(self, client, tmp_path):
        """A5 invariant: sequence_group_id is renumbered from 1 independently
        by the bracket and panorama passes, so two sets sharing group_id=1 but
        a different sequence_kind must never bleed into each other, either
        when collecting siblings or when re-picking a lead."""
        bracket_lead = _make_file(tmp_path, "bracket_lead.jpg")
        bracket_sib = _make_file(tmp_path, "bracket_sib.jpg")
        pano_lead = _make_file(tmp_path, "pano_lead.jpg")
        pano_f1 = _make_file(tmp_path, "pano_f1.jpg")
        db = _db(tmp_path, [
            (bracket_lead, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                                "sequence_ev_offset": 0.0}),
            (bracket_sib, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                               "sequence_ev_offset": 2.0}),
            (pano_lead, 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1,
                             "is_sequence_lead": 1}),
            (pano_f1, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1,
                           "is_sequence_lead": 0}),
        ])
        target = str(tmp_path / "out")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            copy_resp = client.post("/api/cull/apply", json={
                "paths": [bracket_lead], "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
                "include_companions": False, "include_sequence_siblings": True,
            })
            move_resp = client.post("/api/cull/apply", json={
                "paths": [pano_lead], "action": "move_rejects",
                "target_dir": target, "dry_run": False,
                "include_companions": False, "include_sequence_siblings": False,
            })
        copy_body = copy_resp.json()
        assert copy_body["sequence_siblings"] == 1
        assert set(copy_body["would_copy"]) == {bracket_lead, bracket_sib}  # never pano_*

        assert move_resp.json()["moved"] == 1
        assert _lead_paths(db, _PANORAMA, 1) == [pano_f1]  # only the pano group reassigned
        assert _lead_paths(db, _BRACKET, 1) == []  # the bracket group must stay untouched

    def test_include_sequence_siblings_never_moves_a_photo_the_user_kept(self, client, tmp_path):
        """Finding 1 (2026-08-17 review): the sibling query has no is_rejected
        predicate, so include_sequence_siblings widened move/trash to every
        frame in the group regardless of its OWN reject state -- rejecting one
        tile of a panorama destroyed the sibling the user explicitly kept,
        while the same response claimed it was excluded_by_state."""
        lead = _make_file(tmp_path, "lead.jpg")
        keeper = _make_file(tmp_path, "keeper.jpg")
        db = _db(tmp_path, [
            (lead, 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (keeper, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        target = str(tmp_path / "out")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "move_rejects", "target_dir": target,
                "dry_run": False, "include_companions": False,
                "include_sequence_siblings": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert os.path.isfile(keeper), "the kept sibling must still be on disk"
        assert body["moved"] == 1
        assert body["excluded_by_state"] == 1

    def test_include_sequence_siblings_never_trashes_a_photo_the_user_kept(self, client, tmp_path):
        """Finding 1, trash_rejects direction: identical want_rejected=True
        filtering as move_rejects, exercised through the OS-trash branch
        specifically since it duplicates the lead-reassignment/action-paths
        wiring rather than sharing it with move_rejects."""
        lead = _make_file(tmp_path, "lead.jpg")
        keeper = _make_file(tmp_path, "keeper.jpg")
        db = _db(tmp_path, [
            (lead, 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (keeper, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "trash_rejects",
                "dry_run": False, "include_companions": False,
                "include_sequence_siblings": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert fake_send2trash.call_args_list == [mock.call(lead)], "the kept sibling must never be trashed"
        assert body["trashed"] == 1
        assert body["excluded_by_state"] == 1

    def test_include_sequence_siblings_never_copies_a_rejected_sibling_as_a_keep(self, client, tmp_path):
        """Finding 1, copy_keeps direction: want_rejected is False there, so a
        sibling must be NOT rejected to be pulled in as a keep."""
        lead = _make_file(tmp_path, "lead.jpg")
        rejected_sib = _make_file(tmp_path, "rejected_sib.jpg")
        db = _db(tmp_path, [
            (lead, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (rejected_sib, 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "copy_keeps", "target_dir": str(tmp_path / "k"),
                "dry_run": True, "include_companions": False,
                "include_sequence_siblings": True,
            })
        body = resp.json()
        assert body["would_copy"] == [lead]
        assert rejected_sib not in body["would_copy"]

    def test_removing_whole_panorama_leaves_lead_flag_intact(self, client, tmp_path):
        """Finding 2 (2026-08-17 review): the is_sequence_lead=0 demotion ran
        unconditionally while the promotion was guarded by `if survivors:`.
        Trashing/moving every frame of a set together (recoverable via OS
        trash) used to leave it with NO lead at all -- permanently invisible
        under hide_panoramas until a rescan reruns --detect-sequences."""
        frames = [_make_file(tmp_path, f"f{i}.jpg") for i in range(3)]
        db = _db(tmp_path, [
            (frames[0], 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (frames[1], 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (frames[2], 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        target = str(tmp_path / "out")
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": frames, "action": "move_rejects", "target_dir": target,
                "dry_run": False, "include_companions": False,
            })
        assert resp.status_code == 200
        assert resp.json()["moved"] == 3
        assert _lead_paths(db, _PANORAMA, 1) == [frames[0]], (
            "removing the whole group together must leave the lead flag untouched, "
            "not demote it with nothing to promote"
        )

    def test_trash_rejects_panorama_lead_reassigns_surviving_frame(self, client, tmp_path):
        """Finding 8 (2026-08-17 review): the trash_rejects copy of the
        move_rejects lead-reassignment logic was never exercised by a test --
        only the 403/400 gates, both dry_run. Mirrors
        test_move_rejects_panorama_lead_reassigns_surviving_frame with
        action='trash_rejects', allow_trash=True, and send2trash.send2trash
        patched to a recording no-op."""
        lead = _make_file(tmp_path, "lead.jpg")
        f1 = _make_file(tmp_path, "f1.jpg")
        f2 = _make_file(tmp_path, "f2.jpg")
        db = _db(tmp_path, [
            (lead, 1, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (f1, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (f2, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "trash_rejects",
                "dry_run": False, "include_companions": False,
                "include_sequence_siblings": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["trashed"] == 1
        assert body["sequence_siblings"] == 2
        assert fake_send2trash.call_args_list == [mock.call(lead)]
        leads = _lead_paths(db, _PANORAMA, 1)
        assert len(leads) == 1
        assert leads[0] in (f1, f2)

    def test_all_paths_excluded_by_state_is_distinguishable(self, client, tmp_path):
        """A5#4: a response with copied/moved == 0 used to give no way to tell
        'nothing here qualified for this action' apart from 'it qualified but
        every file op failed'. `matched` makes that explicit."""
        rejected_a = _make_file(tmp_path, "a.jpg")
        rejected_b = _make_file(tmp_path, "b.jpg")
        db = _db(tmp_path, [(rejected_a, 1), (rejected_b, 1)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [rejected_a, rejected_b], "action": "copy_keeps",
                "target_dir": str(tmp_path / "k"), "dry_run": True,
                "include_companions": False,
            })
        body = resp.json()
        assert body["would_copy"] == []
        assert body["matched"] == 0
        assert body["excluded_by_state"] == 2


class TestCullAuth:
    def test_regular_user_forbidden(self, regular_client, tmp_path):
        resp = regular_client.post("/api/cull/apply", json={
            "paths": ["/a.jpg"], "action": "copy_keeps", "target_dir": "/x",
        })
        assert resp.status_code in (401, 403)


class TestCullCapabilities:
    """GET /api/config's `cull` key (api.models.discovery.CullCapabilities).

    It mirrors /api/cull/apply's own two-part refusal on `trash_rejects` --
    403 when `viewer.cull.allow_trash` is off, 400 when `send2trash` is
    missing -- as two separate booleans, so a client can tell "an operator
    disabled this" apart from "this environment is missing a package" without
    calling the destructive endpoint just to read its error.

    `gallery.py` reads the package's importability off the module-scope
    `HAS_SEND2TRASH` constant (set once, at import time, via a plain
    `try: import send2trash / except ImportError` -- the bare-import form
    of the once-at-import discipline `db.connection` uses for
    `HAS_SQLITE_VEC`, which needs a real load probe instead because
    importing `sqlite_vec` does not prove the interpreter's SQLite can
    load its extension), not a per-request probe. A
    process-wide `mock.patch.dict("sys.modules", {"send2trash": None})`
    would do nothing to it, since it is read once at import and never
    consulted again, so these tests patch `HAS_SEND2TRASH` itself instead --
    the only thing `_cull_capabilities` actually reads for the package half
    of the answer. `allow_trash` goes through the shared
    `api.config.cull_allow_trash` helper, which coerces with plain Python
    truthiness -- see `test_ambiguous_allow_trash_values_never_500_or_disagree`
    below for the values that made this matter (Fix 2).
    """

    def _cull_payload(self, client, allow_trash, package_present):
        # Merge onto the real VIEWER_CONFIG rather than replacing it outright:
        # /api/config also reads 'defaults', 'pagination', 'display', etc.,
        # and a bare {"cull": {...}} would 500 on a KeyError for those.
        config = {**gallery_module.VIEWER_CONFIG, "cull": {"allow_trash": allow_trash}}
        with (
            mock.patch(f"{_GALLERY_MODULE}.VIEWER_CONFIG", config),
            mock.patch(f"{_GALLERY_MODULE}.HAS_SEND2TRASH", package_present),
        ):
            resp = client.get("/api/config")
        assert resp.status_code == 200
        return resp.json()["cull"]

    def test_trash_off_package_present(self, client):
        assert self._cull_payload(client, allow_trash=False, package_present=True) == {
            "allow_trash": False, "trash_available": False,
        }

    def test_trash_on_package_absent(self, client):
        assert self._cull_payload(client, allow_trash=True, package_present=False) == {
            "allow_trash": True, "trash_available": False,
        }

    def test_trash_on_package_present(self, client):
        assert self._cull_payload(client, allow_trash=True, package_present=True) == {
            "allow_trash": True, "trash_available": True,
        }

    def test_trash_off_package_absent(self, client):
        assert self._cull_payload(client, allow_trash=False, package_present=False) == {
            "allow_trash": False, "trash_available": False,
        }

    def test_cull_null_in_config_is_treated_as_absent(self, client):
        """`"cull": null` is valid JSON an operator can write; `allow_trash`
        must fall back to False rather than raising on `None.get(...)`."""
        config = {**gallery_module.VIEWER_CONFIG, "cull": None}
        with (
            mock.patch(f"{_GALLERY_MODULE}.VIEWER_CONFIG", config),
            mock.patch(f"{_GALLERY_MODULE}.HAS_SEND2TRASH", True),
        ):
            resp = client.get("/api/config")
        assert resp.status_code == 200
        assert resp.json()["cull"] == {"allow_trash": False, "trash_available": False}

    def test_the_real_probe_finds_the_installed_package(self):
        """Every other test in this class patches `HAS_SEND2TRASH` directly,
        so none of them ever exercise the real `import send2trash` that sets
        it -- a misspelled module name (`send_2_trash`, `send2Trash`) or an
        inverted `try`/`except` would still pass all of them, and
        `/api/config` would report `trash_available: false` on a perfectly
        good install with nothing red.

        `HAS_SEND2TRASH` is set once, at import time, so there is no
        per-request probe left to re-run -- it replaced the old
        `_send2trash_available` memo (primed lazily via
        `importlib.util.find_spec`, benchmarked slower than a plain import
        with no memo at all) with a plain module-scope constant, the same
        once-at-import discipline `db.connection` uses for
        `HAS_SQLITE_VEC`. What this test can
        still do is assert the UNPATCHED value directly: a typo'd import
        name flips it to `False` immediately at import, with no mock
        involved. `send2trash` is a base dependency (`requirements.txt` and
        both lock files, and CI installs it in every job that collects this
        file), not an extra, so asserting it resolves `True` in this venv is
        not environment-fragile; it is exactly the packaging guarantee that
        keeps this assertion meaningful.
        """
        assert gallery_module.HAS_SEND2TRASH is True


class TestCullAllowTrashCoercion:
    """Fix 2: `cull_allow_trash` (api/config.py) coerces the raw config value
    with plain Python truthiness before either reader (export.py's guard,
    gallery.py's `/api/config` report) sees it, so an ambiguous stored value
    can no longer make `/api/config` 500 (Pydantic strict-bool validation on
    a non-bool) or report a self-contradictory pair (`trash_available: true`
    while `allow_trash: false`, the "false" string case: `"false" and True`
    is `True` in Python, but Pydantic's lax bool parsing coerced the OLD raw
    `allow_trash` field to `False`).

    Verifies the fix through a real `/api/config` request (not a unit test of
    the helper in isolation), because the defect was end-to-end: it lived in
    the response model's field type meeting an uncoerced value on the wire.
    """

    def _cull_payload(self, client, raw_allow_trash, package_present):
        config = {**gallery_module.VIEWER_CONFIG, "cull": {"allow_trash": raw_allow_trash}}
        with (
            mock.patch(f"{_GALLERY_MODULE}.VIEWER_CONFIG", config),
            mock.patch(f"{_GALLERY_MODULE}.HAS_SEND2TRASH", package_present),
        ):
            resp = client.get("/api/config")
        return resp

    @pytest.mark.parametrize("raw_allow_trash", [None, "enabled", "false"])
    def test_ambiguous_allow_trash_values_never_500_or_disagree(self, client, raw_allow_trash):
        """None (a config with `"cull": {"allow_trash": null}`), a non-boolean
        string ("enabled"), and the ambiguous quoted-boolean string ("false",
        which Python truthiness reads as ENABLED, matching export.py's own
        `and`-based check) must all still return 200 with a payload where
        `trash_available` is exactly `allow_trash and <package present>` --
        never a 500, and never a pair where `trash_available` is true while
        `allow_trash` is false or vice versa.
        """
        for package_present in (True, False):
            resp = self._cull_payload(client, raw_allow_trash, package_present)
            assert resp.status_code == 200
            cull = resp.json()["cull"]
            expected_allow_trash = bool(raw_allow_trash)
            assert cull["allow_trash"] == expected_allow_trash
            assert cull["trash_available"] == (expected_allow_trash and package_present)


def _file_states(db):
    """``{photo_path: state}`` of every photo recorded as gone."""
    conn = sqlite3.connect(db)
    try:
        return dict(conn.execute('SELECT photo_path, state FROM photo_file_state'))
    finally:
        conn.close()


def _remaining_paths(db):
    """Every path still present in ``photos`` -- used by the delete tests to
    assert a row is actually gone (or actually survived a partial failure)."""
    conn = sqlite3.connect(db)
    try:
        return {r[0] for r in conn.execute("SELECT path FROM photos").fetchall()}
    finally:
        conn.close()


class TestPhotoDelete:
    """POST /api/photo/delete (api/routers/export.py:api_photo_delete).

    Mirrors POST /api/cull/apply's trash_rejects action but removes the DB
    row immediately instead of waiting for --cleanup-missing-photos, so the
    ordering (trash -> panorama lead re-pick -> row delete -> commit, all in
    one transaction) and the bounding (DB-membership + visibility, checked
    BEFORE any path is resolved to disk) are the load-bearing behaviors here.
    """

    def test_delete_trashes_file_and_row_gone_immediately(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path], "dry_run": False})
            assert resp.status_code == 200
            body = resp.json()
            assert body["deleted"] == [path]
            assert body["trashed"] == 1
            assert fake_send2trash.call_args_list == [mock.call(path)]
            assert path not in _remaining_paths(db)

            # A second call for the same (now-gone) path must report it as
            # not_found (decision 6's per-path partial result), never a 404 --
            # the row is simply absent from `photos` at this point.
            resp2 = client.post("/api/photo/delete", json={"paths": [path], "dry_run": False})
        assert resp2.status_code == 200
        body2 = resp2.json()
        assert body2["not_found"] == [path]
        assert body2["deleted"] == []

    def test_dry_run_reports_would_trash_and_writes_nothing(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path]})  # dry_run defaults True
        assert resp.status_code == 200
        body = resp.json()
        assert body["dry_run"] is True
        assert body["would_trash"] == [path]
        assert os.path.isfile(path)
        assert path in _remaining_paths(db)

    def test_missing_file_is_skipped_and_row_kept_by_default(self, client, tmp_path):
        """The conservative default: a row whose file is already gone keeps its
        row and lands in `skipped` -- reconciling it is an explicit opt-in."""
        path = str(tmp_path / "gone.jpg")  # never created
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path], "dry_run": False})
        assert resp.status_code == 200
        body = resp.json()
        assert body["skipped"] == [path]
        assert body["removed_missing"] == []
        assert body["deleted"] == []
        assert path in _remaining_paths(db)

    def test_remove_missing_deletes_the_row_of_a_gone_file(self, client, tmp_path):
        path = str(tmp_path / "gone.jpg")  # never created
        live = _make_file(tmp_path, "live.jpg")
        db = _db(tmp_path, [(path, 0), (live, 0)])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [path, live], "remove_missing": True, "dry_run": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        # The missing row is reconciled, the live one trashed -- and the two
        # buckets never mix: nothing was trashed for the missing path.
        assert body["removed_missing"] == [path]
        assert body["skipped"] == []
        assert body["deleted"] == [live]
        assert body["trashed"] == 1
        assert fake_send2trash.call_args_list == [mock.call(live)]
        assert path not in _remaining_paths(db)
        assert live not in _remaining_paths(db)

    def test_remove_missing_keeps_a_row_the_allowlist_refused(self, client, tmp_path):
        """A file outside the scan directories is the same 404 as a gone one to
        the resolver, but it is still on disk: its row must stay ``skipped``."""
        outside = _make_file(tmp_path, "outside.jpg")
        allowed = tmp_path / "library"
        allowed.mkdir()
        db = _db(tmp_path, [(outside, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch("api.path_validation.get_all_scan_directories", return_value=[str(allowed)]),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [outside], "remove_missing": True, "dry_run": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["removed_missing"] == []
        assert body["skipped"] == [outside]
        assert outside in _remaining_paths(db)

    @pytest.mark.parametrize("make_mount", [False, True], ids=["folder-gone", "empty-mount-point"])
    def test_remove_missing_keeps_rows_of_an_offline_volume(self, client, tmp_path, make_mount):
        """An unmounted volume reads as every file missing; its folder is gone or
        its mount point is empty, so nothing is reconciled."""
        mount = tmp_path / "volume"
        if make_mount:
            mount.mkdir()
        path = str(mount / "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [path], "remove_missing": True, "dry_run": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["removed_missing"] == []
        assert body["skipped"] == [path]
        assert path in _remaining_paths(db)

    def test_remove_missing_dry_run_previews_the_rows_without_deleting(self, client, tmp_path):
        path = str(tmp_path / "gone.jpg")
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path], "remove_missing": True})
        assert resp.status_code == 200
        body = resp.json()
        assert body["dry_run"] is True
        assert body["removed_missing"] == [path]
        assert body["skipped"] == []
        assert path in _remaining_paths(db)

    def test_not_found_path_never_reaches_disk_resolution(self, client, tmp_path):
        """B3: a path that exists on disk but was never scanned into the DB
        must come back as not_found and never be resolved/trashed."""
        on_disk_not_scanned = _make_file(tmp_path, "ghost.jpg")
        db = _db(tmp_path, [])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [on_disk_not_scanned], "dry_run": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["not_found"] == [on_disk_not_scanned]
        assert body["deleted"] == []
        assert os.path.isfile(on_disk_not_scanned)

    def test_not_visible_path_reported_and_untouched(self, client, tmp_path):
        """A path in the DB but scoped to another user under multi-user mode
        must come back as not_visible, never not_found and never resolved."""
        path = _make_file(tmp_path, "hidden.jpg")
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch("api.db_helpers.is_multi_user_enabled", return_value=True),
            mock.patch("api.db_helpers.get_user_directories",
                       return_value=[str(tmp_path / "someone_elses_dir")]),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path], "dry_run": False})
        assert resp.status_code == 200
        body = resp.json()
        assert body["not_visible"] == [path]
        assert body["deleted"] == []
        assert os.path.isfile(path)
        assert path in _remaining_paths(db)

    def test_paths_over_max_length_422(self, client, tmp_path):
        db = _db(tmp_path, [])
        with mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)):
            resp = client.post("/api/photo/delete", json={"paths": ["x"] * 10001})
        assert resp.status_code == 422

    def test_panorama_lead_delete_repicks_surviving_lead_before_row_delete(self, client, tmp_path):
        """B1: `_reassign_dead_leads` matches `is_sequence_lead = 1` against
        the LIVE `photos` table -- if the row delete ran first, this would
        match nothing. Asserted via a direct DB read inside THIS SAME test,
        not a second request, to prove ordering rather than eventual
        consistency."""
        lead = _make_file(tmp_path, "lead.jpg")
        f1 = _make_file(tmp_path, "f1.jpg")
        f2 = _make_file(tmp_path, "f2.jpg")
        db = _db(tmp_path, [
            (lead, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (f1, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (f2, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [lead], "dry_run": False})
        assert resp.status_code == 200
        body = resp.json()
        assert body["deleted"] == [lead]
        leads = _lead_paths(db, _PANORAMA, 1)
        assert len(leads) == 1
        assert leads[0] in (f1, f2)  # exactly one surviving frame promoted

    @staticmethod
    def _burst(db, rows):
        """rows: (path, aggregate, is_burst_lead) of one burst, group id 7."""
        conn = sqlite3.connect(db)
        conn.executemany("UPDATE photos SET burst_group_id = 7, phash = 'ab', aggregate = ?, is_burst_lead = ? "
                         "WHERE path = ?", [(agg, lead, path) for path, agg, lead in rows])
        conn.commit()
        conn.close()

    @staticmethod
    def _burst_leads(db):
        conn = sqlite3.connect(db)
        try:
            return sorted(r[0] for r in conn.execute(
                "SELECT path FROM photos WHERE burst_group_id = 7 AND is_burst_lead = 1"))
        finally:
            conn.close()

    def _delete(self, client, db, paths):
        fake_module = mock.Mock(send2trash=mock.MagicMock())
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": paths, "dry_run": False})
        assert resp.status_code == 200, resp.text
        return resp.json()

    def test_deleting_a_bursts_only_lead_hands_the_lead_to_the_best_remaining_frame(self, client, tmp_path):
        """Deleting the lead (e.g. an AI edit that outscored its original) must not leave
        the burst without one: Hide bursts would then hide every frame."""
        edit, best, worst = (_make_file(tmp_path, n) for n in ("IMG_1_agy_1.jpg", "IMG_1.jpg", "IMG_2.jpg"))
        db = _db(tmp_path, [(edit, 0), (best, 0), (worst, 0)])
        self._burst(db, [(edit, 7.0, 1), (best, 6.0, 0), (worst, 2.0, 0)])
        assert self._delete(client, db, [edit])["deleted"] == [edit]
        assert self._burst_leads(db) == [best]

    def test_a_burst_that_keeps_a_lead_is_left_alone(self, client, tmp_path):
        """Burst culling can keep several leads; removing one leaves the other in charge."""
        a, b, c = (_make_file(tmp_path, n) for n in ("a.jpg", "b.jpg", "c.jpg"))
        db = _db(tmp_path, [(a, 0), (b, 0), (c, 0)])
        self._burst(db, [(a, 5.0, 1), (b, 3.0, 1), (c, 9.0, 0)])
        self._delete(client, db, [a])
        assert self._burst_leads(db) == [b]

    def test_deleting_a_whole_burst_promotes_nothing(self, client, tmp_path):
        a, b = (_make_file(tmp_path, n) for n in ("a.jpg", "b.jpg"))
        db = _db(tmp_path, [(a, 0), (b, 0)])
        self._burst(db, [(a, 5.0, 1), (b, 3.0, 0)])
        assert sorted(self._delete(client, db, [a, b])["deleted"]) == sorted([a, b])
        assert self._burst_leads(db) == []

    def test_moving_a_bursts_only_lead_leaves_exactly_one_lead(self, client, tmp_path):
        """Cull to folder keeps the moved row until a rescan prunes it, so the moved lead
        must give up its flag as the best remaining frame takes it: two leads would show
        one burst as two tiles under Hide bursts."""
        lead, best, worst = (_make_file(tmp_path, n) for n in ("IMG_1_agy_1.jpg", "IMG_1.jpg", "IMG_2.jpg"))
        db = _db(tmp_path, [(lead, 1), (best, 0), (worst, 0)])
        self._burst(db, [(lead, 7.0, 1), (best, 6.0, 0), (worst, 2.0, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}._allowed_export_roots", return_value=[str(tmp_path)]),
        ):
            resp = client.post("/api/cull/apply", json={
                "paths": [lead], "action": "move_rejects", "target_dir": str(tmp_path / "out"),
                "dry_run": False, "include_companions": False, "include_sequence_siblings": False,
            })
        assert resp.status_code == 200, resp.text
        assert resp.json()["moved"] == 1
        assert self._burst_leads(db) == [best]

    def test_reconciling_a_missing_panorama_lead_repicks_a_surviving_lead(self, client, tmp_path):
        """A lead whose file is already gone, removed via remove_missing with no
        trash call at all, must still hand the lead to a surviving frame."""
        lead = str(tmp_path / "lead.jpg")  # never created
        f1 = _make_file(tmp_path, "f1.jpg")
        f2 = _make_file(tmp_path, "f2.jpg")
        db = _db(tmp_path, [
            (lead, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (f1, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (f2, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        fake_send2trash = mock.MagicMock()
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": mock.Mock(send2trash=fake_send2trash)}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [lead], "remove_missing": True, "dry_run": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["removed_missing"] == [lead]
        assert body["deleted"] == []
        assert fake_send2trash.call_count == 0
        assert lead not in _remaining_paths(db)
        leads = _lead_paths(db, _PANORAMA, 1)
        assert len(leads) == 1 and leads[0] in (f1, f2)

    def test_partial_trash_failure_restricts_row_delete_to_succeeded(self, client, tmp_path):
        """G14: the row delete must be restricted to paths whose trash
        actually succeeded -- a path whose OS trash call fails keeps its row,
        with the OS error text surfaced per-path in `errors`."""
        ok = _make_file(tmp_path, "ok.jpg")
        bad = _make_file(tmp_path, "bad.jpg")
        db = _db(tmp_path, [(ok, 0), (bad, 0)])

        def fake_trash(path):
            if path == bad:
                raise OSError("disk full")

        fake_module = mock.Mock(send2trash=mock.Mock(side_effect=fake_trash))
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [ok, bad], "dry_run": False})
        assert resp.status_code == 200
        body = resp.json()
        assert body["deleted"] == [ok]
        assert "disk full" in body["errors"].get(bad, "")
        remaining = _remaining_paths(db)
        assert bad in remaining  # failed trash -> row survives
        assert ok not in remaining  # succeeded trash -> row gone

    def test_include_companions_deletes_companion_row_too(self, client, tmp_path):
        """Finding 1/6 (2026-09-22 review): `include_companions` trashes a
        companion RAW's file -- if that RAW is ALSO a separately-scanned
        `photos` row (a.jpg + a.cr2 both scanned independently), its row
        must be deleted too, not left behind orphaned and pointing at a
        now-gone file. Covers the endpoint's previously-untested
        `include_companions` path (all prior hits were on /api/cull/apply)."""
        jpg = _make_file(tmp_path, "a.jpg")
        raw = _make_file(tmp_path, "a.cr2")
        db = _db(tmp_path, [(jpg, 0), (raw, 0)])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [jpg], "dry_run": False, "include_companions": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        trashed_paths = sorted(c.args[0] for c in fake_send2trash.call_args_list)
        assert trashed_paths == sorted([jpg, raw])
        assert set(body["deleted"]) == {jpg, raw}
        assert body["trashed"] == 2
        assert _remaining_paths(db) == set()  # neither row orphaned

    def test_missing_on_disk_file_reported_as_skipped(self, client, tmp_path):
        """Finding 2 (2026-09-22 review): a path visible AND in `photos` but
        whose file is missing on disk must land in `skipped` -- it is never
        trashed and its row is never deleted, but it must not be silently
        absent from every bucket (not_found/not_visible/refused_bracket_lead
        cannot catch it either)."""
        gone = str(tmp_path / "gone.jpg")  # never created on disk
        ok = _make_file(tmp_path, "ok.jpg")
        db = _db(tmp_path, [(ok, 0), (gone, 0)])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [ok, gone], "dry_run": False})
        assert resp.status_code == 200
        body = resp.json()
        assert body["skipped"] == [gone]
        assert body["deleted"] == [ok]
        assert body["not_found"] == []
        assert body["not_visible"] == []
        remaining = _remaining_paths(db)
        assert gone in remaining  # never trashed -> row survives
        assert ok not in remaining

    def test_delete_preserves_auto_retrain_counter_but_clears_other_cache(self, client, tmp_path):
        """Finding 3/4 (2026-09-22 review): a single-photo delete must not
        reset optimization.auto_retrain's per-scope "comparisons since last
        train" counter (stats_cache key `auto_retrain_pending:<scope>`),
        even though it still invalidates ordinary aggregates in the same
        table (photo counts, similarity_groups, etc.)."""
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        conn = sqlite3.connect(db)
        conn.execute(
            "INSERT INTO stats_cache (key, value, updated_at) VALUES (?, ?, ?)",
            ("auto_retrain_pending:global", "47", 0),
        )
        conn.execute(
            "INSERT INTO stats_cache (key, value, updated_at) VALUES (?, ?, ?)",
            ("similarity_groups_x", "[]", 0),
        )
        conn.commit()
        conn.close()

        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path], "dry_run": False})
        assert resp.status_code == 200

        conn = sqlite3.connect(db)
        try:
            rows = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM stats_cache").fetchall()}
        finally:
            conn.close()
        assert rows.get("auto_retrain_pending:global") == "47"  # survives
        assert "similarity_groups_x" not in rows  # ordinary aggregate still wiped


class TestPhotoDeleteResponseContract:
    def test_removed_missing_is_required_so_no_producer_can_omit_it(self):
        """The route serialises with ``response_model_exclude_unset``: a default
        would let a producer drop the field and the client (which indexes it
        unguarded) would crash on the response."""
        from pydantic import ValidationError
        from api.models.scan import PhotoDeleteResponse
        fields = dict(
            dry_run=True, deleted=[], not_found=[], not_visible=[], refused_bracket_lead=[],
            sequence_siblings=[], skipped=[], trashed=0, errors={},
        )
        with pytest.raises(ValidationError):
            PhotoDeleteResponse(**fields)
        assert PhotoDeleteResponse(removed_missing=[], **fields).removed_missing == []


class TestPhotoDeleteBracketLead:
    """Decision 7 / B2: a bracket's representative is its
    `sequence_ev_offset = 0` frame, a physical fact of the exposures with no
    re-pick to fall back on -- so deleting its lead without
    `include_sequence_siblings` must be refused per-path, and with the flag
    on must take the whole group together, with no lead promotion attempted.
    """

    def test_bracket_lead_refused_without_flag(self, client, tmp_path):
        lead = _make_file(tmp_path, "lead.jpg")
        sib = _make_file(tmp_path, "sib.jpg")
        db = _db(tmp_path, [
            (lead, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                       "sequence_ev_offset": 0.0}),
            (sib, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                      "sequence_ev_offset": 2.0}),
        ])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [lead], "dry_run": False, "include_sequence_siblings": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["refused_bracket_lead"] == [lead]
        assert body["deleted"] == []
        assert os.path.isfile(lead)
        assert os.path.isfile(sib)
        remaining = _remaining_paths(db)
        assert {lead, sib} <= remaining  # the whole set untouched, not just the lead

    def test_bracket_lead_with_flag_deletes_whole_group(self, client, tmp_path):
        lead = _make_file(tmp_path, "lead.jpg")
        sib = _make_file(tmp_path, "sib.jpg")
        db = _db(tmp_path, [
            (lead, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                       "sequence_ev_offset": 0.0}),
            (sib, 0, {"sequence_kind": _BRACKET, "sequence_group_id": 1,
                      "sequence_ev_offset": 2.0}),
        ])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [lead], "dry_run": False, "include_sequence_siblings": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert set(body["deleted"]) == {lead, sib}
        assert body["refused_bracket_lead"] == []
        assert _remaining_paths(db) == set()

    def test_bracket_lead_written_by_the_real_pass_is_still_refused(self, client, tmp_path):
        """The bracket pass (``utils.sequence.detect_sequences``) never sets
        ``is_sequence_lead`` on a bracket row -- it writes ``is_burst_lead``
        instead (see ``test_sequence_detection.py``). This test seeds a
        bracket the way a real scan would and runs the real pass, rather than
        hand-setting ``is_sequence_lead`` in the fixture the way the two tests
        above used to. If the refusal keys off ``is_sequence_lead = 1`` it
        never fires on a real DB and the base exposure deletes alone."""
        from utils.sequence import detect_sequences

        base = _make_file(tmp_path, "base.jpg")
        dark = _make_file(tmp_path, "dark.jpg")
        bright = _make_file(tmp_path, "bright.jpg")
        db = str(tmp_path / "real.db")
        init_database(db)
        columns = ("path", "filename", "date_taken", "camera_model", "f_stop",
                   "shutter_speed", "iso", "phash", "aggregate", "burst_group_id",
                   "is_burst_lead")
        rows = [
            (dark, "dark.jpg", "2025:04:15 19:59:05", "Canon EOS R6", 4.0, "0.005",
             100, "ff00ff00ff00ff00", 5.0, 1, 0),
            (base, "base.jpg", "2025:04:15 19:59:06", "Canon EOS R6", 4.0, "0.01",
             100, "ff00ff00ff00ff00", 6.0, 1, 0),
            (bright, "bright.jpg", "2025:04:15 19:59:07", "Canon EOS R6", 4.0, "0.02",
             100, "ff00ff00ff00ff00", 9.0, 1, 1),
        ]
        conn = sqlite3.connect(db)
        conn.executemany(
            f"INSERT INTO photos ({', '.join(columns)}) "
            f"VALUES ({', '.join('?' * len(columns))})", rows)
        conn.commit()
        conn.close()

        result = detect_sequences(db)
        assert result == {"sets": 1, "frames": 3, "promoted": 1, "demoted": 0}

        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT sequence_kind, sequence_ev_offset, is_sequence_lead "
            "FROM photos WHERE path = ?", (base,)).fetchone()
        conn.close()
        assert row["sequence_kind"] == _BRACKET
        assert row["sequence_ev_offset"] == pytest.approx(0.0)
        # The bracket pass never sets this flag on a bracket row.
        assert row["is_sequence_lead"] == 0

        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [base], "dry_run": False, "include_sequence_siblings": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["refused_bracket_lead"] == [base]
        assert body["deleted"] == []
        assert os.path.isfile(base)
        assert os.path.isfile(dark)
        assert os.path.isfile(bright)


class TestPhotoDeleteSequenceSiblings:
    """Adjudicated 2026-09-22: `include_sequence_siblings` means the SAME
    thing here as on `/api/cull/apply` -- every visible requested path widens
    to every frame sharing its `(sequence_kind, sequence_group_id)`, not just
    a refused bracket lead. The bracket-lead refusal (TestPhotoDeleteBracketLead)
    now falls out of this general widening rather than being a special case."""

    def test_panorama_lead_with_flag_deletes_whole_group_no_repick(self, client, tmp_path):
        """With the flag, a panorama lead's whole group goes together --
        nothing survives to promote, so no re-pick is attempted."""
        lead = _make_file(tmp_path, "lead.jpg")
        f1 = _make_file(tmp_path, "f1.jpg")
        f2 = _make_file(tmp_path, "f2.jpg")
        db = _db(tmp_path, [
            (lead, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (f1, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (f2, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [lead], "dry_run": False, "include_sequence_siblings": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert set(body["deleted"]) == {lead, f1, f2}
        assert set(body["sequence_siblings"]) == {f1, f2}
        assert _remaining_paths(db) == set()  # whole group gone, nothing left to promote

    def test_ordinary_member_with_flag_pulls_in_siblings(self, client, tmp_path):
        """The REQUESTED path need not be a lead -- widening applies to any
        visible member of a sequence group."""
        member = _make_file(tmp_path, "member.jpg")
        sib = _make_file(tmp_path, "sib.jpg")
        db = _db(tmp_path, [
            (member, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (sib, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
        ])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [member], "dry_run": False, "include_sequence_siblings": True,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert set(body["deleted"]) == {member, sib}
        assert body["sequence_siblings"] == [sib]
        assert _remaining_paths(db) == set()

    def test_ordinary_member_without_flag_deletes_only_itself(self, client, tmp_path):
        member = _make_file(tmp_path, "member.jpg")
        sib = _make_file(tmp_path, "sib.jpg")
        db = _db(tmp_path, [
            (member, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
            (sib, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
        ])
        fake_send2trash = mock.MagicMock()
        fake_module = mock.Mock(send2trash=fake_send2trash)
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": fake_module}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [member], "dry_run": False, "include_sequence_siblings": False,
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["deleted"] == [member]
        assert body["sequence_siblings"] == []
        assert os.path.isfile(sib)
        remaining = _remaining_paths(db)
        assert sib in remaining
        assert member not in remaining

    def test_dry_run_reports_sequence_siblings(self, client, tmp_path):
        lead = _make_file(tmp_path, "lead.jpg")
        f1 = _make_file(tmp_path, "f1.jpg")
        db = _db(tmp_path, [
            (lead, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 1}),
            (f1, 0, {"sequence_kind": _PANORAMA, "sequence_group_id": 1, "is_sequence_lead": 0}),
        ])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
        ):
            resp = client.post("/api/photo/delete", json={
                "paths": [lead], "include_sequence_siblings": True,  # dry_run defaults True
            })
        assert resp.status_code == 200
        body = resp.json()
        assert body["dry_run"] is True
        assert body["sequence_siblings"] == [f1]
        assert set(body["would_trash"]) == {lead, f1}
        assert os.path.isfile(lead)
        assert os.path.isfile(f1)


class TestPhotoDeleteGate:
    """Same two-part refusal as /api/cull/apply's trash_rejects branch,
    re-derived here rather than trusted from the client, and the same
    edition-only role."""

    def test_trash_disabled_403(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": False}}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path], "dry_run": False})
        assert resp.status_code == 403
        assert os.path.isfile(path)

    def test_missing_send2trash_400(self, client, tmp_path):
        path = _make_file(tmp_path, "a.jpg")
        db = _db(tmp_path, [(path, 0)])
        with (
            mock.patch(f"{_EXPORT_MODULE}.get_db", _db_cm(db)),
            mock.patch(f"{_EXPORT_MODULE}.VIEWER_CONFIG", {"cull": {"allow_trash": True}}),
            mock.patch.dict("sys.modules", {"send2trash": None}),
        ):
            resp = client.post("/api/photo/delete", json={"paths": [path], "dry_run": False})
        assert resp.status_code == 400
        assert os.path.isfile(path)

    def test_regular_user_forbidden(self, regular_client, tmp_path):
        resp = regular_client.post("/api/photo/delete", json={
            "paths": ["/a.jpg"], "dry_run": True,
        })
        assert resp.status_code in (401, 403)


class TestCullPreviewPrecondition:
    @pytest.mark.parametrize('change', [
        'new_reject', 'kept_again', 'missing_original', 'new_companion', 'missing_companion',
    ])
    def test_scope_or_files_changed_refuses_before_any_trash(self, client, tmp_path, change):
        rejected = _make_file(tmp_path, 'rejected.jpg')
        other = _make_file(tmp_path, 'other.jpg')
        companion = str(tmp_path / 'rejected.xmp')
        if change == 'missing_companion':
            with open(companion, 'wb') as handle:
                handle.write(b'original sidecar')
        db = _db(tmp_path, [(rejected, 1), (other, 0)])
        send = mock.Mock(side_effect=os.unlink)
        request = {
            'filters': {'show_rejected': '1', 'hide_blinks': 'false',
                        'hide_bursts': 'false', 'hide_duplicates': 'false',
                        'hide_brackets': 'false', 'hide_panoramas': 'false'},
            'action': 'trash_rejects', 'include_companions': 'companion' in change,
        }
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
            mock.patch.dict('sys.modules', {'send2trash': mock.Mock(send2trash=send)}),
        ):
            preview = client.post('/api/cull/apply', json=request)
            assert preview.status_code == 200
            digest = preview.json()['preview_digest']
            assert len(digest) == 64
            if change in ('new_reject', 'kept_again'):
                with sqlite3.connect(db) as conn:
                    conn.execute('UPDATE photos SET is_rejected=? WHERE path=?',
                                 (1 if change == 'new_reject' else 0,
                                  other if change == 'new_reject' else rejected))
            elif change == 'missing_original':
                os.unlink(rejected)
            elif change == 'new_companion':
                with open(companion, 'wb') as handle:
                    handle.write(b'new sidecar')
            else:
                os.unlink(companion)
            remaining = {path: Path(path).read_bytes()
                         for path in (rejected, other, companion) if os.path.exists(path)}
            response = client.post('/api/cull/apply', json={
                **request, 'dry_run': False, 'preview_digest': digest,
            })
        assert response.status_code == 409
        assert response.json()['detail'] == 'Culling preview changed. Preview again before applying.'
        send.assert_not_called()
        assert all(os.path.exists(path) and Path(path).read_bytes() == content
                   for path, content in remaining.items())
        assert _remaining_paths(db) == {rejected, other}

    def test_fresh_preview_after_conflict_allows_reviewed_files_and_retains_rows(self, client, tmp_path):
        rejected = _make_file(tmp_path, 'rejected.jpg')
        other = _make_file(tmp_path, 'other.jpg')
        db = _db(tmp_path, [(rejected, 1), (other, 0)])
        send = mock.Mock(side_effect=os.unlink)
        request = {'paths': [rejected, other], 'action': 'trash_rejects'}
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
            mock.patch.dict('sys.modules', {'send2trash': mock.Mock(send2trash=send)}),
        ):
            first = client.post('/api/cull/apply', json=request).json()['preview_digest']
            with sqlite3.connect(db) as conn:
                conn.execute('UPDATE photos SET is_rejected=1 WHERE path=?', (other,))
            refusal = client.post('/api/cull/apply', json={**request, 'dry_run': False, 'preview_digest': first})
            assert refusal.status_code == 409
            send.assert_not_called()
            fresh = client.post('/api/cull/apply', json=request)
            assert fresh.status_code == 200
            assert fresh.json()['preview_digest'] != first
            result = client.post('/api/cull/apply', json={
                **request, 'dry_run': False, 'preview_digest': fresh.json()['preview_digest'],
            })
        assert result.status_code == 200
        assert result.json()['trashed'] == 2
        assert set(call.args[0] for call in send.call_args_list) == {rejected, other}
        assert not os.path.exists(rejected) and not os.path.exists(other)
        assert _remaining_paths(db) == {rejected, other}

    def test_partial_trash_failure_requires_fresh_preview_before_retry(self, client, tmp_path):
        first = _make_file(tmp_path, 'first.jpg', b'first')
        failed = _make_file(tmp_path, 'failed.jpg', b'retry me')
        last = _make_file(tmp_path, 'last.jpg', b'last')
        paths = [first, failed, last]
        db = _db(tmp_path, [(path, 1) for path in paths])
        trash_dir = tmp_path / 'fake-os-trash'
        trash_dir.mkdir()
        fail_once = True

        def trash_file(path):
            nonlocal fail_once
            if path == failed and fail_once:
                fail_once = False
                raise OSError('temporary trash failure')
            Path(path).replace(trash_dir / Path(path).name)

        send = mock.Mock(side_effect=trash_file)
        request = {'paths': paths, 'action': 'trash_rejects', 'include_companions': False}
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}.VIEWER_CONFIG', {'cull': {'allow_trash': True}}),
            mock.patch.dict('sys.modules', {'send2trash': mock.Mock(send2trash=send)}),
        ):
            preview = client.post('/api/cull/apply', json=request)
            assert preview.status_code == 200, preview.text
            digest = preview.json()['preview_digest']
            assert preview.json()['would_trash'] == paths
            send.assert_not_called()
            partial = client.post('/api/cull/apply', json={
                **request, 'dry_run': False, 'preview_digest': digest,
            })
            assert partial.status_code == 200, partial.text
            assert partial.json()['trashed'] == 2
            assert partial.json()['errors'] == 1
            assert send.call_args_list == [mock.call(path) for path in paths]
            assert Path(failed).read_bytes() == b'retry me'
            assert not Path(first).exists() and not Path(last).exists()
            assert (trash_dir / 'first.jpg').read_bytes() == b'first'
            assert (trash_dir / 'last.jpg').read_bytes() == b'last'
            assert _remaining_paths(db) == set(paths)
            assert _file_states(db) == {first: 'trashed', last: 'trashed'}

            stale_retry = client.post('/api/cull/apply', json={
                **request, 'dry_run': False, 'preview_digest': digest,
            })
            assert stale_retry.status_code == 409, stale_retry.text
            assert send.call_count == 3
            assert Path(failed).read_bytes() == b'retry me'
            fresh = client.post('/api/cull/apply', json=request)
            assert fresh.status_code == 200, fresh.text
            assert fresh.json()['would_trash'] == [failed]
            # The two already in the trash are recorded as gone, not listed as skipped.
            assert fresh.json()['skipped'] == []
            assert fresh.json()['preview_digest'] != digest
            assert send.call_count == 3
            retry = client.post('/api/cull/apply', json={
                **request, 'dry_run': False, 'preview_digest': fresh.json()['preview_digest'],
            })
        assert retry.status_code == 200, retry.text
        assert retry.json()['trashed'] == 1
        assert retry.json()['errors'] == 0
        assert send.call_args_list == [mock.call(path) for path in paths] + [mock.call(failed)]
        assert not any(Path(path).exists() for path in paths)
        assert (trash_dir / 'failed.jpg').read_bytes() == b'retry me'
        assert _remaining_paths(db) == set(paths)

    def test_changed_move_destination_does_not_write_either_folder(self, client, tmp_path):
        source = _make_file(tmp_path, 'rejected.jpg')
        db = _db(tmp_path, [(source, 1)])
        first = str(tmp_path / 'first')
        second = str(tmp_path / 'second')
        request = {'paths': [source], 'action': 'move_rejects', 'target_dir': first}
        with (
            mock.patch(f'{_EXPORT_MODULE}.get_db', _db_cm(db)),
            mock.patch(f'{_EXPORT_MODULE}._allowed_export_roots', return_value=[str(tmp_path)]),
        ):
            digest = client.post('/api/cull/apply', json=request).json()['preview_digest']
            result = client.post('/api/cull/apply', json={
                **request, 'target_dir': second, 'dry_run': False, 'preview_digest': digest,
            })
        assert result.status_code == 409
        assert os.path.isfile(source)
        assert not os.path.exists(first) and not os.path.exists(second)

    @pytest.mark.parametrize('digest', ['x' * 64, '../unsafe', 'a' * 65])
    def test_invalid_digest_is_rejected(self, client, tmp_path, digest):
        source = _make_file(tmp_path, 'rejected.jpg')
        response = client.post('/api/cull/apply', json={
            'paths': [source], 'action': 'trash_rejects', 'dry_run': False, 'preview_digest': digest,
        })
        assert response.status_code == 422
        assert os.path.isfile(source)
