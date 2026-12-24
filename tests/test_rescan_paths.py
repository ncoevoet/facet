"""A rescan asks for the real path only where it can differ, and no stored path changes.

``str(path.resolve())`` is the key of the library: one different string and the photo is
scanned again as a new one, with the user's ratings left on the old row. So every tree here
is compared, file by file and in order, with a walk that resolves everything (``_reference``),
for the scan that stores the photos and for the rescan that finds them again.
"""

import contextlib
import ctypes
import errno
import logging
import os
import sqlite3
import struct
import subprocess
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest

import facet
from config import ScoringConfig
from db.schema import init_database
from tests.conftest import admin_share_or_skip, link_folder, symlink_or_skip
from utils import path_cache
from utils.image_loading import SCANNABLE_IMAGE_EXTENSIONS

pytestmark = pytest.mark.timeout(60)

windows_only = pytest.mark.skipif(sys.platform != 'win32', reason='Windows paths')


def _raw(path):
    """``path`` spelled so that Windows creates it as is: no length limit, trailing dots kept."""
    return '\\\\?\\' + str(path) if sys.platform == 'win32' else str(path)


def _photo(path):
    os.makedirs(_raw(path.parent), exist_ok=True)
    with open(_raw(path), 'wb') as stream:
        stream.write(b'x')
    return path


def _link_on_the_server(monkeypatch, link, target):
    """Samba follows its own links: the listing shows a plain file, resolve() names the target."""
    resolve = Path.resolve
    monkeypatch.setattr(Path, 'resolve', lambda self, strict=False: resolve(target if self == link else self, strict))


def _wsl_link(path, target):
    """Turn the file ``path`` into a reparse point Windows itself does not follow."""
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    generic_write, open_existing, open_reparse_point, set_reparse_point = 0x40000000, 3, 0x00200000, 0x000900A4
    data = struct.pack('<L', 2) + target.encode()
    data = struct.pack('<LHH', 0xA000001D, len(data), 0) + data  # IO_REPARSE_TAG_LX_SYMLINK
    handle = ctypes.c_void_p(kernel32.CreateFileW(str(path), generic_write, 0, None, open_existing,
                                                  open_reparse_point, None))
    done = kernel32.DeviceIoControl(handle, set_reparse_point, data, len(data), None, 0,
                                    ctypes.byref(ctypes.c_ulong()), None)
    error = ctypes.get_last_error()
    kernel32.CloseHandle(handle)
    assert done, ctypes.WinError(error)


class _Unreadable:
    """A directory entry that fails when asked whether it is a folder, like a link to itself."""

    def __init__(self, entry):
        self._entry = entry

    def __getattr__(self, name):
        return getattr(self._entry, name)

    def is_dir(self, **kwargs):
        raise OSError(errno.ELOOP, 'Too many links', self._entry.path)


class _Listing:
    """An ``os.scandir`` answer in which the entry called ``name`` is ``_Unreadable``."""

    def __init__(self, entries, name):
        self._entries, self._name = entries, name

    def __iter__(self):
        return self

    def __next__(self):
        entry = next(self._entries)
        return _Unreadable(entry) if entry.name == self._name else entry

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self._entries.close()


def _reference(roots):
    """The strings of a scan that resolves every file ``os.walk`` lists, in the order of the walk."""
    def unlisted(error):
        raise error

    found = {}
    for root in roots:
        base = Path(root).resolve()
        walked = [base] if base.is_file() else [
            Path(folder) / name for folder, _, names in os.walk(base, onerror=unlisted) for name in names]
        for path in walked:
            if path.suffix.lower() in SCANNABLE_IMAGE_EXTENSIONS:
                found.setdefault(path.resolve(), path)
    return [str(path.resolve()) for path in found.values()]


@pytest.fixture
def scan(tmp_path, monkeypatch):
    """Runs a real scan; scoring is replaced by storing the row under the path the scorer would use."""
    db, config = str(tmp_path / 'library.db'), tmp_path / 'scoring_config.json'
    init_database(db)
    config.write_text('{}', encoding='utf-8')
    run = SimpleNamespace()

    class Scorer:
        def __init__(self, db_path, config, multi_pass):
            self.db_path, self.config = db_path, config

        def commit(self):
            pass

        def preflight_models(self):
            pass

    class Processor:
        def __init__(self, *args, **kwargs):
            self.metrics = {'photos_saved': 0}

        def process_directory(self, paths):
            run.scored = [path_cache.cached_resolve(p) for p in paths]
            # A name that is not text has no row: SQLite refuses it.
            with contextlib.closing(sqlite3.connect(db)) as conn, conn:
                conn.executemany('INSERT OR REPLACE INTO photos (path, filename) VALUES (?, ?)',
                                 [(p, os.path.basename(p)) for p in run.scored if p.isprintable()])
            self.metrics['photos_saved'] = len(paths)

    def score_sample(path, scorer):
        run.scored.append(path_cache.cached_resolve(str(path)))
        return {'category': 'others'}, None

    clear_found = facet._clear_found_file_state

    def record_found(db_path, found_paths, dry_run):
        run.strings = list(found_paths)
        clear_found(db_path, run.strings, dry_run)

    monkeypatch.setattr('processing.scorer.Facet', Scorer)
    monkeypatch.setattr('processing.multi_pass.ChunkedMultiPassProcessor', Processor)
    monkeypatch.setattr('models.model_manager.ModelManager',
                        lambda *a, **k: SimpleNamespace(text_encoder_name='clip'))
    monkeypatch.setattr('plugins.init_global_plugin_manager', lambda *a, **k: None)
    monkeypatch.setattr('processing.scorer.process_bursts', lambda *a, **k: None)
    monkeypatch.setattr('processing.scorer.process_single_photo', score_sample)
    monkeypatch.setattr('tag_existing.tagging_enabled', lambda *a: False)
    monkeypatch.setattr('db.vec.populate_vec_table', lambda *a, **k: None)
    monkeypatch.setattr(facet, 'detect_all_sequences', lambda *a, **k: None)
    monkeypatch.setattr(facet, 'run_moment_detection', lambda *a, **k: {})
    monkeypatch.setattr(facet, 'run_junk_detection', lambda *a, **k: {})
    monkeypatch.setattr(facet, '_clear_found_file_state', record_found)
    monkeypatch.setattr(path_cache, '_seeded', {})
    path_cache._resolve.cache_clear()

    def scan(*roots, flags=()):
        run.scored, asked, resolve = [], [], Path.resolve

        def counting(self, *args, **kwargs):
            if self.suffix.lower() in SCANNABLE_IMAGE_EXTENSIONS:
                asked.append(str(self))
            return resolve(self, *args, **kwargs)

        with monkeypatch.context() as patch:
            patch.setattr(Path, 'resolve', counting)
            patch.setattr(sys, 'argv', ['facet.py', *map(str, roots), '--db', db, '--config', str(config), *flags])
            try:
                facet.main()
            except SystemExit as ended:   # a dry run ends here
                assert ended.code == 0
        with contextlib.closing(sqlite3.connect(db)) as conn:
            stored = [path for (path,) in conn.execute('SELECT path FROM photos ORDER BY path')]
        return SimpleNamespace(strings=run.strings, scored=run.scored, asked=asked, stored=stored)

    scan.db, scan.version = db, ScoringConfig(str(config), validate=False).version_hash
    yield scan
    path_cache._resolve.cache_clear()


def _same_strings_as_resolving_everything(scan, *roots):
    """Scan twice, compare each time with ``_reference``; returns the paths the rescan resolved."""
    expected = _reference(roots)
    assert expected
    first = scan(*roots)
    assert first.strings == expected
    assert first.stored == sorted(expected)
    again = scan(*roots)
    assert again.strings == expected
    assert again.scored == []
    assert again.stored == first.stored
    return again.asked


def _sql(scan, statement, *values):
    with contextlib.closing(sqlite3.connect(scan.db)) as conn, conn:
        assert conn.execute(statement, values).rowcount


def _failed(scan, path):
    """Record ``path`` as a photo the last run could not read."""
    _sql(scan, "INSERT INTO scan_failures (scan_run_id, path, stage) SELECT MAX(id), ?, 'load' FROM scan_runs",
         str(path))


@pytest.fixture
def photos(tmp_path):
    root = tmp_path / 'photos'
    for name in ('b.jpg', 'A/x.JPG', 'A/deep/er/y.jpg', 'A/notes.txt', 'c/z.png', 'c/IMG 1.jpg'):
        _photo(root / name)
    return root


# --- how often the file system is asked --------------------------------------

def test_a_rescan_of_plain_files_resolves_none_of_them(scan, tmp_path, caplog):
    root = tmp_path / 'photos'
    for i in range(40):
        _photo(root / f'day{i % 5}' / 'card' / f'{i}.jpg')
    with caplog.at_level(logging.INFO, logger='facet'):
        first = scan(root)
    assert first.stored == sorted(_reference([root]))
    # Once each for a new file, the scan summary included.
    assert sorted(first.asked) == first.stored
    assert len(first.asked) == 40
    assert f"{'Scored:':<28} 40" in caplog.text
    again = scan(root)
    assert again.asked == []
    assert again.strings == first.strings
    assert again.scored == []


def test_only_the_new_photo_of_a_rescan_is_resolved(scan, photos):
    scan(photos)
    new = _photo(photos / 'A' / 'new.jpg')
    again = scan(photos)
    assert again.scored == [str(new)]
    assert again.asked == [str(new)]


def test_a_forced_rescan_keeps_every_key_without_resolving(scan, photos):
    first = scan(photos)
    forced = scan(photos, flags=['--force'])
    assert forced.scored == first.scored
    assert forced.stored == first.stored
    assert forced.asked == []


# --- a RAW skipped for the JPEG beside it, which never gets a row of its own ---

@pytest.fixture
def pairs(tmp_path):
    """Three pairs, a RAW whose namesake lies in another folder, a RAW alone."""
    root = tmp_path / 'pairs'
    for name in ('one.CR2', 'one.JPG', 'Two.nef', 'two.jpeg', 'sub/three.dng', 'sub/three.heic',
                 'sub/one.cr2', 'lone.arw'):
        _photo(root / name)
    return root


WITHOUT_JPEG = {'lone.arw', 'sub/one.cr2'}
ONE_ROW_EACH = WITHOUT_JPEG | {'one.JPG', 'two.jpeg', 'sub/three.heic'}


def _below(root, paths):
    """``paths`` relative to ``root``; a path in the list twice fails."""
    names = {Path(p).relative_to(root).as_posix() for p in paths}
    assert len(names) == len(paths)
    return names


def test_a_rescan_of_raw_and_jpeg_pairs_resolves_none_of_them(scan, pairs):
    first = scan(pairs)
    assert first.strings == _reference([pairs])
    assert _below(pairs, first.scored) == ONE_ROW_EACH
    again = scan(pairs)
    assert again.strings == first.strings
    assert again.scored == []
    assert again.asked == []


@pytest.mark.parametrize('flags, last_scan, scored', [
    ('--force', '2021-01-01', ONE_ROW_EACH | {'lone.jpg'}),
    ('--force-since 2020-01-01', '2019-01-01', {'lone.arw'}),
    ('--force-since 2020-01-01', '2021-01-01', set()),
])
def test_force_scores_a_raw_again_that_was_scanned_before_its_jpeg_came(scan, pairs, caplog, flags, last_scan, scored):
    scan(pairs)
    _photo(pairs / 'lone.jpg')
    assert _below(pairs, scan(pairs).scored) == {'lone.jpg'}
    _sql(scan, "UPDATE photos SET scanned_at = iif(filename = 'lone.arw', ?, '2021-01-01')", last_scan)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger='facet'):
        forced = scan(pairs, flags=flags.split())
    # The three RAWs without a row of their own stay out.
    assert _below(pairs, forced.scored) == scored
    said = f"{'RAW paired w/ JPEG (skipped):':<28} 3" if scored else 'No new files to process.'
    assert said in caplog.text


def test_a_new_raw_without_a_jpeg_is_resolved_and_scanned(scan, pairs):
    scan(pairs)
    new = _photo(pairs / 'new.arw')
    again = scan(pairs)
    assert again.scored == [str(new)]
    assert again.asked == [str(new)]


def test_a_raw_beside_a_new_jpeg_is_resolved_with_it(scan, pairs):
    scan(pairs)
    _photo(pairs / 'new.cr2')
    _photo(pairs / 'new.jpg')
    again = scan(pairs)
    assert _below(pairs, again.scored) == {'new.jpg'}
    assert _below(pairs, again.asked) == {'new.cr2', 'new.jpg'}


def test_a_raw_whose_jpeg_is_gone_is_scanned(scan, pairs):
    scan(pairs)
    (pairs / 'one.JPG').unlink()
    again = scan(pairs)
    assert again.strings == _reference([pairs])
    assert _below(pairs, again.scored) == {'one.CR2'}
    assert _below(pairs, again.asked) == {'one.CR2'}


@windows_only
@pytest.mark.parametrize('odd, asked', [('one.JPG', {'one.JPG', 'one.CR2'}), ('one.CR2', {'one.CR2'})])
def test_a_doubtful_half_of_a_pair_is_resolved(scan, pairs, odd, asked):
    scan(pairs)
    _wsl_link(pairs / odd, 'lone.arw')
    again = scan(pairs)
    assert again.strings == _reference([pairs])
    assert again.scored == []
    assert _below(pairs, again.asked) == asked


def test_a_raw_whose_jpeg_became_a_link_to_another_folder_is_scanned(scan, pairs, tmp_path):
    scan(pairs)
    moved = tmp_path / 'moved.JPG'
    (pairs / 'one.JPG').rename(moved)
    symlink_or_skip(pairs / 'one.JPG', moved)
    again = scan(pairs)
    assert again.strings == _reference([pairs])
    assert sorted(again.scored) == sorted([str(moved), str(pairs / 'one.CR2')])


@pytest.mark.parametrize('flags, scored', [
    ('--force', ONE_ROW_EACH),
    ('--force --dry-run', ONE_ROW_EACH),
    ('--dry-run', set()),
    ('--resume', set()),
    ('--force --resume', ONE_ROW_EACH - {'two.jpeg'}),
    ('--force-since 2020-01-01', ONE_ROW_EACH - {'two.jpeg'}),
])
def test_every_mode_scans_the_photos_it_did_before(scan, pairs, flags, scored):
    scan(pairs)
    _sql(scan, "INSERT INTO scan_runs (started_at, status, args_json) VALUES ('2020-01-01', 'interrupted', '{}')")
    _sql(scan, "UPDATE photos SET scanned_at = '2021-01-01', config_version = ? WHERE filename = 'two.jpeg'",
         scan.version)
    again = scan(pairs, flags=flags.split())
    assert _below(pairs, again.scored) == scored
    assert again.asked == []


def test_a_failed_raw_is_resolved_when_it_is_retried(scan, pairs):
    scan(pairs)
    _failed(scan, pairs / 'one.CR2')
    again = scan(pairs, flags=['--retry-failed'])
    assert _below(pairs, again.scored) == {'one.CR2'}
    assert _below(pairs, again.asked) == {'one.CR2'}


def test_a_retried_raw_is_stored_under_its_real_path(scan, pairs, tmp_path, monkeypatch):
    target = _photo(tmp_path / 'server' / 'real.CR2')
    scan(pairs)
    _failed(scan, pairs / 'one.CR2')
    _link_on_the_server(monkeypatch, pairs / 'one.CR2', target)
    again = scan(pairs, flags=['--retry-failed'])
    assert again.scored == [str(target)]


# --- a file name that is not text, which SQLite cannot be asked about ----------

@pytest.fixture
def not_text(photos):
    """An old Latin-1 file name and folder name on Linux; half a character in each on Windows."""
    try:
        return {str(_photo(photos / 'caf\udce9.jpg')), str(_photo(photos / 'A' / 'caf\udce9' / 'plain.jpg'))}
    except OSError:
        pytest.skip('this file system stores text only')


def test_a_name_that_is_not_text_does_not_stop_a_retry(scan, photos, request):
    scan(photos)
    _failed(scan, photos / 'b.jpg')
    names = request.getfixturevalue('not_text')
    again = scan(photos, flags=['--retry-failed'])
    assert again.strings == _reference([photos])
    assert again.scored == [str(photos / 'b.jpg')]
    assert set(again.asked) == names


def test_a_name_that_is_not_text_does_not_stop_a_forced_scan(scan, photos, not_text, monkeypatch):
    # The table printed at the end asks the library about every scanned photo, as it did before.
    monkeypatch.setattr(facet, '_print_scan_summary', lambda *args: None)
    forced = scan(photos, flags=['--force'])
    assert forced.strings == forced.scored == _reference([photos])
    assert not_text < set(forced.scored)


def test_a_single_file_whose_name_is_not_text(photos, not_text):
    roots = sorted(not_text)
    files, dead_roots, doubtful, _ = facet._gather_scan_files([*roots, str(photos / 'b.jpg')], {})
    assert [str(f) for f in files] == [*roots, str(photos / 'b.jpg')]
    assert dead_roots == []
    assert doubtful == not_text


# --- same strings as resolving everything ------------------------------------

def test_plain_folders(scan, photos):
    assert _same_strings_as_resolving_everything(scan, photos) == []


def test_unusual_names(scan, photos):
    for name in ('a~1.jpg', 'LONGNA~1/s.jpg', '100% #1 [x].jpg', '...jpg.jpg', ' lead.jpg',
                 unicodedata.normalize('NFC', '\u00e9t\u00e9.jpg'), unicodedata.normalize('NFD', '\u00e9t\u00e9 2.jpg'),
                 '\u5199\u771f/\u5bb6\u65cf.jpg'):
        _photo(photos / name)
    assert _same_strings_as_resolving_everything(scan, photos) == []


def test_names_windows_reads_as_another(scan, photos):
    # Windows drops the dot when the path is used, so 'trip.' lists and opens the photos of 'trip'.
    for name in ('trip/t.jpg', 'trip./t.jpg', 'space /s.jpg', 'nul.jpg'):
        _photo(photos / name)
    _same_strings_as_resolving_everything(scan, photos)


def test_a_path_longer_than_260_characters(scan, photos):
    deep = photos.joinpath(*['d' * 40] * 8)
    far = _photo(deep / 'far.jpg')
    assert str(far) in _reference([photos])
    assert _same_strings_as_resolving_everything(scan, photos) == []


def test_a_hard_link_keeps_its_own_name(scan, photos):
    os.link(photos / 'b.jpg', photos / 'c' / 'second name.jpg')
    assert _same_strings_as_resolving_everything(scan, photos) == []


def test_links_to_files_and_folders(scan, photos, tmp_path):
    outside = _photo(tmp_path / 'outside' / 'o.jpg')
    symlink_or_skip(photos / 'to_b.jpg', photos / 'b.jpg')
    symlink_or_skip(photos / 'A' / 'to_outside.jpg', outside)
    symlink_or_skip(photos / 'broken.jpg', tmp_path / 'nowhere.jpg')
    symlink_or_skip(photos / 'folder_link', outside.parent)
    asked = _same_strings_as_resolving_everything(scan, photos)
    assert {os.path.basename(p) for p in asked} == {'to_b.jpg', 'to_outside.jpg', 'broken.jpg'}


@windows_only
def test_junctions_inside_the_folder(scan, photos, tmp_path):
    outside = _photo(tmp_path / 'outside' / 'sub' / 'o.jpg').parent.parent
    link_folder(photos / 'A' / 'to_outside', outside)
    link_folder(photos / 'twice', photos / 'c')
    asked = _same_strings_as_resolving_everything(scan, photos)
    assert sorted(Path(p).relative_to(photos).as_posix() for p in asked) == [
        'A/to_outside/sub/o.jpg', 'twice/IMG 1.jpg', 'twice/z.png']


@windows_only
def test_a_reparse_point_that_is_no_link_to_windows(scan, photos):
    _wsl_link(_photo(photos / 'odd.jpg'), 'b.jpg')
    asked = _same_strings_as_resolving_everything(scan, photos)
    assert [os.path.basename(p) for p in asked] == ['odd.jpg']


def test_a_link_only_the_file_server_can_see(scan, photos, monkeypatch):
    _link_on_the_server(monkeypatch, _photo(photos / 'c' / 'server_link.jpg'), photos / 'b.jpg')
    asked = _same_strings_as_resolving_everything(scan, photos)
    assert [os.path.basename(p) for p in asked] == ['server_link.jpg']


# --- the ways to name a scan folder ------------------------------------------

def test_folders_that_overlap(scan, photos):
    assert _same_strings_as_resolving_everything(
        scan, photos / 'A' / 'deep', photos, photos / 'A', photos) == []


def test_a_single_file(scan, photos):
    # Once, as a scan folder is.
    file = photos / 'A' / 'x.JPG'
    assert _same_strings_as_resolving_everything(scan, file, photos) == [str(file)]


def test_a_trailing_separator_dots_and_a_relative_folder(scan, photos, monkeypatch):
    monkeypatch.chdir(photos.parent)
    for root in (f'{photos}{os.sep}', photos / 'c' / '..', 'photos', os.path.join('.', 'photos', 'A', '..')):
        assert _same_strings_as_resolving_everything(scan, root) == []


def test_a_folder_in_the_wrong_case(scan, photos):
    swapped = str(photos).swapcase()
    if not os.path.exists(swapped):
        pytest.skip('case-sensitive file system')
    assert _same_strings_as_resolving_everything(scan, photos, swapped) == []


def test_a_folder_that_is_a_link(scan, photos, tmp_path):
    symlink_or_skip(tmp_path / 'link', photos)
    assert _same_strings_as_resolving_everything(scan, tmp_path / 'link', photos) == []


@windows_only
def test_a_folder_that_is_a_junction(scan, photos, tmp_path):
    link_folder(tmp_path / 'junction', photos)
    assert _same_strings_as_resolving_everything(scan, tmp_path / 'junction', photos) == []


@windows_only
def test_a_drive_letter_that_stands_for_a_folder(scan, photos):
    letter = next((f'{c}:' for c in 'QRSTUVW' if not os.path.exists(f'{c}:\\')), None)
    if letter is None or subprocess.run(['subst', letter, str(photos)]).returncode:
        pytest.skip('no free drive letter')
    try:
        assert _same_strings_as_resolving_everything(scan, f'{letter}\\', photos) == []
    finally:
        subprocess.run(['subst', letter, '/d'], check=True)


@windows_only
def test_a_short_folder_name(scan, tmp_path):
    root = _photo(tmp_path / 'a rather long folder name' / 'a.jpg').parent
    short = ctypes.create_unicode_buffer(500)
    ctypes.windll.kernel32.GetShortPathNameW(str(root), short, 500)
    if '~' not in os.path.basename(short.value):
        pytest.skip('this volume makes no 8.3 names')
    assert _same_strings_as_resolving_everything(scan, short.value, root) == []


@windows_only
def test_a_network_share(scan, photos):
    share = Path(admin_share_or_skip(photos))
    link_folder(photos / 'twice', photos / 'c')
    _photo(photos / 'trip' / 't.jpg')
    _photo(photos / 'trip.' / 't.jpg')
    asked = _same_strings_as_resolving_everything(scan, share)
    assert {Path(p).relative_to(share).parts[0] for p in asked} == {'twice', 'trip.'}


# --- the tree changes under the scan -----------------------------------------

def test_a_photo_that_disappears_after_the_listing(scan, photos, monkeypatch):
    expected = _reference([photos])
    gather = facet._gather_scan_files

    def gather_then_lose(*args, **options):
        found = gather(*args, **options)
        (photos / 'b.jpg').unlink(missing_ok=True)
        return found

    monkeypatch.setattr(facet, '_gather_scan_files', gather_then_lose)
    assert scan(photos).strings == expected   # gone while still new
    _photo(photos / 'b.jpg')
    assert scan(photos).strings == expected   # gone once stored
    assert str((photos / 'b.jpg').resolve()) in expected


def test_a_stored_photo_replaced_by_a_link_is_resolved(scan, photos, tmp_path):
    scan(photos)
    moved = tmp_path / 'moved.jpg'
    (photos / 'b.jpg').rename(moved)
    symlink_or_skip(photos / 'b.jpg', moved)
    again = scan(photos)
    assert again.strings == _reference([photos])
    assert again.scored == [str(moved)]


@windows_only
def test_a_stored_folder_replaced_by_a_junction_is_resolved(scan, photos, tmp_path):
    scan(photos)
    (photos / 'A').rename(tmp_path / 'moved')
    link_folder(photos / 'A', tmp_path / 'moved')
    again = scan(photos)
    assert again.strings == _reference([photos])
    assert sorted(again.scored) == [str(tmp_path / 'moved' / 'deep' / 'er' / 'y.jpg'), str(tmp_path / 'moved' / 'x.JPG')]


@pytest.mark.parametrize('named', [False, True], ids=['in a folder', 'named on the command line'])
def test_a_link_that_leads_back_to_itself_is_skipped(scan, photos, monkeypatch, caplog, named):
    loop = _photo(photos / 'loop.jpg')
    raw = _photo(photos / 'loop.cr2')   # no JPEG to stand beside: the link is no photo
    expected = _reference([photos / 'b.jpg', raw])
    resolve = Path.resolve

    def refuse(self, strict=False):
        if self == loop:
            raise RuntimeError(f'Symlink loop from {str(self)!r}')   # what Python <= 3.12 raises
        return resolve(self, strict)

    monkeypatch.setattr(Path, 'resolve', refuse)
    with caplog.at_level(logging.WARNING):
        result = scan(*([loop, photos / 'b.jpg', raw] if named else [photos]))
    assert set(expected) <= set(result.scored)
    assert str(loop) not in result.scored
    assert len([r for r in caplog.records if r.levelno == logging.WARNING and 'loop.jpg' in r.getMessage()]) == 1


# --- the walk itself ---------------------------------------------------------

def test_the_walk_lists_what_os_walk_lists_in_the_same_order(photos, tmp_path, monkeypatch):
    for name in ('Z/1.jpg', 'Z/a/2.jpg', 'Z/B/3.jpg', 'locked/4.jpg', 'm.jpg'):
        _photo(photos / name)
    (photos / 'empty').mkdir()
    loop = photos / 'Z' / 'loop.jpg'
    if sys.platform == 'win32':
        link_folder(photos / 'Z' / 'junction', photos / 'c')
        _wsl_link(_photo(loop), 'loop.jpg')   # a real link needs a privilege; _Listing makes it fail as one does
    else:
        loop.symlink_to(loop)
        (photos / 'Z' / 'folder_link').symlink_to(photos / 'c')
        (photos / 'Z' / 'file_link.jpg').symlink_to(photos / 'b.jpg')
        (photos / 'Z' / 'broken.jpg').symlink_to(tmp_path / 'nowhere')
    scandir = os.scandir

    def denied(folder):
        if os.path.basename(folder) == 'locked':
            raise PermissionError(13, 'Permission denied', folder)
        return _Listing(scandir(folder), 'loop.jpg') if sys.platform == 'win32' else scandir(folder)

    monkeypatch.setattr(os, 'scandir', denied)
    expected_errors, errors = [], []
    expected = [(folder, names) for folder, _, names in os.walk(photos, onerror=expected_errors.append)]
    walked = list(facet._walk_scan_folders(photos, False, [], errors.append))
    assert [(folder, [entry.name for entry, _ in files]) for folder, files in walked] == expected
    assert [e.filename for e in errors] == [e.filename for e in expected_errors] == [str(photos / 'locked')]
    doubtful = {os.path.relpath(os.path.join(folder, entry.name), photos).replace(os.sep, '/')
                for folder, files in walked for entry, doubt in files if doubt}
    assert doubtful == {'Z/loop.jpg'} | ({'Z/junction/z.png', 'Z/junction/IMG 1.jpg'} if sys.platform == 'win32'
                                         else {'Z/file_link.jpg', 'Z/broken.jpg'})
