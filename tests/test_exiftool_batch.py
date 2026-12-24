"""Thread-safety and hang-recovery tests for the persistent ExifTool singleton.

Covers review findings F26 (concurrent loader threads must not consume each
other's response — cross-photo EXIF corruption) and F27 (the response loop
must not hang forever on a dead or stalled process).
"""

import collections
import io
import os
import shutil
import subprocess
import threading
import time
import types

import pytest
from PIL import Image

import exiftool.exiftool_batch as exiftool_batch
from exiftool.exiftool_batch import ExifToolBatch, parse_exif_data
from processing.scorer import Facet
from utils.exiftool_process import run_exiftool_once

_MODEL_BY_PATH = {'A': 'CAM_A', 'B': 'CAM_B'}


class _CrossStdout:
    """In-memory stdout: readline() pops from a single shared line queue."""

    def __init__(self):
        self._lines = collections.deque()
        self._cv = threading.Condition()

    def push(self, lines):
        with self._cv:
            self._lines.extend(lines)
            self._cv.notify_all()

    def readline(self):
        with self._cv:
            while not self._lines:
                self._cv.wait()
            return self._lines.popleft()


class _CrossStdin:
    """Fake stdin that enqueues the response for the requested path.

    The first command to arrive enqueues its response, signals ``event`` and
    then sleeps ``delay``. That widens the window in which a second, unlocked
    thread can barge in and read the first thread's response (the F26 race).
    """

    def __init__(self, stdout, event, delay):
        self._stdout = stdout
        self._event = event
        self._delay = delay
        self._first = True
        self._flag_lock = threading.Lock()

    def write(self, data):
        if '-execute' not in data:
            return
        parts = data.split('\n')
        path = parts[parts.index('-execute') - 1]
        model = _MODEL_BY_PATH[path]
        with self._flag_lock:
            first = self._first
            self._first = False
        self._stdout.push([
            f'[{{"SourceFile": "{path}", "Model": "{model}"}}]\n',
            '{ready}\n',
        ])
        if first:
            self._event.set()
            time.sleep(self._delay)

    def flush(self):
        pass


class _FakeProc:
    def __init__(self, stdin, stdout):
        self.stdin = stdin
        self.stdout = stdout

    def poll(self):
        return None

    def kill(self):
        pass

    def wait(self, timeout=None):
        return 0


class _NullStdin:
    def write(self, data):
        pass

    def flush(self):
        pass


class _PipeProc:
    """Process backed by a real OS pipe so kill() forces an stdout EOF."""

    def __init__(self, stdout, stdin, write_fd=None):
        self.stdout = stdout
        self.stdin = stdin
        self._write_fd = write_fd
        self._killed = False

    def poll(self):
        return 1 if self._killed else None

    def kill(self):
        self._killed = True
        if self._write_fd is not None:
            try:
                os.close(self._write_fd)
            except OSError:
                pass

    def wait(self, timeout=None):
        return 1


def _make_instance(monkeypatch):
    monkeypatch.setattr(ExifToolBatch, '_start_process', lambda self: None)
    return ExifToolBatch()


def test_get_metadata_serializes_concurrent_threads(monkeypatch):
    """F26: two interleaved threads must each get their own photo's metadata."""
    stdout = _CrossStdout()
    first_write = threading.Event()
    stdin = _CrossStdin(stdout, first_write, delay=0.3)
    inst = _make_instance(monkeypatch)
    inst.process = _FakeProc(stdin, stdout)

    results = {}

    def worker(path):
        results[path] = inst.get_metadata(path)

    t_a = threading.Thread(target=worker, args=('A',))
    t_a.start()
    assert first_write.wait(timeout=5)
    t_b = threading.Thread(target=worker, args=('B',))
    t_b.start()
    t_a.join(timeout=5)
    t_b.join(timeout=5)

    assert results['A'].get('Model') == 'CAM_A'
    assert results['B'].get('Model') == 'CAM_B'


def test_get_metadata_returns_on_dead_process(monkeypatch):
    """F27: an EOF (dead process) must return promptly, not busy-loop."""
    r_fd, w_fd = os.pipe()
    stdout = os.fdopen(r_fd, 'r')
    os.close(w_fd)  # immediate EOF on the read end
    inst = _make_instance(monkeypatch)
    inst.process = _PipeProc(stdout, _NullStdin())

    result = {}
    done = threading.Event()

    def run():
        result['v'] = inst.get_metadata('X')
        done.set()

    threading.Thread(target=run, daemon=True).start()
    try:
        assert done.wait(timeout=5), "get_metadata hung on a dead process"
        assert result['v'] == {}
    finally:
        stdout.close()


def test_get_metadata_returns_on_stalled_process(monkeypatch):
    """F27: a stalled process (no output) must be bounded by the deadline."""
    monkeypatch.setattr(exiftool_batch, 'STAY_OPEN_TIMEOUT_SECONDS', 0.5, raising=False)
    r_fd, w_fd = os.pipe()
    stdout = os.fdopen(r_fd, 'r')
    inst = _make_instance(monkeypatch)
    inst.process = _PipeProc(stdout, _NullStdin(), write_fd=w_fd)

    result = {}
    done = threading.Event()

    def run():
        result['v'] = inst.get_metadata('X')
        done.set()

    threading.Thread(target=run, daemon=True).start()
    try:
        assert done.wait(timeout=5), "get_metadata hung on a stalled process"
        assert result['v'] == {}
    finally:
        stdout.close()
        try:
            os.close(w_fd)
        except OSError:
            pass


@pytest.mark.parametrize('raw,date', [
    ({'DateTimeOriginal': 2019}, '2019'),
    ({'CreateDate': 2019}, '2019'),
    ({'DateTimeOriginal': 0, 'CreateDate': '2019:06:01 10:00:00'}, '2019:06:01 10:00:00'),
    ({'DateTimeOriginal': 0}, None),
    ({'CreateDate': 0}, None),
    ({'CreateDate': ''}, None),
    ({}, None),
])
def test_parse_exif_data_gives_the_date_as_text(raw, date):
    assert parse_exif_data(raw)['date_taken'] == date


class TestParseExifDataIso:
    """#142: ISO must land as int, since photos.iso is INTEGER-affinity and a
    fractional REAL (e.g. an Immich-sourced exposure index) 500s the gallery's
    response model.
    """

    def test_fractional_iso_rounds_to_int(self):
        result = parse_exif_data({'ISO': 63.4525478595867})
        assert result['iso'] == 63
        assert isinstance(result['iso'], int)

    def test_integer_float_iso_becomes_int(self):
        result = parse_exif_data({'ISO': 400})
        assert result['iso'] == 400
        assert isinstance(result['iso'], int)

    def test_numeric_string_iso_becomes_int(self):
        result = parse_exif_data({'ISO': '400'})
        assert result['iso'] == 400
        assert isinstance(result['iso'], int)

    def test_oversized_iso_is_none_rather_than_an_unbindable_int(self):
        """A REAL survives an INTEGER column two ways: a fractional part, or
        not fitting int64. ``round(1e20)`` is a Python int sqlite3 refuses to
        bind (``OverflowError``), and this INSERT is inside a 50-photo batch
        with no guard above it -- so an unbounded round would trade one odd
        value for a lost batch and a dead scan.
        """
        result = parse_exif_data({'ISO': 1e20})
        assert result['iso'] is None

    def test_unparseable_iso_is_none(self):
        result = parse_exif_data({'ISO': 'Auto'})
        assert result['iso'] is None

    def test_none_iso_is_none(self):
        result = parse_exif_data({'ISO': None})
        assert result['iso'] is None

    def test_absent_iso_is_none(self):
        result = parse_exif_data({})
        assert result['iso'] is None

    def test_f_stop_and_focal_length_stay_float(self):
        result = parse_exif_data({'Aperture': 2.8, 'FocalLength': 50})
        assert result['f_stop'] == 2.8
        assert isinstance(result['f_stop'], float)
        assert isinstance(result['focal_length'], float)


class TestFileNamesAreNeverOptions:
    """A photo's name must not reach ExifTool as an option: ``-if`` runs a command."""

    @pytest.fixture
    def reader(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        reader = ExifToolBatch()
        monkeypatch.setattr(exiftool_batch, '_exiftool_instance', reader)
        yield reader
        reader.close()

    @staticmethod
    def _jpeg(path, artist):
        exif = Image.Exif()
        exif[0x013B] = artist
        exif[0x8825] = {1: 'N', 2: (48.0, 0.0, 0.0)}  # the EXIF readers after ExifTool fill the artist, but no GPS
        Image.new('RGB', (8, 8)).save(path, 'JPEG', exif=exif)

    @pytest.mark.parametrize('name', [
        "a\n-if\nsystem('touch ran')\nb.jpg", 'a\rb.jpg', '-Artist=x.jpg', '\u2212Artist=x.jpg', '#a.jpg',
        ' a.jpg', 'a\udcff.jpg', ''], ids=ascii)
    def test_the_persistent_process_is_not_given_such_a_name(self, name):
        reader = ExifToolBatch.__new__(ExifToolBatch)
        reader._lock = threading.Lock()
        reader.process = types.SimpleNamespace(
            stdin=types.SimpleNamespace(write=lambda data: pytest.fail(f'sent {data!r}')))
        assert reader.get_metadata(name) == {}

    @pytest.mark.skipif(shutil.which('exiftool') is None, reason='needs ExifTool')
    def test_a_name_made_to_run_a_command_is_only_a_name(self, tmp_path, reader):
        """Linux and macOS allow line breaks; on Windows the ANSI code page makes real quotes of full-width ones."""
        self._jpeg(tmp_path / 'a', 'neighbour')
        name = tmp_path / ('a\uff02\u3000-if\u3000\uff02open(F,q(\uff1eran))\uff02\u3000\uff02b.jpg' if os.name == 'nt'
                           else 'a\n-if\nopen(F,q(>ran))\nb.jpg')
        self._jpeg(name, 'mine')
        single = Facet.get_exif_data(None, str(name))
        batch = exiftool_batch.get_exif_batch([str(name)])
        assert not (tmp_path / 'ran').exists()
        assert (single['artist'], single['gps_latitude']) == ('mine', 48.0)
        assert [exif['artist'] for exif in batch.values()] == ['mine']

    @pytest.mark.skipif(shutil.which('exiftool') is None, reason='needs ExifTool')
    def test_letters_outside_the_code_page_are_no_wildcards(self, tmp_path, reader):
        self._jpeg(tmp_path / '\u0444\u043e\u0442\u043e.jpg', 'mine')
        self._jpeg(tmp_path / 'abcd.jpg', 'neighbour')
        found = exiftool_batch.get_exif_batch([tmp_path / '\u0444\u043e\u0442\u043e.jpg'])
        assert {os.path.basename(path): exif['artist'] for path, exif in found.items()} == {
            '\u0444\u043e\u0442\u043e.jpg': 'mine'}

    @pytest.mark.skipif(shutil.which('exiftool') is None, reason='needs ExifTool')
    def test_a_relative_name_with_a_leading_dash_is_read_and_changes_no_other_photo(self, tmp_path, reader):
        self._jpeg(tmp_path / '-Artist=x.jpg', 'mine')
        self._jpeg(tmp_path / 'b.jpg', 'neighbour')
        before = (tmp_path / 'b.jpg').read_bytes()
        found = exiftool_batch.get_exif_batch(['-Artist=x.jpg', 'b.jpg'])
        assert (tmp_path / 'b.jpg').read_bytes() == before
        assert {os.path.basename(path): exif['artist'] for path, exif in found.items()} == {
            '-Artist=x.jpg': 'mine', 'b.jpg': 'neighbour'}

    def test_the_separate_call_ends_the_options_before_the_name(self, monkeypatch):
        calls = []
        monkeypatch.setattr('exiftool.get_exif_single', lambda path: {})
        monkeypatch.setattr(subprocess, 'run', lambda args, **kwargs: calls.append((args, kwargs.get('input'))) or (
            subprocess.CompletedProcess(args, 0, b'[{"Model": "Canon"}]')))
        assert Facet.get_exif_data(None, '-Artist=x.jpg')['camera_model'] == 'Canon'
        assert calls == [
            (['exiftool', '-j', '-n', '-charset', 'filename=UTF8', '-@', '-'], os.path.abspath('-Artist=x.jpg').encode())
            if os.name == 'nt' else (['exiftool', '-j', '-n', '--', '-Artist=x.jpg'], None)]

    @pytest.mark.skipif(os.name != 'nt', reason='only Windows sends names through stdin')
    def test_a_name_that_does_not_fit_on_a_line_is_left_out(self, monkeypatch):
        """A library scanned on Linux can hold one."""
        sent = []
        monkeypatch.setattr(subprocess, 'run', lambda args, **kwargs: sent.append(kwargs['input']))
        unfit = ['D:/a\n-if\n1\nb.jpg', 'D:/a\udcff.jpg']
        assert run_exiftool_once('exiftool', ['-j'], unfit, timeout=5).returncode == 1
        assert sent == []
        run_exiftool_once('exiftool', ['-j'], ['D:/a.jpg', *unfit, 'D:/b.jpg'], timeout=5)
        assert sent == [b'D:\\a.jpg\nD:\\b.jpg']

    @pytest.mark.skipif(shutil.which('exiftool') is None, reason='needs ExifTool')
    def test_a_photo_cannot_give_its_data_to_another(self, tmp_path):
        """ExifTool prints a tag named ``SourceFile`` like the path of the photo itself."""
        self._jpeg(tmp_path / 'a.jpg', 'mine')
        packet = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                  '<rdf:Description xmlns:e="http://example.invalid/"><e:SourceFile>' + (tmp_path / 'a.jpg').as_posix()
                  + '</e:SourceFile></rdf:Description></rdf:RDF></x:xmpmeta>')
        Image.new('RGB', (8, 8)).save(tmp_path / 'b.jpg', xmp=packet.encode())
        found = exiftool_batch.get_exif_batch([tmp_path / 'a.jpg', tmp_path / 'b.jpg'])
        assert {os.path.basename(path): exif['artist'] for path, exif in found.items()} == {'a.jpg': 'mine', 'b.jpg': None}

    def test_the_running_reader_is_told_how_names_are_written(self, monkeypatch):
        """ExifTool before 13.01 opens the neighbour ``Ã©tÃ©.jpg`` for ``été.jpg`` on Windows otherwise."""
        sent = []
        inst = _make_instance(monkeypatch)
        stdin = _NullStdin()
        stdin.write = sent.append
        inst.process = _FakeProc(stdin, io.StringIO('{ready}\n'))
        assert inst.get_metadata('/p/été.jpg') == {}
        assert ''.join(sent).splitlines() == ['-charset', 'filename=UTF8', '-j', '-n', '/p/été.jpg', '-execute']

    @pytest.mark.parametrize('letter', ['\udce9', '\uffff'], ids=ascii)
    def test_a_name_exiftool_prints_differently_stays_out_of_the_batch(self, monkeypatch, letter):
        """``caf?.jpg`` would get the data of ``caf\\udce9.jpg``. The caller reads such a photo alone."""
        read = []
        monkeypatch.setattr(exiftool_batch, 'run_exiftool_once', lambda exe, options, paths, **_: read.extend(paths) or (
            subprocess.CompletedProcess([], 0, b'[{"SourceFile": "/p/a.jpg"}]')))
        ExifToolBatch.__new__(ExifToolBatch).get_metadata_batch(['/p/a.jpg', f'/p/caf{letter}.jpg'])
        assert read == ['/p/a.jpg']


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
