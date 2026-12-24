"""Smoke + behaviour tests for the CLI entry points.

Three CLIs ship with Facet:

* ``facet.py`` — main scoring + maintenance commands
* ``database.py`` — schema, stats cache, FTS5, user management
* ``validate_db.py`` — consistency checks

Each documented flag has at least a help-text and a side-effect test
here. Heavy operations that require ML models or large datasets
(``--recompute-iqa``, ``--extract-faces-*``, ``--cluster-faces-*``,
``--generate-captions``, ``--score-topiq``) are smoke-tested via
``--help`` only — running them in a unit test would either need 14 GB
of VRAM or take several minutes.

Tests shell out via subprocess so the exit code and stdout/stderr are
inspected the same way an operator would see them.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import facet

REPO_ROOT = Path(__file__).resolve().parents[1]
VENV_PY = REPO_ROOT / 'venv' / 'bin' / 'python'
PY = str(VENV_PY) if VENV_PY.exists() else sys.executable
FACET = str(REPO_ROOT / 'facet.py')
DATABASE = str(REPO_ROOT / 'database.py')
VALIDATE = str(REPO_ROOT / 'validate_db.py')


# Strip these from the subprocess environment so secrets / per-developer
# configuration in the parent shell don't leak into a CLI smoke run.
_SENSITIVE_ENV_PREFIXES = (
    'SLACK_', 'GITHUB_', 'GH_', 'AWS_', 'OPENAI_', 'ANTHROPIC_',
    'GOOGLE_', 'AZURE_', 'HF_', 'HUGGINGFACE_', 'SENTRY_',
    'API_KEY', 'TOKEN', 'PASSWORD', 'SECRET', 'CREDENTIAL',
    'FACET_SCORE_LOG', 'FACET_BEST_OF_DIR',
)


def _sanitized_env(extra=None, drop_prefixes=()):
    env = {
        k: v for k, v in os.environ.items()
        if not any(k.startswith(p) or p in k for p in _SENSITIVE_ENV_PREFIXES)
        and not k.startswith(tuple(drop_prefixes))
    }
    # Force the DB path to whatever the test passes via --db.
    env.pop('DB_PATH', None)
    if extra:
        env.update(extra)
    return env


def _run(*args, timeout=60, env_extra=None, cwd=None, drop_env_prefixes=()):
    return subprocess.run(
        [PY, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=_sanitized_env(env_extra, drop_env_prefixes),
        cwd=cwd or str(REPO_ROOT),
    )


@pytest.fixture()
def seeded_db(tmp_path):
    """Build a tiny schema-complete DB with a couple of dummy photos."""
    db_path = tmp_path / 'cli_test.db'
    # Use the project's init_database so the schema matches whatever the CLI
    # expects (FTS5 covering schema, indexes, all tables).
    result = _run(DATABASE, '--db', str(db_path))
    assert result.returncode == 0, result.stderr
    # Seed two photos so commands like --comparison-stats / --validate-categories
    # have something to summarise.
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO photos(path, filename, aggregate, category) VALUES ('/a.jpg', 'a.jpg', 7.0, 'default')")
    conn.execute("INSERT INTO photos(path, filename, aggregate, category) VALUES ('/b.jpg', 'b.jpg', 6.5, 'portrait')")
    conn.commit()
    conn.close()
    return str(db_path)


# ---------------------------------------------------------------------------
# Watch mode flag forwarding + spawned-viewer environment (B149/B150)
# ---------------------------------------------------------------------------

def test_watch_scan_args_forwards_the_modifier_flags_the_user_started_watch_with():
    # --force is not forwarded to every scan: it rides the initial scan only.
    args = SimpleNamespace(force=True, force_since='2024-01-01', single_pass=False,
                           single_pass_name=None)
    assert facet._watch_scan_args(args) == ['--force-since', '2024-01-01']
    args = SimpleNamespace(force=False, force_since=None, single_pass=True,
                           single_pass_name='portrait')
    assert facet._watch_scan_args(args) == ['--single-pass', '--pass', 'portrait']
    args = SimpleNamespace(force=False, force_since=None, single_pass=False,
                           single_pass_name=None)
    assert facet._watch_scan_args(args) == []


def test_suggest_person_merges_spawns_the_viewer_on_the_given_library(tmp_path, monkeypatch):
    import socket
    import time
    import webbrowser
    spawned = []

    class _Viewer:
        def wait(self):
            pass

    def fake_popen(cmd, **kw):
        spawned.append(kw.get('env'))
        return _Viewer()

    monkeypatch.setattr(subprocess, 'Popen', fake_popen)
    monkeypatch.setattr(socket.socket, 'connect_ex', lambda self, addr: 1)
    monkeypatch.setattr(webbrowser, 'open', lambda url: None)
    monkeypatch.setattr(time, 'sleep', lambda s: None)
    monkeypatch.setenv('DB_PATH', '/somewhere/else.db')
    db = tmp_path / 'mine.db'
    monkeypatch.setattr(sys, 'argv', ['facet.py', '--suggest-person-merges',
                                      '--merge-threshold', '0.5', '--db', str(db)])
    with pytest.raises(SystemExit):
        facet.main()
    assert [env['DB_PATH'] for env in spawned] == [str(db.resolve())]


def test_viewer_spawn_env_targets_the_library_the_command_targets(tmp_path, monkeypatch):
    monkeypatch.setenv('DB_PATH', '/somewhere/else.db')
    db = tmp_path / 'mine.db'
    db.write_text('')
    env = facet._viewer_spawn_env(str(db))
    assert env['DB_PATH'] == str(db.resolve())


def test_migrate_user_preferences_missing_table_exits_non_zero(tmp_path, monkeypatch):
    # The missing-table branch used to log and return: cron read the migration
    # as applied while not one rating moved.
    import database
    db = tmp_path / 'x.db'
    sqlite3.connect(str(db)).close()
    monkeypatch.setattr(database, 'init_database', lambda *a, **k: None)
    with pytest.raises(SystemExit) as raised:
        database.migrate_user_preferences('someone', str(db))
    assert raised.value.code == 1


# ---------------------------------------------------------------------------
# --help smoke for every CLI flag
# ---------------------------------------------------------------------------

def test_reconcile_keywords_requires_export_sidecars_before_database_creation(tmp_path):
    db = tmp_path / 'must-not-exist.db'
    result = _run(FACET, '--db', str(db), '--reconcile-keywords')
    assert result.returncode == 2
    assert '--reconcile-keywords requires --export-sidecars' in result.stderr
    assert not db.exists()


@pytest.mark.skipif(shutil.which('exiftool') is None, reason='requires ExifTool')
@pytest.mark.parametrize('embed', [False, True])
def test_cli_export_preserves_numeric_keyword(tmp_path, embed, seed_keywords):
    from PIL import Image
    from db.schema import init_database
    from processing.xmp_export import XmpRating, build_xmp, _read_existing_metadata, _resolve_exiftool
    image = tmp_path / 'numeric.jpg'
    Image.new('RGB', (16, 16)).save(image)
    sidecar = Path(str(image) + '.xmp')
    sidecar.write_text(build_xmp(XmpRating()), encoding='utf-8')
    names = seed_keywords((image, sidecar))
    db = tmp_path / 'numeric.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.execute('INSERT INTO photos(path,tags) VALUES (?,?)', (str(image), 'facet-tag'))
    flags = ['--embed-originals'] if embed else []
    result = _run(FACET, '--db', str(db), '--export-sidecars', 'all', *flags)
    assert result.returncode == 0, result.stderr
    assert '1 written' in result.stdout + result.stderr
    for target in (image, sidecar) if embed else (sidecar,):
        flat, _, _ = _read_existing_metadata(str(target), _resolve_exiftool(), timeout=30, strict=True)
        assert set(flat) == {*names, 'facet-tag'}


class TestHelpSmoke:
    def test_facet_help(self):
        result = _run(FACET, '--help')
        assert result.returncode == 0
        assert 'usage: facet.py' in result.stdout
        # A few representative flags must show in --help.
        for flag in (
            '--force', '--single-pass', '--pass', '--dry-run',
            '--recompute-average', '--recompute-tags',
            '--extract-faces-gpu-incremental', '--cluster-faces-force',
            '--export-csv', '--export-json', '--list-models',
            '--doctor', '--optimize-weights', '--comparison-stats',
            '--validate-categories', '--sidecar-naming',
        ):
            assert flag in result.stdout, f"flag missing from facet.py --help: {flag}"

    def test_database_help(self):
        result = _run(DATABASE, '--help')
        assert result.returncode == 0
        for flag in (
            '--info', '--migrate-tags', '--refresh-stats', '--stats-info',
            '--vacuum', '--analyze', '--optimize',
            '--cleanup-orphaned-persons', '--export-viewer-db',
            '--add-user', '--migrate-user-preferences', '--rotate-secret',
            '--rebuild-fts', '--populate-vec',
            '--migrate-storage-fs', '--migrate-storage-db',
        ):
            assert flag in result.stdout, f"flag missing from database.py --help: {flag}"

    def test_validate_db_help(self):
        result = _run(VALIDATE, '--help')
        assert result.returncode == 0
        for flag in ('--db', '--auto-fix', '--report-only'):
            assert flag in result.stdout

    def test_viewer_help(self):
        # Importing viewer.py exits cleanly under --help even though it
        # eventually starts uvicorn — argparse short-circuits.
        result = _run(str(REPO_ROOT / 'viewer.py'), '--help')
        assert result.returncode == 0
        for flag in ('--port', '--host', '--workers', '--reload', '--production'):
            assert flag in result.stdout


# ---------------------------------------------------------------------------
# database.py — read + write maintenance ops
# ---------------------------------------------------------------------------

class TestDatabaseCli:
    def test_init_creates_expected_tables(self, tmp_path):
        db_path = tmp_path / 'init.db'
        result = _run(DATABASE, '--db', str(db_path))
        assert result.returncode == 0
        # database.py logs to stderr.
        combined = result.stdout + result.stderr
        assert 'Database initialized' in combined
        conn = sqlite3.connect(db_path)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        # Spot-check the core schema set.
        for t in ('photos', 'faces', 'persons', 'photo_tags',
                  'comparisons', 'albums', 'photos_fts'):
            assert t in tables, f"{t} missing from initialised DB"
        conn.close()

    def test_migrate_user_preferences_without_user_exits_1(self, tmp_path):
        """A missing --user is a refusal: the exit code must say so, never 0."""
        result = _run(DATABASE, '--db', str(tmp_path / 'x.db'), '--migrate-user-preferences')
        assert result.returncode == 1
        assert '--user USERNAME is required' in result.stdout + result.stderr

    def test_info_reports_schema(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--info')
        assert result.returncode == 0
        combined = (result.stdout + result.stderr).lower()
        assert 'columns' in combined
        assert 'indexes' in combined

    def test_stats_info_handles_empty_cache(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--stats-info')
        assert result.returncode == 0

    def test_refresh_stats_populates_cache(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--refresh-stats')
        assert result.returncode == 0
        conn = sqlite3.connect(seeded_db)
        row_count = conn.execute("SELECT COUNT(*) FROM stats_cache").fetchone()[0]
        conn.close()
        assert row_count > 0

    def test_rebuild_fts_indexes_photos(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--rebuild-fts')
        assert result.returncode == 0
        assert 'FTS index rebuilt' in (result.stdout + result.stderr)
        conn = sqlite3.connect(seeded_db)
        n = conn.execute("SELECT COUNT(*) FROM photos_fts").fetchone()[0]
        conn.close()
        assert n == 2

    def test_migrate_tags_handles_empty_tags(self, seeded_db):
        # Photos in fixture have no tags — command should still complete.
        result = _run(DATABASE, '--db', seeded_db, '--migrate-tags')
        assert result.returncode == 0

    def test_vacuum_completes(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--vacuum')
        assert result.returncode == 0

    def test_analyze_completes(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--analyze')
        assert result.returncode == 0

    def test_optimize_runs_vacuum_plus_analyze(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--optimize')
        assert result.returncode == 0

    def test_cleanup_orphaned_persons_noop_on_empty(self, seeded_db):
        # No persons in fixture → command exits cleanly.
        result = _run(DATABASE, '--db', seeded_db, '--cleanup-orphaned-persons')
        assert result.returncode == 0

    def test_cleanup_missing_photos_dry_run(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--cleanup-missing-photos', '--dry-run')
        assert result.returncode == 0
        combined = result.stdout + result.stderr
        assert 'Found 2 photos in the database that are missing on disk.' in combined
        assert 'DRY RUN' in combined
        # Check that photos were not deleted
        conn = sqlite3.connect(seeded_db)
        count = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        conn.close()
        assert count == 2

    def test_cleanup_missing_photos_execution(self, seeded_db):
        # Refresh stats cache first so we can verify invalidation
        _run(DATABASE, '--db', seeded_db, '--refresh-stats')

        # Verify stats cache has entries
        conn = sqlite3.connect(seeded_db)
        stats_count = conn.execute("SELECT COUNT(*) FROM stats_cache").fetchone()[0]
        assert stats_count > 0
        conn.close()

        # Both seeded photos are missing → all-missing guard requires --force.
        result = _run(DATABASE, '--db', seeded_db, '--cleanup-missing-photos', '--force', '--purge')
        assert result.returncode == 0
        combined = result.stdout + result.stderr
        assert 'Successfully removed 2 missing files from the database.' in combined

        # Check that photos were deleted and stats_cache was cleared
        conn = sqlite3.connect(seeded_db)
        count = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        stats_rows = conn.execute("SELECT key, value FROM stats_cache").fetchall()
        conn.close()
        assert count == 0
        # Only the metric-ranges eviction tombstone survives the wipe.
        assert stats_rows == [('metric_ranges', None)]

    def test_cleanup_missing_photos_all_missing_refused_without_force(self, seeded_db):
        # Every photo missing looks like an unmounted volume → refuse to wipe.
        result = _run(DATABASE, '--db', seeded_db, '--cleanup-missing-photos', '--purge')
        assert result.returncode != 0
        assert 'refusing to wipe' in (result.stdout + result.stderr)
        conn = sqlite3.connect(seeded_db)
        count = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        conn.close()
        assert count == 2  # nothing deleted

    def test_cleanup_missing_photos_cascades_and_cleans_orphans(self, seeded_db, tmp_path):
        # Point /a.jpg at a real file so it survives; /b.jpg stays missing. This
        # also keeps us under the all-missing guard without needing --force.
        present = tmp_path / 'present.jpg'
        present.write_bytes(b'x')
        conn = sqlite3.connect(seeded_db)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("UPDATE photos SET path = ? WHERE path = '/a.jpg'", (str(present),))
        # Dependent rows for the missing photo: cascaded (faces, photo_tags) and
        # non-cascaded (album_photos, album cover).
        conn.execute("INSERT INTO faces(photo_path, face_index, embedding) VALUES ('/b.jpg', 0, X'00')")
        conn.execute("INSERT INTO photo_tags(photo_path, tag) VALUES ('/b.jpg', 'beach')")
        conn.execute("INSERT INTO albums(name, cover_photo_path) VALUES ('A', '/b.jpg')")
        album_id = conn.execute("SELECT id FROM albums").fetchone()[0]
        conn.execute("INSERT INTO album_photos(album_id, photo_path) VALUES (?, '/b.jpg')", (album_id,))
        conn.commit()
        conn.close()

        result = _run(DATABASE, '--db', seeded_db, '--cleanup-missing-photos', '--purge')
        assert result.returncode == 0, result.stderr

        conn = sqlite3.connect(seeded_db)
        assert conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0] == 1  # present.jpg remains
        assert conn.execute("SELECT COUNT(*) FROM faces WHERE photo_path = '/b.jpg'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM photo_tags WHERE photo_path = '/b.jpg'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM album_photos WHERE photo_path = '/b.jpg'").fetchone()[0] == 0
        assert conn.execute("SELECT cover_photo_path FROM albums WHERE id = ?", (album_id,)).fetchone()[0] is None
        conn.close()

    def test_dry_run_alone_errors(self, seeded_db):
        result = _run(DATABASE, '--db', seeded_db, '--dry-run')
        assert result.returncode != 0
        assert 'can only be used with --cleanup-missing-photos' in (result.stdout + result.stderr)

    def test_rotate_secret_refuses_under_the_env_override(self, seeded_db):
        """Wiring check for --rotate-secret that cannot touch the real secret.

        ``FACET_JWT_SECRET`` wins on every read, so rewriting the file would
        rotate nothing. The refusal proves argparse reaches
        ``api.config.rotate_secret`` while leaving this checkout's own
        ``.facet_secret`` (and therefore the developer's session) alone; the
        rotation itself is covered in-process, against a temp path, by
        tests/test_api_config.py::TestSecretRotation.

        The exit code is the contract, not a detail: this is a security
        operation run from deploy scripts and runbooks, where a zero exit is
        read as "the key is now rotated" and the next step proceeds on a
        secret that never changed.
        """
        secret_file = REPO_ROOT / '.facet_secret'
        before = secret_file.read_bytes() if secret_file.exists() else None

        result = _run(DATABASE, '--db', seeded_db, '--rotate-secret',
                      env_extra={'FACET_JWT_SECRET': 'injected-by-the-orchestrator'})

        assert result.returncode != 0, "a refused rotation must not report success"
        assert 'FACET_JWT_SECRET' in (result.stdout + result.stderr)
        after = secret_file.read_bytes() if secret_file.exists() else None
        assert after == before, "a refused rotation must not touch the stored secret"

    def test_rotate_secret_is_not_classified_as_a_library_write(self):
        """It touches no database row, so it must not take the library mutex.

        A missing ``_NON_INIT_ARGS`` entry would make ``_is_default_init``
        true, falling the command through to the init/upgrade branch that
        holds the library lock and runs schema DDL.
        """
        import argparse

        import database as database_module

        assert 'rotate_secret' in database_module._NON_INIT_ARGS
        assert 'rotate_secret' not in database_module.LIBRARY_REWRITING_ARGS
        args = argparse.Namespace(rotate_secret=True, dry_run=False)
        assert not database_module._is_default_init(args)
        assert database_module._hold_library_lock(args) is None


# ---------------------------------------------------------------------------
# database.py — the scoring_config.json round-trip behind --add-user
# ---------------------------------------------------------------------------

_LEGACY_SECRET_KEY = 'share_secret'
_A_SECRET = 'a' * 64
_GROUP_READABLE_MODE = 0o664
_OWNER_ONLY_MODE = 0o600

# os.chmod on Windows can only toggle the read-only attribute -- any mode
# with a write bit set (0o600, 0o664, ...) collapses to 0o666 on NTFS, so
# assertions comparing st_mode to a specific POSIX mode cannot pass there.
_WIN32_PERMS_REASON = "POSIX permission semantics"


def _mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


@pytest.fixture()
def temp_config(tmp_path, monkeypatch):
    """Point database.py's config round-trip at a throwaway file.

    In-process rather than through a subprocess so the round-trip itself is
    under test: ``--add-user`` against this checkout would rewrite the
    developer's own scoring_config.json, and the end-to-end shape (where the
    ``api.config`` import evicts the key from the very file being written)
    is covered against an isolated install in
    tests/test_api_config.py::TestAddUserDoesNotResurrectTheSecret.
    """
    import database as database_module

    config_path = tmp_path / 'scoring_config.json'
    config_path.write_text(json.dumps({
        _LEGACY_SECRET_KEY: _A_SECRET,
        'users': {'shared_directories': []},
    }))
    os.chmod(config_path, _GROUP_READABLE_MODE)
    monkeypatch.setattr(database_module, 'CONFIG_PATH', str(config_path))
    return config_path


class TestConfigRoundTrip:
    """F1: the CLI's read-whole / write-whole config round-trip must not carry
    the server secret back into the git-tracked config.

    ``_save_config`` imports ``api.config_writes``, and that import resolves
    the server secret — migrating ``share_secret`` out of scoring_config.json
    and rewriting the file without it. The dict being saved was read BEFORE
    that happened, so writing it verbatim put the key straight back, undoing
    the migration one line after it ran and re-publishing the secret into a
    tracked file. The key is dropped on both sides of the round-trip so no
    caller in between can reintroduce it.
    """

    def test_load_drops_the_legacy_server_secret(self, temp_config):
        import database as database_module

        assert _LEGACY_SECRET_KEY in json.loads(temp_config.read_text())

        config = database_module._load_config()

        assert _LEGACY_SECRET_KEY not in config

    def test_save_never_writes_the_legacy_server_secret_back(self, temp_config):
        """The half a caller could otherwise reintroduce: a dict read from
        somewhere else, or built by hand, still must not republish the key."""
        import database as database_module

        database_module._save_config({
            _LEGACY_SECRET_KEY: _A_SECRET,
            'users': {'shared_directories': []},
        })

        assert _LEGACY_SECRET_KEY not in json.loads(temp_config.read_text())
        assert _A_SECRET not in temp_config.read_text()

    def test_add_user_rejections_exit_non_zero(self, temp_config):
        """A deployment script must be able to tell a created user from a
        rejected one: bad role, duplicate user and mismatched passwords each
        exit 1 (same contract as --rotate-secret), never a silent 0."""
        from unittest import mock

        import database as database_module

        with pytest.raises(SystemExit) as bad_role:
            with mock.patch('getpass.getpass', return_value='pw'):
                database_module.add_user('alice', 'adminn')
        assert bad_role.value.code == 1
        assert 'alice' not in json.loads(temp_config.read_text())['users']

        with mock.patch('getpass.getpass', return_value='pw'):
            database_module.add_user('bob', 'user', display_name='Bob')
        with pytest.raises(SystemExit) as duplicate:
            with mock.patch('getpass.getpass', return_value='pw'):
                database_module.add_user('bob', 'user')
        assert duplicate.value.code == 1

        with pytest.raises(SystemExit) as mismatch:
            with mock.patch('getpass.getpass',
                            side_effect=['pw', 'different']):
                database_module.add_user('carol', 'user')
        assert mismatch.value.code == 1
        saved = json.loads(temp_config.read_text())['users']
        # 'shared_directories' rides in the same mapping; only real users matter.
        assert {k for k in saved if k != 'shared_directories'} == {'bob'}

    def test_add_user_writes_the_user_and_no_secret(self, temp_config):
        from unittest import mock

        import database as database_module

        with mock.patch('getpass.getpass', return_value='pw'):
            database_module.add_user('alice', 'admin', display_name='Alice')

        saved = json.loads(temp_config.read_text())
        assert saved['users']['alice']['role'] == 'admin'
        assert saved['users']['alice']['password_hash']
        assert _LEGACY_SECRET_KEY not in saved
        assert _A_SECRET not in temp_config.read_text()

    @pytest.mark.skipif(sys.platform == "win32", reason=_WIN32_PERMS_REASON)
    def test_save_backs_the_config_up_owner_only(self, temp_config):
        """The backup holds every ``users.*.password_hash`` just written.

        ``shutil.copy2`` copies the MODE along with the bytes, so a backup of
        a 0664 config landed 0664 — readable by every local account. The
        shared owner-only primitive is what makes this 0600.
        """
        import database as database_module

        database_module._save_config({'users': {'shared_directories': []}})

        backups = sorted(temp_config.parent.glob('scoring_config.json.backup.*'))
        assert len(backups) == 1
        assert _mode_of(backups[0]) == _OWNER_ONLY_MODE
        assert _mode_of(temp_config) == _GROUP_READABLE_MODE, "the config's own mode is not the backup's"


# ---------------------------------------------------------------------------
# facet.py — read-only entry points
# ---------------------------------------------------------------------------

class TestFacetReadOnlyCli:
    def test_list_models(self):
        result = _run(FACET, '--list-models')
        assert result.returncode == 0
        out = (result.stdout + result.stderr).lower()
        assert 'vram' in out or 'profile' in out

    def test_validate_categories(self):
        result = _run(FACET, '--validate-categories')
        assert result.returncode == 0
        combined = (result.stdout + result.stderr).lower()
        assert 'category' in combined or 'categories' in combined

    def test_comparison_stats_on_seeded_db(self, seeded_db):
        result = _run(FACET, '--db', seeded_db, '--comparison-stats')
        assert result.returncode == 0
        assert 'COMPARISON STATISTICS' in (result.stdout + result.stderr)

    def test_no_args_prints_help_or_errors_cleanly(self):
        # `facet.py` with no positional arg and no other flags should not
        # crash with a traceback — argparse should give usage.
        result = _run(FACET, timeout=30)
        # Either exit 0 (prints help) or exit 2 (argparse usage error).
        assert result.returncode in (0, 1, 2)
        assert 'Traceback' not in result.stderr


# ---------------------------------------------------------------------------
# Export commands
# ---------------------------------------------------------------------------

class TestExportCli:
    def test_export_csv_to_named_file(self, seeded_db, tmp_path):
        out_path = tmp_path / 'export.csv'
        result = _run(FACET, '--db', seeded_db, '--export-csv', str(out_path))
        assert result.returncode == 0
        assert out_path.exists()
        # CSV starts with a header row.
        with out_path.open() as f:
            header = f.readline()
        assert 'path' in header.lower()

    def test_export_csv_refuses_the_database_path(self, seeded_db):
        """A one-argument typo (--export-csv <db> instead of --export-json <db>)
        must not truncate the library: the CSV branch opens its output 'w',
        so without the alias guard it destroyed the database mid-export."""
        result = _run(FACET, '--db', seeded_db, '--export-csv', seeded_db)
        assert result.returncode == 1
        assert 'must not overwrite the source database' in result.stdout + result.stderr
        # The library survives: a follow-up export still reads it.
        again = _run(FACET, '--db', seeded_db, '--export-json', str(seeded_db) + '.json')
        assert again.returncode == 0
        assert json.loads(Path(str(seeded_db) + '.json').read_text())['count'] == 2

    def test_export_json_to_named_file(self, seeded_db, tmp_path):
        out_path = tmp_path / 'export.json'
        result = _run(FACET, '--db', seeded_db, '--export-json', str(out_path))
        assert result.returncode == 0
        assert out_path.exists()
        data = json.loads(out_path.read_text())
        # The exporter wraps the rows in a `{"photos": [...], "count": N}`
        # envelope rather than emitting a bare list.
        assert isinstance(data, dict)
        assert isinstance(data['photos'], list)
        assert data['count'] == 2
        assert {row['path'] for row in data['photos']} == {'/a.jpg', '/b.jpg'}


class TestExportManifestCli:
    """``--export-manifest`` — the Lightroom-plugin feed.

    Unlike ``--export-csv``/``--export-json``, the optional argument scopes
    the export to a path subtree rather than naming the output file: the
    manifest always lands at ``facet_manifest.json`` in the working directory,
    since it is meant to be re-generated in place for a tool that re-reads a
    fixed path.
    """

    @staticmethod
    def _manifest_paths(tmp_path):
        """The three seeded photo paths, built from ``tmp_path`` rather than
        hardcoded POSIX literals like ``/library/a/keep.jpg``.

        ``--export-manifest``'s root scoping goes through
        ``build_root_filter``, which normalises the scope argument with
        ``os.path.abspath`` (separators, and a drive-letter rewrite on
        Windows). A literal ``/library/a`` collides with that rewrite: on
        Windows it becomes ``D:\\library\\a`` while the seeded rows keep the
        literal forward-slash string, so the prefix match misses everything.
        Real absolute paths under ``tmp_path`` are already in the form
        ``os.path.abspath`` normalises to, on every platform -- the same fix
        applied to the map_disk_path boundary tests in 8c8815b.
        """
        return (
            str(tmp_path / 'library' / 'a' / 'keep.jpg'),
            str(tmp_path / 'library' / 'a' / 'reject.jpg'),
            str(tmp_path / 'library' / 'b' / 'other.jpg'),
        )

    def _seed_manifest_db(self, tmp_path):
        db_path = tmp_path / 'manifest.db'
        result = _run(DATABASE, '--db', str(db_path))
        assert result.returncode == 0, result.stderr
        keep, reject, other = self._manifest_paths(tmp_path)
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO photos(path, filename, aggregate, category, star_rating, "
            "is_favorite, is_rejected, is_burst_lead) VALUES "
            "(?, 'keep.jpg', 8.5, 'portrait', 4, 1, 0, 0)", (keep,)
        )
        conn.execute(
            "INSERT INTO photos(path, filename, aggregate, category, star_rating, "
            "is_favorite, is_rejected, is_burst_lead) VALUES "
            "(?, 'reject.jpg', 3.0, 'default', 0, 0, 1, 1)", (reject,)
        )
        conn.execute(
            "INSERT INTO photos(path, filename, aggregate, category, star_rating, "
            "is_favorite, is_rejected, is_burst_lead) VALUES "
            "(?, 'other.jpg', 7.0, 'landscape', 3, 0, 0, 0)", (other,)
        )
        conn.commit()
        conn.close()
        return str(db_path)

    def test_scoped_export_is_compact_with_rating_columns_and_version(self, tmp_path):
        db = self._seed_manifest_db(tmp_path)
        keep, reject, other = self._manifest_paths(tmp_path)
        scope = str(tmp_path / 'library' / 'a')
        result = _run(FACET, '--db', db, '--export-manifest', scope, cwd=str(tmp_path))
        assert result.returncode == 0, result.stderr

        out_path = tmp_path / 'facet_manifest.json'
        assert out_path.exists()
        raw = out_path.read_bytes()
        assert b'\n' not in raw  # compact: no pretty-printed indentation

        data = json.loads(raw)
        assert data['version'] == 2
        assert data['generated_at']
        photos = {p['path']: p for p in data['photos']}
        # other.jpg (library/b) is out of the library/a scope.
        assert set(photos) == {keep, reject}

        keep_photo = photos[keep]
        assert keep_photo['star_rating'] == 4
        assert keep_photo['is_favorite'] is True
        assert keep_photo['is_rejected'] is False
        assert keep_photo['is_burst_lead'] is False
        assert keep_photo['scores']['aggregate'] == 8.5

        rejected = photos[reject]
        assert rejected['star_rating'] == 0
        assert rejected['is_favorite'] is False
        assert rejected['is_rejected'] is True
        assert rejected['is_burst_lead'] is True

    def test_bare_flag_exports_whole_library(self, tmp_path):
        db = self._seed_manifest_db(tmp_path)
        keep, reject, other = self._manifest_paths(tmp_path)
        result = _run(FACET, '--db', db, '--export-manifest', cwd=str(tmp_path))
        assert result.returncode == 0, result.stderr
        data = json.loads((tmp_path / 'facet_manifest.json').read_text())
        assert {p['path'] for p in data['photos']} == {keep, reject, other}

    # --- multi-user mode -------------------------------------------------
    #
    # In multi-user mode the viewer writes ratings to `user_preferences` and
    # leaves the `photos` rating columns at 0, so a manifest built from the
    # `photos` columns exports all-zero ratings and the Lightroom plug-in
    # reports "Already up to date" for every photo. `--user` must reach the
    # manifest exactly as it reaches `--export-sidecars`.

    def _seed_alice(self, db, path):
        """Give `alice` ratings that differ from the photos row on all three
        columns, so a manifest built from the wrong source cannot pass."""
        conn = sqlite3.connect(db)
        conn.execute(
            "INSERT INTO user_preferences(user_id, photo_path, star_rating, "
            "is_favorite, is_rejected) VALUES ('alice', ?, 5, 0, 1)", (path,)
        )
        conn.commit()
        conn.close()

    def _export_multi_user(self, tmp_path, db, *extra):
        """Run `--export-manifest` with multi-user mode forced on.

        `is_multi_user_enabled()` reads the checkout's own scoring_config.json
        at import of `api.config` and has no env override, so a subprocess CLI
        test cannot make the install multi-user without editing the developer's
        config. Patching the module attribute before facet.py runs is the
        subprocess twin of the monkeypatch in tests/test_xmp_user_ratings.py,
        and works for the same reason: processing/xmp_export.py imports the
        function inside the call, so it resolves the patched attribute.
        """
        driver = (
            "import runpy, sys; import api.config; "
            "api.config.is_multi_user_enabled = lambda: True; "
            "sys.argv = sys.argv[1:]; "
            "runpy.run_path(sys.argv[0], run_name='__main__')"
        )
        return _run('-c', driver, FACET, '--db', db, '--export-manifest', *extra,
                    cwd=str(tmp_path), env_extra={'PYTHONPATH': str(REPO_ROOT)})

    def test_multi_user_export_carries_the_users_own_ratings(self, tmp_path):
        db = self._seed_manifest_db(tmp_path)
        keep, _reject, other = self._manifest_paths(tmp_path)
        self._seed_alice(db, keep)

        result = self._export_multi_user(tmp_path, db, '--user', 'alice')
        assert result.returncode == 0, result.stderr

        photos = {p['path']: p
                  for p in json.loads((tmp_path / 'facet_manifest.json').read_bytes())['photos']}
        # alice's row wins over the photos row's (4, favorite, not rejected) …
        assert photos[keep]['star_rating'] == 5
        assert photos[keep]['is_favorite'] is False
        assert photos[keep]['is_rejected'] is True
        # … and a photo she never rated COALESCEs to unrated rather than
        # dropping out of the manifest or leaking the global 3 stars.
        assert photos[other]['star_rating'] == 0
        assert photos[other]['is_favorite'] is False
        assert photos[other]['is_rejected'] is False

    def test_multi_user_export_without_user_keeps_the_global_columns(self, tmp_path):
        db = self._seed_manifest_db(tmp_path)
        keep, _reject, other = self._manifest_paths(tmp_path)
        self._seed_alice(db, keep)

        result = self._export_multi_user(tmp_path, db)  # no --user
        assert result.returncode == 0, result.stderr

        photos = {p['path']: p
                  for p in json.loads((tmp_path / 'facet_manifest.json').read_bytes())['photos']}
        # Types and values are the single-user contract the Lua plug-in reads.
        assert photos[keep]['star_rating'] == 4
        assert photos[keep]['is_favorite'] is True
        assert photos[keep]['is_rejected'] is False
        assert photos[other]['star_rating'] == 3


class TestImportLightroomCli:
    """``--import-lightroom`` — the Lightroom-wins reverse-sync importer."""

    def _seed_db(self, tmp_path):
        db_path = tmp_path / 'lr.db'
        result = _run(DATABASE, '--db', str(db_path))
        assert result.returncode == 0, result.stderr
        matched_path = str(tmp_path / 'matched.jpg')
        conn = sqlite3.connect(db_path)
        conn.execute(
            "INSERT INTO photos(path, filename, aggregate, category) VALUES (?, 'matched.jpg', 5.0, 'default')",
            (matched_path,),
        )
        conn.commit()
        conn.close()
        return str(db_path), matched_path

    def _write_state_file(self, tmp_path, matched_path, name='lr_state.json'):
        state = {
            'format': 'facet-lightroom-state',
            'version': 1,
            'photos': [
                {'path': matched_path, 'rating': 4, 'pick': 1},
                {'path': str(tmp_path / 'unknown.jpg'), 'rating': 2},
            ],
        }
        state_path = tmp_path / name
        state_path.write_text(json.dumps(state))
        return str(state_path)

    def _multi_user_config(self, tmp_path, users=('alice',)):
        config = {'users': {u: {'role': 'user'} for u in users}}
        config['users']['shared_directories'] = []
        config_path = tmp_path / 'scoring_config.json'
        config_path.write_text(json.dumps(config))
        return str(config_path)

    def test_reports_matched_unmatched_changed_on_stdout(self, tmp_path):
        db, matched_path = self._seed_db(tmp_path)
        state_file = self._write_state_file(tmp_path, matched_path)

        result = _run(FACET, '--db', db, '--import-lightroom', state_file)

        assert result.returncode == 0, result.stderr
        assert 'matched=1 unmatched=1 changed=1' in result.stdout
        conn = sqlite3.connect(db)
        row = conn.execute(
            "SELECT star_rating, is_favorite FROM photos WHERE path = ?", (matched_path,)
        ).fetchone()
        conn.close()
        assert row == (4, 1)

    def test_multi_user_without_user_flag_exits_1(self, tmp_path):
        db, matched_path = self._seed_db(tmp_path)
        state_file = self._write_state_file(tmp_path, matched_path)
        config_path = self._multi_user_config(tmp_path)

        result = _run(FACET, '--db', db, '--config', config_path, '--import-lightroom', state_file)

        assert result.returncode == 1
        assert 'user' in result.stderr.lower()

    def test_unknown_user_exits_1(self, tmp_path):
        db, matched_path = self._seed_db(tmp_path)
        state_file = self._write_state_file(tmp_path, matched_path)
        config_path = self._multi_user_config(tmp_path)

        result = _run(FACET, '--db', db, '--config', config_path,
                      '--import-lightroom', state_file, '--user', 'bob')

        assert result.returncode == 1

    def test_known_multi_user_writes_user_preferences(self, tmp_path):
        """I4: --config X --user alice must resolve multi-user from X (the
        SAME config that validated 'alice') and write alice's row in
        user_preferences -- never re-derive it from
        api.config.is_multi_user_enabled(), which reads
        default_config_path()/$FACET_CONFIG, a DIFFERENT file that is absent
        in this subprocess and so would (before the fix) report single-user
        and silently write the GLOBAL photos columns instead."""
        db, matched_path = self._seed_db(tmp_path)
        state_file = self._write_state_file(tmp_path, matched_path)
        config_path = self._multi_user_config(tmp_path)

        result = _run(FACET, '--db', db, '--config', config_path,
                      '--import-lightroom', state_file, '--user', 'alice')

        assert result.returncode == 0, result.stderr
        assert 'matched=1' in result.stdout

        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        global_row = conn.execute(
            "SELECT star_rating, is_favorite FROM photos WHERE path = ?", (matched_path,)
        ).fetchone()
        user_row = conn.execute(
            "SELECT star_rating, is_favorite FROM user_preferences "
            "WHERE user_id = 'alice' AND photo_path = ?", (matched_path,)
        ).fetchone()
        conn.close()

        # The global photos row is UNCHANGED (still the seeded 0/0) ...
        assert tuple(global_row) == (0, 0)
        # ... and alice's own row in user_preferences carries the import.
        assert user_row is not None
        assert tuple(user_row) == (4, 1)

    def test_rejects_a_manifest_file_before_any_write(self, tmp_path):
        db, matched_path = self._seed_db(tmp_path)
        manifest = {
            'version': 2, 'generated_at': '2026-01-01T00:00:00Z',
            'photos': [{'path': matched_path, 'star_rating': 5}],
        }
        manifest_path = tmp_path / 'facet_manifest.json'
        manifest_path.write_text(json.dumps(manifest))

        result = _run(FACET, '--db', db, '--import-lightroom', str(manifest_path))

        assert result.returncode == 1
        conn = sqlite3.connect(db)
        star = conn.execute(
            "SELECT star_rating FROM photos WHERE path = ?", (matched_path,)
        ).fetchone()[0]
        conn.close()
        assert star == 0


# ---------------------------------------------------------------------------
# validate_db.py
# ---------------------------------------------------------------------------

class TestValidateDbCli:
    def test_report_only_on_seeded_db(self, seeded_db):
        # validate_db.py uses the logging module but does not call
        # basicConfig itself, so its output is silent without an explicit
        # configuration. Exit code 0 is sufficient: report-only mode never
        # prompts and never fails on a fresh DB.
        result = _run(VALIDATE, '--db', seeded_db, '--report-only')
        assert result.returncode == 0

    def test_auto_fix_on_seeded_db(self, seeded_db):
        # Auto-fix on a clean DB should be a noop — exit 0.
        result = _run(VALIDATE, '--db', seeded_db, '--auto-fix')
        assert result.returncode == 0


@pytest.mark.parametrize('flag', ['--extract-gps', '--rescan-gps'])
def test_gps_exif_cli_preserves_manual_points_and_clears(tmp_path, flag):
    from db.schema import init_database
    db = str(tmp_path / 'gps.db')
    init_database(db)
    with sqlite3.connect(db) as conn:
        conn.executemany('INSERT INTO photos(path,filename,gps_latitude,gps_longitude,gps_manually_set) VALUES (?,?,?,?,?)', [
            ('/manual', 'manual', 8, 9, 1),
            ('/cleared', 'cleared', None, None, 1),
            ('/exif', 'exif', None, None, 0),
        ])
    driver = (
        'import runpy, sys; import exiftool.exiftool_batch as exif; '
        'exif.get_exif_batch = lambda paths: {p: {"gps_latitude": 1, "gps_longitude": 2} for p in paths}; '
        'sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name="__main__")'
    )
    result = _run('-c', driver, FACET, '--db', db, flag, cwd=str(tmp_path), env_extra={'PYTHONPATH': str(REPO_ROOT)})
    assert result.returncode == 0, result.stderr
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT path,gps_latitude,gps_longitude,gps_manually_set FROM photos ORDER BY path').fetchall() == [
            ('/cleared', None, None, 1), ('/exif', 1, 2, 0), ('/manual', 8, 9, 1)]


def test_overwrite_manual_gps_requires_explicit_import(tmp_path):
    result = _run(FACET, '--overwrite-manual-gps', '--db', str(tmp_path / 'unused.db'))
    assert result.returncode == 2
    assert '--overwrite-manual-gps requires --import-sidecars' in result.stderr
    assert not (tmp_path / 'unused.db').exists()


@pytest.mark.parametrize('policy', ['full', 'basename', 'auto'])
def test_sidecar_naming_requires_explicit_import(tmp_path, policy):
    result = _run(FACET, '--sidecar-naming', policy, '--db', str(tmp_path / 'unused.db'))
    assert result.returncode == 2
    assert '--sidecar-naming requires --import-sidecars' in result.stderr
    assert not (tmp_path / 'unused.db').exists()


def test_sidecar_naming_rejects_unknown_policy(tmp_path):
    result = _run(FACET, '--import-sidecars', '--sidecar-naming', 'newest',
                  '--db', str(tmp_path / 'unused.db'))
    assert result.returncode == 2
    assert 'invalid choice' in result.stderr
    assert not (tmp_path / 'unused.db').exists()


@pytest.mark.parametrize('policy,expected,ambiguous', [
    ('full', 2, 0), ('basename', 5, 0), ('auto', 1, 1),
])
def test_sidecar_naming_cli_imports_or_reports_conflict(tmp_path, policy, expected, ambiguous):
    from db.schema import init_database
    from processing.xmp_export import XmpRating, build_xmp

    db = tmp_path / 'sidecars.db'
    init_database(str(db))
    image = tmp_path / 'p.CR3'
    image.write_bytes(b'disposable original')
    primary = tmp_path / 'p.CR3.xmp'
    basename = tmp_path / 'p.xmp'
    primary.write_text(build_xmp(XmpRating(star_rating=2)), encoding='utf-8')
    basename.write_text(build_xmp(XmpRating(star_rating=5)), encoding='utf-8')
    with sqlite3.connect(db) as conn:
        conn.execute('INSERT INTO photos(path,filename,star_rating) VALUES (?,?,1)', (str(image), image.name))
    before = [p.read_bytes() for p in (image, primary, basename)]
    result = _run(FACET, '--import-sidecars', str(image), '--sidecar-naming', policy,
                  '--db', str(db), cwd=str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert f'Sidecar import ({policy})' in result.stderr
    assert f'{ambiguous} ambiguous' in result.stderr
    assert primary.name in result.stderr and basename.name in result.stderr
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT star_rating FROM photos').fetchone()[0] == expected
    assert [p.read_bytes() for p in (image, primary, basename)] == before



def test_sidecar_naming_cli_reports_mismatch_count_without_unsafe_advice(tmp_path):
    from db.schema import init_database
    from processing.xmp_export import XmpRating, build_xmp

    db = tmp_path / 'sidecars.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        for name in ('same.CR3', 'same.jpg'):
            conn.execute('INSERT INTO photos(path,filename,star_rating) VALUES (?,?,2)',
                         (str(tmp_path / name), name))
    (tmp_path / 'same.xmp').write_text(build_xmp(XmpRating(star_rating=5)), encoding='utf-8')
    result = _run(FACET, '--import-sidecars', '--db', str(db), cwd=str(tmp_path))
    assert result.returncode == 0, result.stderr
    assert '2 naming mismatches' in result.stderr
    assert result.stderr.count('Full-name sidecar policy') == 1
    assert '--sidecar-naming basename' not in result.stderr
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT star_rating FROM photos ORDER BY path').fetchall() == [(2,), (2,)]


class TestWatchExitCode:
    """--watch exits 1 when the watch loop gave up after consecutive failures,
    so a supervisor can tell a fault from a user's Ctrl+C (exit 0)."""

    @staticmethod
    def _handed_over(monkeypatch, tmp_path, *arguments):
        """The arguments that ``facet.py --watch`` with ``arguments`` gives to the watch loop."""
        import processing.watcher

        calls = []
        monkeypatch.setattr(processing.watcher, 'run_watch_loop', lambda *a, **kw: calls.append((a, kw)) or True)
        monkeypatch.setattr(sys, 'argv', ['facet.py', *arguments, '--watch', '--db', str(tmp_path / 'x.db')])
        with pytest.raises(SystemExit):
            facet.main()
        return calls[0]

    @pytest.mark.parametrize('watch_ok, code', [(False, 1), (True, 0)])
    def test_watch_exit_code_follows_the_loop_outcome(self, monkeypatch, tmp_path, watch_ok, code):
        import facet
        import processing.watcher

        monkeypatch.setattr(processing.watcher, 'run_watch_loop', lambda *a, **kw: watch_ok)
        monkeypatch.setattr(sys, 'argv', ['facet.py', str(tmp_path), '--watch',
                                          '--db', str(tmp_path / 'x.db')])
        with pytest.raises(SystemExit) as stopped:
            facet.main()
        assert (stopped.value.code or 0) == code

    def test_watch_forwards_force_to_the_initial_scan_only(self, monkeypatch, tmp_path):
        import facet
        import processing.watcher

        calls = []
        monkeypatch.setattr(processing.watcher, 'run_watch_loop',
                            lambda *a, **kw: calls.append(kw) or True)
        monkeypatch.setattr(sys, 'argv', ['facet.py', str(tmp_path), '--watch', '--force',
                                          '--single-pass', '--db', str(tmp_path / 'x.db')])
        with pytest.raises(SystemExit):
            facet.main()
        assert calls[0]['extra_scan_args'] == ['--single-pass']
        assert calls[0]['initial_scan_args'] == ['--force']

    @pytest.mark.parametrize('flags, seconds', [([], 600), (['--watch-poll', '0'], 0)])
    def test_watch_lists_the_folders_as_the_scan_does(self, monkeypatch, tmp_path, flags, seconds):
        library = tmp_path / 'library'
        for name in ('new.jpg', 'notes.txt', '.hidden/a.jpg', 'proxies/b.jpg', '2026/c.jpg'):
            (library / name).parent.mkdir(parents=True, exist_ok=True)
            (library / name).write_bytes(b'x')
        config = tmp_path / 'config.json'
        config.write_text(json.dumps({'scanning': {'skip_directories': ['proxies']}}), encoding='utf-8')
        monkeypatch.chdir(tmp_path)
        (folders,), options = self._handed_over(monkeypatch, tmp_path, 'library', *flags, '--config', str(config))
        assert folders == [str(library.resolve())]  # Events then spell a path as the listing does.
        files, unreadable, *_ = options['list_photos'](folders)
        assert files == [library.resolve() / 'new.jpg', library.resolve() / '2026' / 'c.jpg']
        assert unreadable == []
        assert options['list_photos'](folders, [str(library.resolve() / '2026')])[0] == files[-1:]
        assert options['poll_seconds'] == seconds

    def test_watch_lists_with_the_scanning_settings_of_the_moment(self, monkeypatch, tmp_path, caplog):
        library, config = tmp_path / 'library', tmp_path / 'config.json'
        (library / 'proxies').mkdir(parents=True)
        for name in ('new.cr2', 'proxies/b.jpg'):
            (library / name).write_bytes(b'x')
        config.write_text('{"scanning": {"skip_raw": true}}', encoding='utf-8')
        (folders,), options = self._handed_over(monkeypatch, tmp_path, str(library), '--config', str(config))
        assert options['list_photos'](folders)[0] == [library.resolve() / 'proxies' / 'b.jpg']
        config.write_text('{"scanning": {"skip_raw": false, "skip_directories": ["proxies"]}}', encoding='utf-8')
        assert options['list_photos'](folders)[0] == [library.resolve() / 'new.cr2']
        for unreadable in (lambda: config.write_text('{"scann', encoding='utf-8'), config.unlink):
            unreadable()
            caplog.clear()
            assert options['list_photos'](folders)[0] == [library.resolve() / 'new.cr2']  # With the last ones.
            assert 'last scanning settings' in caplog.text

    def test_watch_can_ask_which_job_holds_the_library(self, monkeypatch, tmp_path):
        library_job = self._handed_over(monkeypatch, tmp_path, str(tmp_path))[1]['library_job']
        assert library_job() is None
        with facet.LibraryLock(str(tmp_path / 'x.db'), 'recompute'):
            assert library_job().startswith('A recompute is already running')
        assert library_job() is None

    @pytest.mark.parametrize('value', ['-1', 'often'])
    def test_watch_poll_refuses_a_value_that_is_no_time(self, monkeypatch, tmp_path, capsys, value):
        import facet
        import processing.watcher

        monkeypatch.setattr(processing.watcher, 'run_watch_loop', lambda *a, **kw: pytest.fail('started watching'))
        monkeypatch.setattr(sys, 'argv', ['facet.py', str(tmp_path), '--watch', '--watch-poll', value,
                                          '--db', str(tmp_path / 'x.db')])
        with pytest.raises(SystemExit) as stopped:
            facet.main()
        assert stopped.value.code == 2
        assert '--watch-poll' in capsys.readouterr().err

    @pytest.mark.parametrize('flags, message', [
        (['--retry-failed'], 'one-shot worklists'),
        (['PATH', '--retry-failed'], 'one-shot worklists'),
    ])
    def test_watch_refuses_worklists(self, monkeypatch, tmp_path, caplog, flags, message):
        import facet
        import processing.watcher

        calls = []
        monkeypatch.setattr(processing.watcher, 'run_watch_loop',
                            lambda *a, **kw: calls.append(kw) or True)
        argv = [str(tmp_path) if f == 'PATH' else f
                for f in flags]
        monkeypatch.setattr(sys, 'argv', ['facet.py', *argv, '--watch',
                                          '--db', str(tmp_path / 'x.db')])
        with caplog.at_level('ERROR'), pytest.raises(SystemExit) as stopped:
            facet.main()
        assert stopped.value.code == 1
        assert message in caplog.text
        assert calls == []
