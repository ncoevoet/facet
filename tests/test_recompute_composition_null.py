"""Which stored composition values the two rule-based commands may write.

``--recompute-composition-cpu`` re-measures every photo on its stored thumbnail and stores NULL
for one with no subject box (a row whose thumbnail cannot be decoded is left alone).
``--backfill-composition``, the step ``--upgrade-db`` runs, only fills what no scan measured and
sets the 5.0 that old scans stored for a photo without a subject box to NULL.
"""

import io
import sys
from contextlib import contextmanager

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("torch")
pytest.importorskip("cv2")

from db import get_connection  # noqa: E402
from db.schema import init_database  # noqa: E402
from processing import scorer  # noqa: E402
from tests.conftest import insert_photo  # noqa: E402
from tests.test_composition_hoist import _structured_image  # noqa: E402
from tests.test_photo_tags_sync import _IMG, _result  # noqa: E402


def _jpeg(arr):
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, 'JPEG', quality=95)
    return buf.getvalue()


@pytest.fixture()
def library(tmp_path):
    from config.scoring_config import ScoringConfig
    from config_resolve import defaults_path
    from processing.scorer import Facet

    db = str(tmp_path / 'recompute.db')
    init_database(db)
    facet = Facet.__new__(Facet)   # bypass the heavy __init__; only db_path/config are used
    facet.db_path = db
    facet.config = ScoringConfig(defaults_path(), validate=False)
    thumbs = {
        '/lib/flat.jpg': _jpeg(np.full((160, 160, 3), 128, dtype=np.uint8)),
        '/lib/structured.jpg': _jpeg(_structured_image(3)),
        '/lib/corrupt.jpg': b'not a jpeg',
    }
    with get_connection(db, row_factory=False) as conn:
        for path, blob in thumbs.items():
            insert_photo(conn, {'path': path, 'filename': path.rsplit('/', 1)[-1], 'thumbnail': blob,
                                'power_point_score': 5.0, 'comp_score': 5.0, 'leading_lines_score': -1.0})
        conn.commit()
    return facet, db


def _power_point(db):
    with get_connection(db, row_factory=True) as conn:
        return {r['path']: r['power_point_score']
                for r in conn.execute("SELECT path, power_point_score FROM photos")}


def test_a_flat_thumbnail_goes_from_the_legacy_five_to_null(library):
    facet, db = library
    facet.recompute_composition_scores()
    assert _power_point(db)['/lib/flat.jpg'] is None


def test_a_structured_thumbnail_gets_a_measured_two_decimal_score(library):
    facet, db = library
    facet.recompute_composition_scores()
    value = _power_point(db)['/lib/structured.jpg']
    assert isinstance(value, float)
    assert value == round(value, 2)


def test_an_undecodable_thumbnail_keeps_its_stored_value(library):
    facet, db = library
    facet.recompute_composition_scores()
    assert _power_point(db)['/lib/corrupt.jpg'] == 5.0


def test_one_null_does_not_discard_the_other_rows_updates(library):
    """The old unguarded ``round(None, 2)`` raised before the single commit and lost every update."""
    facet, db = library
    facet.recompute_composition_scores()
    with get_connection(db, row_factory=True) as conn:
        rows = {r['path']: dict(r) for r in conn.execute(
            "SELECT path, comp_score, leading_lines_score FROM photos")}
    assert rows['/lib/flat.jpg']['comp_score'] == 7.0           # the no-box centre assumption
    assert rows['/lib/flat.jpg']['leading_lines_score'] >= 0    # rewritten from the -1.0 sentinel
    assert rows['/lib/structured.jpg']['leading_lines_score'] >= 0
    assert rows['/lib/corrupt.jpg']['leading_lines_score'] == -1.0


COMPOSITION = ('comp_score', 'power_point_score', 'leading_lines_score', 'composition_pattern')
STAMP = '2026-12-01T10:00:00Z'
FLAT, STRUCTURED = '/lib/flat.jpg', '/lib/structured.jpg'


def _run(monkeypatch, db, *flags):
    """The real command line, on the shipped config."""
    import facet as cli
    from config_resolve import defaults_path

    monkeypatch.setattr(sys, 'argv', ['facet.py', *flags, '--db', db, '--config', defaults_path()])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert not stop.value.code


def _set(db, path, values, date_added=STAMP):
    with get_connection(db) as conn:
        insert_photo(conn, {'path': path, 'filename': 'a.jpg', **dict(zip(COMPOSITION, values)),
                            'date_added': date_added})
        conn.commit()


def _get(db, path):
    with get_connection(db) as conn:
        return tuple(conn.execute(f"SELECT {', '.join(COMPOSITION)} FROM photos WHERE path = ?", (path,)).fetchone())


@pytest.fixture()
def measured(library):
    """What the explicit command measures on the structured thumbnail.

    Not through the command line: it holds the library lock until its process ends.
    """
    facet, db = library
    _set(db, STRUCTURED, (None, None, None, None))
    facet.recompute_composition_scores()
    comp, power_point, lines, _ = _get(db, STRUCTURED)
    assert None not in (comp, power_point, lines)
    return comp, power_point, lines


@pytest.mark.parametrize('path', [FLAT, STRUCTURED])
@pytest.mark.parametrize('date_added', [None, STAMP])
@pytest.mark.parametrize('values', [
    (3.21, 1.23, 0.12, 'left_right'),   # SAMP-Net
    (3.21, 1.23, 0.12, 'unknown'),
    (3.21, 1.23, 0.12, None),           # rule-based: commercial mode, or SAMP-Net not available
    (3.21, None, 0.0, 'left_right'),    # no subject box, no line: both are results
])
def test_the_backfill_keeps_every_measured_value(library, monkeypatch, path, date_added, values):
    _, db = library
    _set(db, path, values, date_added)
    _run(monkeypatch, db, '--backfill-composition')
    assert _get(db, path) == values


def test_the_backfill_fills_a_photo_that_was_never_measured(library, measured, monkeypatch):
    _, db = library
    _set(db, STRUCTURED, (None, None, None, None))
    _run(monkeypatch, db, '--backfill-composition')
    assert _get(db, STRUCTURED) == (*measured, None)


@pytest.mark.parametrize('stored,gap', [
    ((None, 1.23, 0.12, 'left_right'), 0),
    ((3.21, 1.23, None, 'left_right'), 2),
    ((None, None, 0.12, 'left_right'), 0),   # the NULL power points are a result: lines were measured
])
def test_the_backfill_fills_only_the_missing_value(library, measured, monkeypatch, stored, gap):
    _, db = library
    _set(db, STRUCTURED, stored)
    _run(monkeypatch, db, '--backfill-composition')
    assert _get(db, STRUCTURED) == (*stored[:gap], measured[gap], *stored[gap + 1:])


@pytest.fixture()
def statements(monkeypatch):
    """Every SQL statement the scorer module sends to the library."""
    sent = []

    @contextmanager
    def traced(path):
        with get_connection(path) as conn:
            conn.set_trace_callback(sent.append)
            yield conn
            conn.set_trace_callback(None)

    monkeypatch.setattr(scorer, 'get_connection', traced)
    return sent


@pytest.mark.parametrize('path', [FLAT, STRUCTURED, '/lib/corrupt.jpg'])
def test_the_backfill_clears_the_placeholder_of_an_old_scan_once(library, monkeypatch, caplog, statements, path):
    """NULL is what a rescan stores, even where the small thumbnail shows a subject box."""
    facet, db = library
    _set(db, path, (3.21, 5.0, 0.12, 'left_right'), date_added=None)
    for other in {FLAT, STRUCTURED, '/lib/corrupt.jpg'} - {path}:
        _set(db, other, (3.21, 1.23, 0.12, 'left_right'))
    _run(monkeypatch, db, '--backfill-composition')
    assert _get(db, path) == (3.21, None, 0.12, 'left_right')
    assert not [s for s in statements if 'page_id' in s], 'a thumbnail was read'

    with caplog.at_level('INFO', logger='facet.scorer'):
        facet.recompute_composition_scores(missing_only=True)
    messages = [r.getMessage() for r in caplog.records]
    assert 'Cleared 0 old power-point placeholders' in messages
    assert 'Found 0 photos to process with thumbnails' in messages


def test_the_backfill_keeps_a_five_measured_by_a_newer_scan(library, monkeypatch):
    _, db = library
    _set(db, FLAT, (3.21, 5.0, 0.12, 'left_right'))
    _run(monkeypatch, db, '--backfill-composition')
    assert _get(db, FLAT) == (3.21, 5.0, 0.12, 'left_right')


def test_an_old_five_stays_after_a_restricted_pass(library, tmp_path, monkeypatch):
    """A ``--pass`` run stamps ``date_added`` without measuring power points, so the row looks new:
    its 5.0 cannot be told from a measured one, and waits for a full rescan."""
    facet, db = library
    path = str((tmp_path / 'a.jpg').resolve())
    _set(db, path, (3.21, 5.0, 0.12, 'left_right'), date_added=None)
    facet.save_photos_partial([(_result(path, None), _IMG, ('liqe_score',))], refresh_faces=False)
    with get_connection(db) as conn:
        assert conn.execute('SELECT date_added FROM photos WHERE path = ?', (path,)).fetchone()[0]
    _run(monkeypatch, db, '--backfill-composition')
    assert _get(db, path) == (3.21, 5.0, 0.12, 'left_right')


def test_the_backfill_holds_the_library_lock_and_has_no_preview(library, monkeypatch, capsys):
    import facet as cli

    assert 'backfill_composition' in cli.LIBRARY_JOB_ARGS
    _, db = library
    _set(db, FLAT, (3.21, 5.0, None, 'left_right'), date_added=None)
    monkeypatch.setattr(sys, 'argv', ['facet.py', '--backfill-composition', '--dry-run', '--db', db])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 2
    assert '--backfill-composition has no dry-run' in capsys.readouterr().err
    assert _get(db, FLAT) == (3.21, 5.0, None, 'left_right')


@pytest.mark.parametrize('flags', [
    ('--recompute-composition-cpu',), ('--recompute-composition-cpu', '--backfill-composition')])
def test_the_explicit_command_replaces_the_samp_net_score(library, measured, monkeypatch, flags):
    _, db = library
    _set(db, STRUCTURED, (3.21, 1.23, 0.12, 'left_right'))
    _run(monkeypatch, db, *flags)
    assert _get(db, STRUCTURED)[:3] == measured


def test_a_complete_library_costs_no_thumbnail_and_no_table_scan(library, statements):
    facet, db = library
    for path in (FLAT, STRUCTURED, '/lib/corrupt.jpg'):
        _set(db, path, (3.21, 1.23, 0.12, 'left_right'))
    facet.recompute_composition_scores(missing_only=True)
    clear, count = [s for s in statements if s.startswith(('SELECT', 'UPDATE'))]
    assert clear.startswith('UPDATE') and 'COUNT(*)' in count
    with get_connection(db) as conn:
        plans = [[row[3] for row in conn.execute('EXPLAIN QUERY PLAN ' + s)] for s in (clear, count)]
    assert 'idx_power_point_score' in plans[0][0], plans
    assert not [step for plan in plans for step in plan if step.startswith('SCAN')], plans
