"""Reading the next chunk's files from a network drive while the graphics card works.

A temporary folder named ``nas`` plays the network drive. Threads are ordered with events: a job
posted to the reader runs after every job before it, so ``_settled`` waits for all of them.
"""

from __future__ import annotations

import os
import sys
import threading
from types import SimpleNamespace

import pytest

from tests.conftest import wait_until
from tests.test_scan import _fake_mount_table
from utils import network_files
from utils.network_files import NetworkReadAhead, on_network_drive

TIMEOUT = 10
PLENTY = 1 << 40
SIZE = 100


def _settled(reader):
    done = threading.Event()
    reader._post(done.set)
    assert done.wait(TIMEOUT)


def _reader_threads():
    return [t for t in threading.enumerate() if t.name == 'facet-network-read' and t.is_alive()]


class _Drive:
    """The folder ``nas`` is a network drive; every file the reader opens is recorded.

    ``before_block(path, block)``, once set, runs before each block is read.
    """

    before_block = None

    def __init__(self, tmp_path, monkeypatch):
        self.root = tmp_path
        self.opened: list[str] = []
        self.files: dict[str, object] = {}

        def opened(path, *args, **kwargs):
            self.opened.append(path)
            file = self.files[path] = open(path, *args, **kwargs)
            if self.before_block is None:
                return file

            def readinto(block):
                self.before_block(path, block)
                return file.readinto(block)

            return SimpleNamespace(fileno=file.fileno, close=file.close, readinto=readinto)

        monkeypatch.setattr(network_files, 'on_network_drive', lambda folder: os.path.basename(folder) == 'nas')
        monkeypatch.setattr(network_files, 'open', opened, raising=False)

    def photos(self, count, folder='nas'):
        (self.root / folder).mkdir(exist_ok=True)
        paths = [self.root / folder / f'{i:02d}.jpg' for i in range(count)]
        for path in paths:
            path.write_bytes(bytes(SIZE))
        return [str(path) for path in paths]

    def still_open(self):
        return [path for path, file in self.files.items() if not file.closed]


@pytest.fixture
def drive(tmp_path, monkeypatch):
    return _Drive(tmp_path, monkeypatch)


@pytest.fixture
def reader():
    reader = NetworkReadAhead(lambda: PLENTY)
    yield reader
    reader.close()
    wait_until(lambda: not _reader_threads(), message="the reader's thread did not end")


class TestWhichDrive:

    def test_a_local_folder_is_not_on_a_network_drive(self, tmp_path):
        assert on_network_drive(str(tmp_path)) is False

    @pytest.mark.skipif(sys.platform != 'win32', reason="Windows paths")
    @pytest.mark.parametrize('drive_type, folder, expected', [
        pytest.param(None, r'\\server\share\2026', True, id='share: Windows is not asked'),
        pytest.param(4, r'Z:\2026', True, id='mapped drive'),
        pytest.param(3, r'D:\2026', False, id='local disk'),
        pytest.param(3, r'\\?\D:\2026', False, id='local disk, long path'),
    ])
    def test_windows_drive_types(self, drive_type, folder, expected, monkeypatch):
        asked = []
        monkeypatch.setattr(network_files.ctypes.windll.kernel32, 'GetDriveTypeW',
                            lambda root: asked.append(root) or drive_type)
        assert on_network_drive(folder) is expected
        assert bool(asked) is (drive_type is not None)

    @pytest.mark.skipif(os.name == 'nt', reason="mount points are POSIX paths")
    @pytest.mark.parametrize('filesystem, expected', [
        ('cifs', True), ('smb3', True), ('nfs4', True), ('ext4', False), ('fuseblk', False)])
    def test_the_mount_table_decides_elsewhere(self, filesystem, expected, tmp_path, monkeypatch):
        monkeypatch.setattr(network_files, 'MOUNTS_PATH',
                            _fake_mount_table(tmp_path, [('/', 'ext4'), ('/mnt/nas', filesystem)]))
        assert on_network_drive('/mnt/nas/2026') is expected


class TestReader:

    def test_files_are_read_in_order_and_stay_open_until_released(self, drive, reader):
        paths = drive.photos(4)
        order = [paths[i] for i in (2, 0, 3, 1)]
        reader.read(order)
        _settled(reader)
        assert drive.opened == order == drive.still_open()
        assert (reader._read_files, reader._read_bytes) == (4, 4 * SIZE)
        reader.release(paths[3])
        _settled(reader)
        assert drive.still_open() == [paths[2], paths[0], paths[1]]

    def test_local_files_start_no_thread(self, drive, reader):
        reader.read(drive.photos(3, folder='disk'))
        reader.pause([])
        assert reader._thread is None and _reader_threads() == [] and drive.opened == []

    def test_without_a_thread_the_files_are_left_to_the_decoder(self, drive, reader, monkeypatch):
        def refused(self):
            raise RuntimeError("can't start new thread")

        monkeypatch.setattr(threading.Thread, 'start', refused)
        paths = drive.photos(2)
        reader.read(paths)
        reader.pause(paths)
        reader.release(paths[0])
        assert reader._thread is None and drive.opened == []

    def test_only_the_files_on_the_network_drive_are_read(self, drive, reader):
        far, near = drive.photos(2), drive.photos(2, folder='disk')
        reader.read([near[0], far[0], near[1], far[1]])
        _settled(reader)
        assert drive.opened == far

    def test_a_new_chunk_closes_the_files_it_does_not_hold(self, drive, reader):
        paths = drive.photos(4)
        reader.read(paths)
        _settled(reader)
        reader.pause(paths[:2])
        _settled(reader)
        assert drive.still_open() == paths[:2]
        reader.read([])                    # decoded, and nothing comes after it
        _settled(reader)
        assert drive.still_open() == []

    def test_reading_stops_between_two_blocks_when_the_chunk_starts(self, drive, reader, monkeypatch):
        monkeypatch.setattr(NetworkReadAhead, 'BLOCK_BYTES', SIZE // 4)
        paths = drive.photos(3)
        blocks = []

        def before_block(path, block):
            blocks.append(len(block))
            if len(blocks) == 2:
                reader.pause(paths)        # the scan's thread, while the block is under way

        drive.before_block = before_block
        reader.read(paths)
        _settled(reader)
        assert blocks == [SIZE // 4] * 2 and drive.opened == paths[:1] == drive.still_open()

    @pytest.mark.parametrize('limit, value, read', [
        ('MAX_BYTES', 2 * SIZE + 1, 2), ('MAX_BYTES', 3 * SIZE, 3), ('MAX_FILES', 1, 1)])
    def test_the_limit_per_chunk(self, limit, value, read, drive, reader, monkeypatch):
        monkeypatch.setattr(NetworkReadAhead, limit, value)
        paths = drive.photos(8)
        held = []                          # files open whenever a block is read
        drive.before_block = lambda path, block: held.append(len(drive.still_open()))
        for chunk in (paths[:4], paths[4:]):   # the next one gets the whole limit again
            reader.read(chunk)
            _settled(reader)
            assert drive.still_open() == chunk[:read]
        assert max(held) == read           # never those of two chunks together

    def test_reading_ends_when_memory_gets_short(self, drive):
        free = iter([NetworkReadAhead.MIN_AVAILABLE_BYTES] * 2 + [NetworkReadAhead.MIN_AVAILABLE_BYTES - 1] * 9)
        reader = NetworkReadAhead(lambda: next(free))
        paths = drive.photos(4)
        reader.read(paths)
        _settled(reader)
        reader.close()
        assert drive.opened == paths[:2]

    def test_an_unreadable_or_vanished_file_is_passed_over(self, drive, reader):
        paths = drive.photos(4)
        os.remove(paths[1])

        def before_block(path, block):
            if path == paths[2]:
                raise OSError(5, 'the drive answers with an error')

        drive.before_block = before_block
        reader.read(paths)
        _settled(reader)
        assert drive.still_open() == [paths[0], paths[3]]

    def test_another_program_never_leaves_an_open_file_without_its_name(self, drive, reader):
        """ExifTool renames or replaces the photo to save it. On an SMB drive, Windows would let it
        take the old file away but not put the new one there, so it has to refuse both."""
        [path] = drive.photos(1)
        new = path + '_exiftool_tmp'
        with open(new, 'wb') as file:
            file.write(b'new')
        reader.read([path])
        _settled(reader)
        with open(path, 'r+b') as file:
            file.write(b'edited')
        if sys.platform == 'win32':
            for taken_away in (lambda: os.remove(path), lambda: os.rename(path, path + '.moved'),
                               lambda: os.replace(new, path)):
                with pytest.raises(PermissionError):
                    taken_away()
            assert os.path.getsize(path) == SIZE
        else:
            os.replace(new, path)
        assert drive.still_open() == [path]

    def test_a_read_that_never_returns_holds_neither_a_chunk_nor_the_end(self, drive, monkeypatch):
        monkeypatch.setattr(NetworkReadAhead, 'CLOSE_JOIN_SECONDS', 0.1)
        reader = NetworkReadAhead(lambda: PLENTY)
        paths = drive.photos(3)
        answer, stalled = threading.Event(), threading.Event()
        drive.before_block = lambda path, block: (stalled.set(), answer.wait())
        reader.read(paths)
        assert stalled.wait(TIMEOUT)
        [thread] = _reader_threads()
        assert thread.daemon
        scan = threading.Thread(target=lambda: (
            reader.pause(paths), reader.release(paths[0]), reader.read(paths), reader.close()))
        scan.start()
        scan.join(TIMEOUT)
        try:
            assert not scan.is_alive(), "the scan waits for the drive"
            assert thread.is_alive() and drive.still_open() == paths[:1]
        finally:
            answer.set()
        thread.join(TIMEOUT)
        assert not thread.is_alive()
        assert drive.opened == paths[:1] and drive.still_open() == []


class TestScan:
    """The chunk loop with the reader, its models and its decoder being stubs."""

    @pytest.fixture
    def scan(self, drive, monkeypatch):
        pytest.importorskip('torch')
        from tests import test_decode_ahead as ahead

        def scan(paths, *, chunks=(4,), decoded_ahead=0, device='cuda', keep_in_ram='auto', on_save=None):
            run = ahead._Run(monkeypatch, chunk=chunks[0], ahead=decoded_ahead > 0)
            run.manager.device, run.manager.keep_in_ram = device, keep_in_ram
            run.manager.available = ahead._enough(run, decoded_ahead) if decoded_ahead else ahead.BIG
            sizes = iter(chunks[1:])
            monkeypatch.setattr(NetworkReadAhead, 'MIN_AVAILABLE_BYTES', 0)
            run.open_at_decode, run.open_at_save = [], []
            decode, save = run.proc._load_images, run._save

            def open_now():
                if run.proc._network_reader is not None and run.proc._network_reader._thread is not None:
                    _settled(run.proc._network_reader)
                return drive.still_open()

            def decoded(batch, **options):
                run.open_at_decode.append(open_now())
                return decode(batch, **options)

            def saved(results, images):
                run.open_at_save.append(open_now())
                if on_save is not None:
                    on_save()
                save(results, images)
                run.proc.chunk_size = next(sizes, run.proc.chunk_size)

            monkeypatch.setattr(run.proc, '_load_images', decoded)
            monkeypatch.setattr(run.proc, '_save_results', saved)
            run.scan(paths)
            run.photos = [path for chunk in run.saved for path, _ in chunk]
            return run
        return scan

    def test_each_chunk_finds_its_files_open_and_the_scan_leaves_none(self, drive, scan):
        paths = drive.photos(10)
        run = scan(paths)
        assert run.photos == paths
        assert run.open_at_decode == [[], paths[4:8], paths[8:]]
        assert run.open_at_save == [paths[4:8], paths[8:], []]
        assert drive.opened == paths[4:]
        assert drive.still_open() == [] and _reader_threads() == []
        assert run.proc._network_reader is None

    def test_photos_decoded_ahead_are_not_read_again(self, drive, scan):
        paths = drive.photos(12)
        run = scan(paths, decoded_ahead=3)
        assert run.photos == paths and run.submits == [paths[8:11]]
        assert drive.opened == paths[4:8] + paths[11:]

    def test_a_smaller_chunk_closes_the_rest_and_reads_it_for_its_own_chunk(self, drive, scan):
        paths = drive.photos(10)
        run = scan(paths, chunks=(4, 2, 2, 2))
        assert run.photos == paths
        assert run.open_at_decode == [[], paths[4:6], paths[6:8], paths[8:]]
        assert run.open_at_save == [paths[4:8], paths[6:8], paths[8:], []]
        assert drive.still_open() == []

    @pytest.mark.parametrize('error', [KeyboardInterrupt, RuntimeError])
    def test_a_stopped_or_failed_scan_closes_every_file(self, error, drive, scan):
        paths = drive.photos(8)

        def stop():
            assert drive.still_open() == paths[4:]
            raise error

        with pytest.raises(error):
            scan(paths, on_save=stop)
        assert drive.still_open() == [] and _reader_threads() == []

    @pytest.mark.parametrize('options', [
        {'device': 'cpu'}, {'device': 'mps'}, {'keep_in_ram': 'never'}])
    def test_nothing_is_read_ahead_off_cuda_or_when_ram_is_not_to_be_used(self, options, drive, scan):
        paths = drive.photos(8)
        run = scan(paths, **options)
        assert run.photos == paths and drive.opened == []

    def test_the_decoder_releases_each_file(self, drive, monkeypatch):
        """The real ``_load_images``: a file is closed after its photo, also after a failed one."""
        pytest.importorskip('torch')
        from tests.test_scan_decode_overlap import _Manager, _processor
        paths = drive.photos(4)
        proc = _processor(_Manager(), [['clip']], monkeypatch, restricted=True)
        proc._network_reader = reader = NetworkReadAhead(lambda: PLENTY)
        monkeypatch.setattr(proc, '_fetch_exif', lambda batch, stop_event: {})
        monkeypatch.setattr('utils.load_image_from_path', lambda path: (None, None))
        reader.read(paths)
        _settled(reader)
        proc._load_images(paths[:3])
        _settled(reader)
        still = drive.still_open()
        reader.close()
        assert still == paths[3:]
