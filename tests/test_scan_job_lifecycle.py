"""Durable scan identity and complete-pipeline outcome, with no ML models."""

from contextlib import contextmanager
from contextlib import closing
import errno
import sqlite3
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

import facet
from api import create_app
from api.auth import CurrentUser, require_scan_access
from api.routers import scan
from config import ScoringConfig
from db.schema import init_database
from processing.progress import parse_progress_line
from processing.scan_state import ScanJobLifecycle, ScanRun, VIEWER_JOB_ID_ENV
from utils.exit_codes import ERROR_EXIT_CODE, SAVED_NOTHING_EXIT_CODE, SCAN_DID_NOT_RUN_EXIT_CODE

JOB = 'a' * 32

# Scanner bookkeeping schema at 8c97dbee, before whole-pipeline metadata.
# Use the actual prior DDL, not DROP COLUMN (SQLite >=3.35 only).
RELEASED_SCAN_SCHEMA = """
CREATE TABLE scan_runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 started_at TEXT DEFAULT (datetime('now')), finished_at TEXT,
 status TEXT NOT NULL DEFAULT 'running', mode TEXT, args_json TEXT,
 total_files INTEGER, processed_files INTEGER DEFAULT 0,
 failed_files INTEGER DEFAULT 0, heartbeat_at TEXT
);
CREATE TABLE scan_failures (
 scan_run_id INTEGER NOT NULL REFERENCES scan_runs(id) ON DELETE CASCADE,
 path TEXT NOT NULL, stage TEXT, error TEXT,
 timestamp TEXT DEFAULT (datetime('now')), PRIMARY KEY (scan_run_id,path)
);
CREATE INDEX idx_scan_runs_status ON scan_runs(status);
CREATE INDEX idx_scan_failures_run ON scan_failures(scan_run_id);
"""


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    db = tmp_path / 'job.db'
    init_database(str(db))
    photo = tmp_path / 'one.jpg'
    photo.write_bytes(b'fixture')
    observations = []
    class Scorer:
        def __init__(self, db_path, config, **kwargs):
            self.db_path = db_path
            self.config = config
        def commit(self):
            pass
    class Processor:
        def __init__(self, *args, **kwargs):
            self.metrics = {'photos_saved': 0}
        def process_directory(self, paths):
            assert paths == [str(photo)]
            self.metrics['photos_saved'] += len(paths)
    def bursts(*args):
        with sqlite3.connect(db) as conn:
            observations.append(conn.execute('SELECT status,job_status,job_phase FROM scan_runs').fetchone())
    monkeypatch.setattr('processing.scorer.Facet', Scorer)
    monkeypatch.setattr('processing.multi_pass.ChunkedMultiPassProcessor', Processor)
    monkeypatch.setattr('models.model_manager.ModelManager',
                        lambda *a, **k: SimpleNamespace(text_encoder_name='clip'))
    monkeypatch.setattr('plugins.init_global_plugin_manager', lambda **kwargs: None)
    monkeypatch.setattr('processing.scorer.process_bursts', bursts)
    monkeypatch.setattr(facet, 'detect_all_sequences', lambda *a, **k: None)
    monkeypatch.setattr('tag_existing.tagging_enabled', lambda *a: False)
    monkeypatch.setattr('db.vec.populate_vec_table', lambda *a: None)
    monkeypatch.setattr(facet, 'run_moment_detection', lambda *a, **k: {})
    monkeypatch.setattr(facet, 'run_junk_detection', lambda *a, **k: {})
    monkeypatch.setattr(facet, '_print_scan_summary', lambda *a: None)
    monkeypatch.setenv(VIEWER_JOB_ID_ENV, JOB)
    monkeypatch.setattr(sys, 'argv', ['facet.py', str(photo), '--db', str(db)])
    return db, observations


def test_job_identity_and_completion_persist_only_after_the_full_tail(pipeline):
    db, observed = pipeline
    facet.main()
    assert observed == [('completed', 'running', 'bursts')]
    with sqlite3.connect(db) as conn:
        row = conn.execute('SELECT viewer_job_id,status,job_status,job_phase,job_finished_at FROM scan_runs').fetchone()
    assert row[:4] == (JOB, 'completed', 'completed', 'done')
    assert row[4] is not None
    with sqlite3.connect(db) as conn:
        plan = conn.execute('EXPLAIN QUERY PLAN SELECT id FROM scan_runs WHERE viewer_job_id=?', (JOB,)).fetchall()
    assert any('idx_scan_runs_viewer_job' in item[3] for item in plan)


def test_watch_scan_defers_an_unsettled_file_in_the_same_directory(pipeline, tmp_path, monkeypatch):
    from processing.watcher import WATCH_DEFERRED_PATHS_ENV

    db, _ = pipeline
    incoming = tmp_path / 'incoming.jpg'
    incoming.write_bytes(b'partial fixture')
    manifest = tmp_path / 'deferred.json'
    manifest.write_text(json.dumps([str(incoming)]), encoding='utf-8')
    monkeypatch.setenv(WATCH_DEFERRED_PATHS_ENV, str(manifest))
    monkeypatch.setattr(sys, 'argv', ['facet.py', str(tmp_path), '--db', str(db)])
    facet.main()  # The pipeline fixture asserts that only one.jpg reaches scoring.
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT total_files, job_status FROM scan_runs').fetchone() == (1, 'completed')


def test_a_watch_scan_looks_only_into_the_changed_folders_and_records_the_watched_ones(pipeline, tmp_path, monkeypatch):
    from processing.watcher import WATCH_FOLDERS_ENV

    db, _ = pipeline
    elsewhere = tmp_path / 'elsewhere' / 'new.jpg'
    elsewhere.parent.mkdir()
    elsewhere.write_bytes(b'fixture')
    manifest = tmp_path / 'folders.json'
    manifest.write_text(json.dumps([str(tmp_path), str(tmp_path / 'deleted')]), encoding='utf-8')
    monkeypatch.setenv(WATCH_FOLDERS_ENV, str(manifest))
    monkeypatch.setattr(sys, 'argv', ['facet.py', str(tmp_path), '--db', str(db)])
    facet.main()  # The pipeline fixture asserts that only one.jpg reaches scoring.
    with sqlite3.connect(db) as conn:
        total, status, args = conn.execute('SELECT total_files, job_status, args_json FROM scan_runs').fetchone()
    assert (total, status) == (1, 'completed')
    assert json.loads(args)['directories'] == [str(tmp_path)]


def test_a_watch_scan_reports_what_it_could_not_read_and_skips_a_waiting_link_to_itself(
        pipeline, tmp_path, monkeypatch):
    from processing.watcher import WATCH_DEFERRED_PATHS_ENV, WATCH_UNREAD_ENV

    db, _ = pipeline
    gone, report, manifest = tmp_path / 'gone', tmp_path / 'unread.json', tmp_path / 'deferred.json'
    manifest.write_text(json.dumps([str(tmp_path / 'loop.jpg')]), encoding='utf-8')
    monkeypatch.setenv(WATCH_DEFERRED_PATHS_ENV, str(manifest))
    monkeypatch.setenv(WATCH_UNREAD_ENV, str(report))
    resolve = Path.resolve

    def before_python_3_13(self, *args, **kwargs):
        if self.name == 'loop.jpg':
            raise RuntimeError('Symlink loop')
        return resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, 'resolve', before_python_3_13)
    monkeypatch.setattr(sys, 'argv', ['facet.py', str(tmp_path), str(gone), '--db', str(db)])
    facet.main()
    assert json.loads(report.read_text(encoding='utf-8')) == [str(gone)]


def test_pipeline_records_scoring_and_each_post_scan_duration(pipeline, monkeypatch):
    from processing.stage_timing import PhaseLedger
    from processing.multi_pass import ChunkedMultiPassProcessor

    now = [0.0]
    ledger = PhaseLedger(clock=lambda: now[0], elapsed_before=2.0)
    monkeypatch.setattr(PhaseLedger, 'for_process', classmethod(lambda cls: ledger))

    def advance(seconds, result=None):
        now[0] += seconds
        return result

    class TimedProcessor(ChunkedMultiPassProcessor):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.progress = kwargs['on_progress']

        def process_directory(self, paths):
            super().process_directory(paths)
            advance(5)
            self.progress(0, len(paths))
            advance(5)
            self.progress(len(paths), len(paths))

    monkeypatch.setattr('processing.multi_pass.ChunkedMultiPassProcessor', TimedProcessor)
    monkeypatch.setattr('processing.scorer.process_bursts', lambda *a: advance(4))
    monkeypatch.setattr(facet, 'detect_all_sequences', lambda *a, **k: advance(3))
    monkeypatch.setattr('tag_existing.tagging_enabled', lambda *a: True)
    monkeypatch.setattr('tag_existing.count_untagged', lambda *a: advance(2, 0))
    monkeypatch.setattr(ScoringConfig, 'get_narrative_moments_config', lambda self: {'enabled': True})
    monkeypatch.setattr(ScoringConfig, 'get_junk_sweep_config', lambda self: {'enabled': True})
    monkeypatch.setattr(facet, 'run_moment_detection', lambda *a, **k: advance(7, {}))
    monkeypatch.setattr(facet, 'run_junk_detection', lambda *a, **k: advance(8, {}))
    monkeypatch.setattr('db.vec.populate_vec_table', lambda *a: advance(6))
    facet.main()
    assert ledger.durations == {'scoring': 10, 'finalize': 0, 'bursts': 4, 'sequences': 3,
                                'tagging': 2, 'moments': 7, 'junk': 8, 'summary': 0, 'vec': 6}
    assert ledger.parts() == {'wall': 42, 'startup': 2, 'scoring': 10, 'post_scan': 30, 'other': 0}


def test_tail_failure_does_not_relabel_scoring_as_failed_or_pipeline_as_complete(pipeline, monkeypatch):
    db, _ = pipeline
    def fail(*args):
        raise RuntimeError('Finalization failed')
    monkeypatch.setattr('processing.scorer.process_bursts', fail)
    with pytest.raises(RuntimeError, match='Finalization failed'):
        facet.main()
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT status,job_status,job_phase FROM scan_runs').fetchone() == ('completed', 'failed', 'bursts')


def test_scoring_interruption_records_both_lifetimes_and_skips_tail(pipeline, monkeypatch):
    db, observed = pipeline
    class Interrupted:
        def __init__(self, *args, **kwargs):
            pass
        def process_directory(self, paths):
            raise KeyboardInterrupt()
    monkeypatch.setattr('processing.multi_pass.ChunkedMultiPassProcessor', Interrupted)
    with pytest.raises(SystemExit) as exit_info:
        facet.main()
    assert exit_info.value.code == facet.INTERRUPTED_EXIT_CODE
    assert not observed
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT status,job_status,job_phase FROM scan_runs').fetchone() == ('interrupted', 'interrupted', 'scoring')


def job_client(db, monkeypatch):
    @contextmanager
    def read_db():
        conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
    monkeypatch.setattr(scan, 'get_db', read_db)
    monkeypatch.setitem(scan.VIEWER_CONFIG, 'features', {'show_scan_button': True})
    app = create_app()
    app.dependency_overrides[require_scan_access] = lambda: CurrentUser(user_id='root', role='superadmin', edition_authenticated=True)
    return TestClient(app)


def test_fresh_viewer_reads_exact_durable_job_without_assuming_process_liveness(pipeline, monkeypatch):
    db, _ = pipeline
    facet.main()
    # The scanner's committed WAL can checkpoint on a later connection close;
    # settle that before comparing the read-only handler's physical DB bytes.
    with closing(sqlite3.connect(db)) as conn:
        conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
    before = db.read_bytes()
    client = job_client(db, monkeypatch)
    response = client.get('/api/scan/jobs/' + JOB)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['job_id'] == JOB and body['liveness'] == 'not_checked'
    assert body['recorded']['job_status'] == 'completed'
    assert body['recorded']['job_phase'] == 'done'
    assert str(db.parent) not in response.text and 'args_json' not in response.text
    assert db.read_bytes() == before
    assert client.get('/api/scan/jobs/' + 'b' * 32).status_code == 404
    assert client.get('/api/scan/jobs/not-a-job').status_code == 422
    monkeypatch.setitem(scan.VIEWER_CONFIG, 'features', {'show_scan_button': False})
    assert client.get('/api/scan/jobs/' + JOB).status_code == 403


def test_ambiguous_job_identity_never_selects_a_newer_run(pipeline, monkeypatch):
    db, _ = pipeline
    facet.main()
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO scan_runs(viewer_job_id,status) VALUES (?,'failed')", (JOB,))
    response = job_client(db, monkeypatch).get('/api/scan/jobs/' + JOB)
    assert response.status_code == 409


def test_partial_job_schema_read_is_unavailable_and_never_migrates(pipeline, monkeypatch):
    db, _ = pipeline
    with sqlite3.connect(db) as conn:
        conn.execute('ALTER TABLE scan_runs RENAME COLUMN job_status TO unavailable_job_status')
    conn.close()
    before = db.read_bytes()
    assert job_client(db, monkeypatch).get('/api/scan/jobs/' + JOB).status_code == 503
    assert db.read_bytes() == before


def test_new_process_reads_job_without_the_original_viewer_memory(pipeline, tmp_path):
    db, _ = pipeline
    facet.main()
    config = tmp_path / 'viewer.json'
    config.write_text('{}', encoding='utf-8')
    script = '''
import json, sys
from fastapi.testclient import TestClient
from api import create_app
from api.auth import CurrentUser, require_scan_access
from api.routers import scan
scan.VIEWER_CONFIG['features'] = {'show_scan_button': True}
app = create_app()
app.dependency_overrides[require_scan_access] = lambda: CurrentUser(user_id='root',role='superadmin',edition_authenticated=True)
response = TestClient(app).get('/api/scan/jobs/' + sys.argv[1])
print(json.dumps({'status':response.status_code, 'body':response.json()}))
'''
    env = dict(os.environ, DB_PATH=str(db), FACET_CONFIG=str(config))
    child = subprocess.run([sys.executable, '-c', script, JOB], env=env, capture_output=True, encoding='utf-8', timeout=20, check=True)
    result = json.loads(child.stdout.splitlines()[-1])
    assert result['status'] == 200
    assert result['body']['job_id'] == JOB
    assert result['body']['recorded']['job_status'] == 'completed'
    assert result['body']['liveness'] == 'not_checked'


def test_explicit_schema_upgrade_preserves_old_scoring_records_without_inventing_job_outcomes(tmp_path, monkeypatch):
    db = tmp_path / 'old.db'
    with sqlite3.connect(db) as conn:
        conn.executescript(RELEASED_SCAN_SCHEMA)
        conn.execute("INSERT INTO scan_runs(status,args_json,processed_files) VALUES ('completed','{}',7)")
    conn.close()
    before = db.read_bytes()
    client = job_client(db, monkeypatch)
    history = client.get('/api/scan/runs')
    assert history.status_code == 200, history.text
    assert history.json()['runs'][0]['processed_files'] == 7
    assert history.json()['runs'][0]['job_status'] is None
    assert client.get('/api/scan/jobs/' + JOB).status_code == 503
    assert db.read_bytes() == before
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT status,processed_files,viewer_job_id,job_status,job_phase,job_finished_at FROM scan_runs').fetchone() == ('completed', 7, None, None, None, None)


def test_invalid_job_environment_refuses_before_scorer_initialization(pipeline, monkeypatch):
    db, _ = pipeline
    monkeypatch.setenv(VIEWER_JOB_ID_ENV, 'not-a-job')
    def forbidden(*args, **kwargs):
        pytest.fail('Scorer initialized with malformed job identity')
    monkeypatch.setattr('processing.scorer.Facet', forbidden)
    with pytest.raises(ValueError, match='Invalid viewer scan job identity'):
        facet.main()
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT COUNT(*) FROM scan_runs').fetchone()[0] == 0


# --- A scan that stopped after its photos were saved: the next one finishes the library-wide steps. ---

LIBRARY_STEPS = ['bursts', 'sequences', 'tagging', 'moments', 'junk', 'vec']


@pytest.fixture
def library(pipeline, tmp_path, monkeypatch):
    """The stubbed pipeline over a folder whose saved photos are real rows, so a rescan finds them.

    ``steps`` lists the library-wide steps the last scan started, ``stop[step]`` is raised by that
    step (``scoring`` included) and ``saves`` limits how many photos scoring stores before that.
    ``damaged.jpg`` never gets stored, so every scan finds it new; ``metrics`` adds to the processor's.
    ``scored`` names the photos the last scan stored.
    """
    db, _ = pipeline
    folder = tmp_path / 'library'
    folder.mkdir()
    lib = SimpleNamespace(db=db, folder=folder, steps=[], stop={}, saves=None, metrics={}, scored=[])

    def add(*names):
        for name in names:
            (folder / name).write_bytes(b'fixture')

    def step(name, result=None):
        def run(*args, **kwargs):
            lib.steps.append(name)
            if name in lib.stop:
                raise lib.stop[name]
            return result
        return run

    def sql(statement, rows=((),)):
        with closing(sqlite3.connect(db)) as conn:
            conn.executemany(statement, rows)
            conn.commit()

    def save(scorer, paths, on_conflict):
        saved = [p for p in sorted(paths)[:lib.saves] if os.path.basename(p) != 'damaged.jpg']
        sql("INSERT INTO photos (path, filename, config_version, scanned_at) VALUES (?, ?, ?, datetime('now')) "
            f"ON CONFLICT(path) DO {on_conflict}",
            [(os.path.realpath(p), os.path.basename(p), scorer.config.version_hash) for p in saved])
        lib.scored = [os.path.basename(p) for p in saved]
        if 'scoring' in lib.stop:
            raise lib.stop['scoring']
        return len(saved)

    class Processor:
        def __init__(self, scorer, *args, **kwargs):
            self.scorer = scorer
            self.metrics = {'photos_saved': 0, **lib.metrics}

        def process_directory(self, paths):
            self.metrics['photos_saved'] += save(self.scorer, paths, 'UPDATE SET scanned_at = excluded.scanned_at')

    def single_pass(paths, name, scorer, model_manager):
        return save(scorer, paths, 'NOTHING')  # Like the real one: a row that exists keeps its scanned_at.

    def scan(*args, paths=(folder,)):
        lib.steps.clear()
        lib.scored = []
        monkeypatch.setattr(sys, 'argv', ['facet.py', *map(str, paths), '--db', str(db), *args])
        facet.main()

    def stopped_scan(step, error=KeyboardInterrupt, *args, killed=False, **kwargs):
        """A scan that ends in ``step``; ``killed`` leaves the row a dead process leaves."""
        lib.stop = {step: error()}
        with monkeypatch.context() as patch, pytest.raises(BaseException) as raised:
            if killed:
                patch.setattr(ScanJobLifecycle, 'finish', lambda self, status: True)
            scan(*args, **kwargs)
        lib.stop = {}
        return raised.value

    def exit_code(*args, **kwargs):
        with pytest.raises(SystemExit) as raised:
            scan(*args, **kwargs)
        return raised.value.code

    def runs(columns='mode,total_files,status,job_status,job_phase'):
        with closing(sqlite3.connect(db)) as conn:
            return conn.execute(f'SELECT {columns} FROM scan_runs ORDER BY id').fetchall()

    monkeypatch.setattr('processing.multi_pass.ChunkedMultiPassProcessor', Processor)
    monkeypatch.setattr('processing.multi_pass.run_single_pass', single_pass)
    monkeypatch.setattr('processing.scorer.process_bursts', step('bursts'))
    monkeypatch.setattr(facet, 'detect_all_sequences', step('sequences'))
    monkeypatch.setattr('tag_existing.tagging_enabled', lambda *a: True)
    monkeypatch.setattr('tag_existing.count_untagged', step('tagging', 0))
    monkeypatch.setattr(ScoringConfig, 'get_narrative_moments_config', lambda self: {'enabled': True})
    monkeypatch.setattr(ScoringConfig, 'get_junk_sweep_config', lambda self: {'enabled': True})
    monkeypatch.setattr(facet, 'run_moment_detection', step('moments', {}))
    monkeypatch.setattr(facet, 'run_junk_detection', step('junk', {}))
    monkeypatch.setattr('db.vec.populate_vec_table', step('vec'))
    add('a.jpg', 'b.jpg')
    lib.sql = sql
    lib.add, lib.scan, lib.stopped_scan, lib.exit_code, lib.runs = add, scan, stopped_scan, exit_code, runs
    return lib


FINISHED = ('post-scan', 0, 'completed', 'completed', 'done')
SAVED_NOTHING = ('multi-pass', 1, 'failed', 'failed', 'scoring')
FORCE_SINCE = ('--force-since', '2020-01-01')
RETRY_PLAN = ('--retry-plan', 'plan.json', '--retry-plan-sha256', '0' * 64)


def captured_retry(monkeypatch, *photos):
    """Let RETRY_PLAN stand for a plan of these photos, as captured from run 1."""
    files = [{'path': os.path.realpath(photo), 'recorded_path': str(photo), 'omission': None} for photo in photos]
    monkeypatch.setattr('processing.scan_retry.read_retry_manifest',
                        lambda *a: {'run_id': 1, 'finalization': 'skip_library_passes', 'files': files})


def scanned_before(library):
    """Both photos were scored by a completed scan long ago, and are recorded as failures of it."""
    library.scan()
    library.sql("UPDATE photos SET scanned_at = '2001-01-01 00:00:00'")
    library.sql('INSERT INTO scan_failures (scan_run_id, path) SELECT 1, path FROM photos')


@pytest.mark.parametrize('killed', [False, True], ids=['recorded', 'killed'])
@pytest.mark.parametrize('step, error', [
    ('scoring', KeyboardInterrupt), ('bursts', KeyboardInterrupt), ('tagging', RuntimeError)])
def test_a_rescan_without_new_files_finishes_the_steps_a_stopped_scan_left(library, caplog, step, error, killed):
    library.stopped_scan(step, error, killed=killed)
    assert library.runs()[0][3:] == ('running' if killed else 'failed' if error is RuntimeError else 'interrupted', step)

    with caplog.at_level('INFO', logger='facet'):
        library.scan()
    assert library.steps == LIBRARY_STEPS
    assert len([r for r in caplog.messages if 'running them now' in r and 'Scan run #1' in r]) == 1
    assert library.runs()[1:] == [FINISHED]

    library.scan()  # Done once is done: no steps, no record.
    assert library.steps == []
    assert len(library.runs()) == 2


def test_the_finishing_run_holds_the_library_lock_and_reports_like_a_scan(library, monkeypatch, capsys):
    library.stopped_scan('bursts')
    holders = []
    monkeypatch.setattr('processing.scorer.process_bursts',
                        lambda *a: holders.append(facet.library_job_holder(str(library.db))))
    monkeypatch.setenv(VIEWER_JOB_ID_ENV, 'b' * 32)
    capsys.readouterr()
    library.scan()
    assert [h['kind'] for h in holders] == [facet.LIBRARY_JOB_SCAN]
    events = [e for e in map(parse_progress_line, capsys.readouterr().out.splitlines()) if e]
    assert [e['phase'] for e in events] == ['gather', *LIBRARY_STEPS, 'done']
    assert events[-1]['saved'] == 0
    assert library.runs('viewer_job_id')[-1] == ('b' * 32,)


def test_the_scorer_is_built_once_and_only_for_a_scan_that_needs_it(library, monkeypatch):
    from processing import scorer
    built, stand_in = [], scorer.Facet

    def build(**kwargs):
        built.append(kwargs['config'])
        return stand_in(**kwargs)
    monkeypatch.setattr(scorer, 'Facet', build)
    monkeypatch.setattr('plugins.init_global_plugin_manager', lambda config: built.append(config))

    def needs_it(scan, *args, **kwargs):
        built.clear()
        scan(*args, **kwargs)
        if built:  # Once, then the plugins with the same settings.
            config, plugin_settings = built
            assert plugin_settings is config.config
        return bool(built)

    assert needs_it(library.scan)
    assert not needs_it(library.scan)
    library.add('damaged.jpg')
    library.stopped_scan('bursts', KeyboardInterrupt, '--force')
    assert needs_it(library.exit_code)  # Nothing saved, then the steps the stopped scan left.
    assert library.steps == LIBRARY_STEPS
    (library.folder / 'damaged.jpg').unlink()
    library.stopped_scan('bursts', KeyboardInterrupt, '--force')
    assert not needs_it(library.scan, '--ai-edit')
    assert needs_it(library.scan)  # No new file, but steps to finish.
    assert library.steps == LIBRARY_STEPS


def test_a_scorer_that_fails_to_load_is_no_attempt_at_the_steps(library, monkeypatch):
    library.stopped_scan('bursts')

    def broken(**kwargs):
        raise RuntimeError('no such model')
    with monkeypatch.context() as patch, pytest.raises(RuntimeError, match='no such model'):
        patch.setattr('processing.scorer.Facet', broken)
        library.scan()
    assert len(library.runs()) == 1
    library.scan()
    assert library.steps == LIBRARY_STEPS
    assert library.runs()[1:] == [FINISHED]


def test_photos_left_unscored_make_the_rescan_a_normal_scan(library):
    library.saves = 1
    library.stopped_scan('scoring')
    library.saves = None
    library.scan()
    assert library.steps == LIBRARY_STEPS
    assert library.runs()[1:] == [('multi-pass', 1, 'completed', 'completed', 'done')]


def test_a_completed_scan_leaves_nothing_to_finish(library):
    library.scan()
    library.scan()
    assert library.steps == []
    assert len(library.runs()) == 1


def test_a_later_completed_scan_settles_an_unfinished_one(library):
    library.stopped_scan('bursts')
    library.add('c.jpg')
    library.scan()
    assert library.steps == LIBRARY_STEPS
    library.scan()
    assert library.steps == []


def test_a_run_from_before_the_job_fields_starts_nothing_after_an_upgrade(library):
    library.stopped_scan('scoring')
    library.sql('UPDATE scan_runs SET job_status = NULL, job_phase = NULL, job_finished_at = NULL')
    library.scan()
    assert library.steps == []
    assert len(library.runs()) == 1


@pytest.mark.parametrize('earlier_stop', [False, True])
def test_a_scan_that_saved_nothing_neither_owes_the_steps_nor_hides_an_earlier_one(library, caplog, earlier_stop):
    if earlier_stop:
        library.stopped_scan('bursts')
        # datetime('now') has whole seconds: keep the first scan's photos older than the second.
        library.sql("UPDATE photos SET scanned_at = datetime('now', '-1 minute')")
    else:
        for photo in library.folder.iterdir():
            photo.unlink()
    library.add('broken.jpg')
    library.saves = 0
    library.stopped_scan('scoring')
    (library.folder / 'broken.jpg').unlink()
    with caplog.at_level('INFO', logger='facet'):
        library.scan()
    assert library.steps == (LIBRARY_STEPS if earlier_stop else [])
    assert [m[:12] for m in caplog.messages if 'running them now' in m] == ['Scan run #1 '] * earlier_stop


def test_a_scan_that_saved_nothing_after_a_completed_one_owes_no_steps(library):
    library.scan()
    library.sql("UPDATE photos SET scanned_at = datetime('now', '-1 minute')")
    library.add('broken.jpg')
    library.saves = 0
    library.stopped_scan('scoring')
    (library.folder / 'broken.jpg').unlink()
    library.scan()
    assert library.steps == []


@pytest.mark.parametrize('args', [
    ('--force',), FORCE_SINCE, ('--pass', 'faces', '--force'), ('--pass', 'faces', *FORCE_SINCE),
    ('--pass', 'faces', '--retry-failed')], ids=' '.join)
def test_a_stopped_rescore_of_known_photos_leaves_the_steps_to_do(library, args):
    """A --pass keeps ``scanned_at`` of a photo that has a row, so nothing shows what it saved."""
    scanned_before(library)
    library.stopped_scan('scoring', KeyboardInterrupt, *args)
    assert library.scored == ['a.jpg', 'b.jpg'] or library.scored == ['b.jpg', 'a.jpg']
    library.scan()
    assert library.steps == LIBRARY_STEPS
    assert library.runs()[-1] == FINISHED


@pytest.mark.parametrize('kind', ['dry-run', 'ai-edit', 'retry-plan'])
def test_runs_that_skip_the_library_steps_do_not_finish_them(library, monkeypatch, kind):
    library.stopped_scan('bursts')
    if kind == 'retry-plan':
        captured_retry(monkeypatch)
        library.scan(*RETRY_PLAN, paths=())
    else:
        library.scan(f'--{kind}')
    assert library.steps == []
    assert len(library.runs()) == 1
    library.scan()
    assert library.steps == LIBRARY_STEPS


def test_an_ai_edit_import_neither_owes_nor_settles_the_library_steps(library):
    library.scan()
    library.add('edit.jpg')
    library.stopped_scan('scoring', KeyboardInterrupt, '--ai-edit', paths=[library.folder / 'edit.jpg'])
    library.scan()
    assert library.steps == []

    library.add('c.jpg')
    library.stopped_scan('bursts')
    library.add('edit2.jpg')
    library.scan('--ai-edit', paths=[library.folder / 'edit2.jpg'])
    assert library.runs()[-1][3:] == ('completed', 'done')
    library.scan()
    assert library.steps == LIBRARY_STEPS


def test_dead_roots_still_exit_non_zero_with_steps_left(library, tmp_path):
    library.stopped_scan('bursts')
    with pytest.raises(SystemExit) as raised:
        library.scan(paths=[tmp_path / 'unmounted'])
    assert raised.value.code == SCAN_DID_NOT_RUN_EXIT_CODE
    assert library.steps == []


@pytest.mark.parametrize('args', [(), ('--dry-run',)], ids=['scan', 'dry-run'])
@pytest.mark.parametrize('good_root', [False, True], ids=['alone', 'beside a good root'])
def test_an_unreachable_share_never_ends_a_scan_in_a_traceback(library, monkeypatch, tmp_path, args, good_root):
    library.stopped_scan('bursts')
    share, realpath = str(tmp_path / 'share'), os.path.realpath

    def unreachable(path, *rest, **options):
        if os.fspath(path) == share:  # WinError 64 is not one of those realpath() works around.
            raise OSError(errno.EINVAL, 'The specified network name is no longer available', share, 64)
        return realpath(path, *rest, **options)
    monkeypatch.setattr(os.path, 'realpath', unreachable)

    if good_root:
        library.scan(*args, paths=[library.folder, share])
        assert library.steps == ([] if args else LIBRARY_STEPS)
        if not args:
            recorded = json.loads(library.runs('args_json')[-1][0])
            assert recorded['directories'] == [realpath(library.folder), share]
    else:
        assert library.exit_code(*args, paths=[share]) == SCAN_DID_NOT_RUN_EXIT_CODE == 5
        assert library.steps == []
        assert len(library.runs()) == 1


@pytest.mark.parametrize('killed', [False, True], ids=['failed', 'killed'])
def test_a_step_that_keeps_failing_is_tried_once_then_reported(library, monkeypatch, caplog, killed):
    library.stopped_scan('bursts', RuntimeError)
    assert isinstance(library.stopped_scan('bursts', RuntimeError, killed=killed), RuntimeError)
    assert library.steps == ['bursts']
    assert library.runs()[1:] == [('post-scan', 0, 'completed', 'running' if killed else 'failed', 'bursts')]

    with monkeypatch.context() as patch, caplog.at_level('WARNING', logger='facet'):
        patch.setattr('processing.scorer.Facet', lambda **kwargs: pytest.fail('the scorer was built'))
        library.scan()
    assert library.steps == []
    assert len(library.runs()) == 2
    assert "stopped in 'bursts'" in caplog.text and 'run this once: facet.py <folders> --resume' in caplog.text

    library.scan('--resume')
    assert library.steps == LIBRARY_STEPS
    assert library.runs()[2:] == [FINISHED]


def test_a_finishing_run_stopped_with_ctrl_c_is_tried_again(library):
    library.stopped_scan('bursts')
    library.stopped_scan('tagging')
    library.scan()
    assert library.steps == LIBRARY_STEPS


@pytest.mark.parametrize('args, again, promise', [
    ((), (), 'Scan again: it scores the photos that are left'),
    (('--resume',), (), 'Scan again: it scores the photos that are left'),
    (('--pass', 'faces'), (), 'Scan again: it scores the photos that are left'),
    (('--force',), ('--force', '--resume'), 'Scan again with --force --resume: it scores the photos that are left'),
    (('--force', '--resume'), ('--force', '--resume'),
     'Scan again with --force --resume: it skips only the photos scored by this run, not those scored before it'),
    (FORCE_SINCE, FORCE_SINCE, 'Scan again with the same options: it takes the photos never scanned or last scanned before the --force-since date'),
    (('--retry-failed',), ('--retry-failed', 'all'),
     'Scan again with --retry-failed all: it tries every recorded failure again'),
    (('--ai-edit',), None, None),
    (RETRY_PLAN, None, None),
], ids=lambda value: ' '.join(value) or 'plain' if isinstance(value, tuple) else '')
def test_the_scan_the_interrupt_message_names_does_what_it_promises(library, monkeypatch, caplog, args, again, promise):
    if {'--force', '--force-since', '--retry-failed'} & set(args):
        scanned_before(library)
    paths = [library.folder]
    if args == RETRY_PLAN:
        captured_retry(monkeypatch, *library.folder.iterdir())
        paths = ()
    library.saves = 1
    if args == ('--force', '--resume'):  # The run it resumes scored the other photo, a minute before.
        library.stopped_scan('scoring', KeyboardInterrupt, '--force')
        library.sql("UPDATE photos SET scanned_at = datetime(scanned_at, '-1 minute')")
        library.sql("UPDATE scan_runs SET started_at = datetime(started_at, '-1 minute')")
        caplog.clear()
    with caplog.at_level('INFO', logger='facet'):
        library.stopped_scan('scoring', KeyboardInterrupt, *args, paths=paths)
    line, = [m for m in caplog.messages if m.startswith('Interrupted')]
    if promise is None:
        assert line == 'Interrupted: photos already saved are kept.'
        return
    assert line.endswith(f'did not run. {promise}, then runs these steps.')

    first = set(library.scored)
    assert len(first) == 1
    library.saves = None
    library.scan(*again)
    both = {'a.jpg', 'b.jpg'}
    assert set(library.scored) == (both if promise.endswith('again') else both - first)
    assert library.steps == LIBRARY_STEPS


@pytest.mark.parametrize('options, promise', [
    (('--force',), 'the pass starts from the beginning'),
    (('--force', '--resume'), 'the pass skips only the photos this run added to the library'),
    (FORCE_SINCE, 'it takes the photos never scanned or last scanned before the --force-since date'),
    (('--force', '--resume', *FORCE_SINCE), 'it takes the photos never scanned or last scanned before the --force-since date'),
], ids=lambda value: ' '.join(value) if isinstance(value, tuple) else '')
def test_a_stopped_pass_over_old_and_new_photos_does_what_its_message_says(library, caplog, options, promise):
    scanned_before(library)
    library.add('c.jpg', 'd.jpg')
    library.saves = 3  # The two photos the library has already, and a new one.
    options = ('--pass', 'faces', *options)
    with caplog.at_level('INFO', logger='facet'):
        library.stopped_scan('scoring', KeyboardInterrupt, *options)
    line, = [m for m in caplog.messages if m.startswith('Interrupted')]
    assert library.scored == ['a.jpg', 'b.jpg', 'c.jpg']

    library.saves = None
    library.scan(*options)
    # Only a pass that starts over does the new photo again.
    assert library.scored == ['a.jpg', 'b.jpg', *['c.jpg'] * ('from the beginning' in line), 'd.jpg']
    assert line.endswith(f'did not run. Scan again with the same options: {promise}, then runs these steps.')
    assert library.steps == LIBRARY_STEPS


# --- The same when the only files left are photos that fail on every scan: each of those scans exits 4. ---

@pytest.mark.parametrize('step', ['scoring', 'bursts'])
def test_a_scan_that_saves_nothing_finishes_the_steps_too_and_still_exits_4(library, monkeypatch, caplog, capsys, step):
    library.add('damaged.jpg')
    library.stopped_scan(step)
    monkeypatch.setenv(VIEWER_JOB_ID_ENV, 'b' * 32)
    capsys.readouterr()
    with caplog.at_level('INFO', logger='facet'):
        assert library.exit_code() == SAVED_NOTHING_EXIT_CODE == 4
    assert library.steps == LIBRARY_STEPS
    assert library.runs()[1:] == [SAVED_NOTHING, FINISHED]
    # A job id on two rows would make the viewer's lookup ambiguous.
    assert library.runs('viewer_job_id')[1:] == [('b' * 32,), (None,)]
    order = [m for m in caplog.messages if 'saved 0 of 1' in m or 'running them now' in m]
    assert ['saved 0' in m for m in order] == [True, False]
    events = [e for e in map(parse_progress_line, capsys.readouterr().out.splitlines()) if e]
    assert events[-1]['phase'] == 'done' and 'saved' not in events[-1]  # The viewer would say "no new photos".

    assert library.exit_code() == SAVED_NOTHING_EXIT_CODE
    assert library.steps == []
    assert library.runs()[3:] == [SAVED_NOTHING]


@pytest.mark.parametrize('damaged', [False, True], ids=['no new files', 'saved nothing'])
def test_finished_steps_whose_outcome_cannot_be_stored_exit_1(library, monkeypatch, caplog, damaged):
    if damaged:
        library.add('damaged.jpg')
    library.stopped_scan('bursts')
    with monkeypatch.context() as patch:
        patch.setattr(ScanRun, 'finish_job', lambda run, status: False)
        assert library.exit_code() == ERROR_EXIT_CODE == 1
    assert library.steps == LIBRARY_STEPS
    assert 'Scan job outcome could not be reliably recorded' in caplog.text
    assert library.runs()[-1] == ('post-scan', 0, 'completed', 'running', 'done')


def test_a_scan_that_saves_nothing_after_a_completed_one_only_exits_4(library, caplog):
    library.add('damaged.jpg')
    library.scan()
    # A photo newer than the start of the next run must not make that run its own unfinished one.
    library.sql("UPDATE photos SET scanned_at = datetime('now', '+1 minute')")
    caplog.clear()
    with caplog.at_level('INFO'):
        assert library.exit_code() == SAVED_NOTHING_EXIT_CODE
    assert library.steps == []
    assert library.runs()[1:] == [SAVED_NOTHING]
    assert [m for m in caplog.messages if m.startswith(('Post-scan', 'Process wall'))] == []


def test_a_failing_step_is_tried_once_when_only_damaged_photos_are_left(library, caplog):
    library.add('damaged.jpg')
    library.stopped_scan('bursts', RuntimeError)
    assert isinstance(library.stopped_scan('bursts', RuntimeError), RuntimeError)  # Exit code 1, not 4.
    assert library.runs()[1:] == [SAVED_NOTHING, ('post-scan', 0, 'completed', 'failed', 'bursts')]
    # Timestamps have whole seconds: no later scan may pass for the one that saved the photos.
    library.sql("UPDATE photos SET scanned_at = datetime('now', '-1 minute')")

    with caplog.at_level('WARNING', logger='facet'):
        assert library.exit_code() == SAVED_NOTHING_EXIT_CODE
    assert library.steps == []
    assert "stopped in 'bursts'" in caplog.text and '--resume' in caplog.text

    assert library.exit_code('--resume') == SAVED_NOTHING_EXIT_CODE
    assert library.steps == LIBRARY_STEPS
    assert library.runs()[3:] == [SAVED_NOTHING, SAVED_NOTHING, FINISHED]


def test_ctrl_c_in_the_steps_of_a_scan_that_saved_nothing_is_tried_again(library):
    library.add('damaged.jpg')
    library.stopped_scan('bursts')
    assert isinstance(library.stopped_scan('tagging'), KeyboardInterrupt)
    assert library.runs()[1:] == [SAVED_NOTHING, ('post-scan', 0, 'completed', 'interrupted', 'tagging')]
    assert library.exit_code() == SAVED_NOTHING_EXIT_CODE
    assert library.steps == LIBRARY_STEPS


def test_an_ai_edit_import_that_saves_nothing_does_not_finish_the_steps(library):
    library.stopped_scan('bursts')
    library.add('damaged.jpg')
    assert library.exit_code('--ai-edit', paths=[library.folder / 'damaged.jpg']) == SAVED_NOTHING_EXIT_CODE
    assert library.steps == []
    assert library.runs()[1:] == [SAVED_NOTHING]


@pytest.mark.parametrize('cause', ['gpu thread died', 'records not stored'])
def test_a_scan_that_exits_1_does_not_finish_the_steps(library, monkeypatch, cause):
    library.add('damaged.jpg')
    library.stopped_scan('bursts')
    if cause == 'gpu thread died':
        library.metrics = {'gpu_thread_died': True, 'unprocessed_paths': [str(library.folder / 'damaged.jpg')]}
    else:
        monkeypatch.setattr(ScanRun, 'finish', lambda self, status='completed': False)
    assert library.exit_code() == ERROR_EXIT_CODE
    assert library.steps == []
    assert len(library.runs()) == 2
