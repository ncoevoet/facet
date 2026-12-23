"""What an export into the original file must not damage, and what must not block it.

ExifTool stores IPTC text as Latin unless the block declares UTF-8, and turns every
other letter into a question mark. A killed ExifTool leaves a temporary file beside
its target, and refuses that target for as long as the file is there.
"""
import json
import os
import subprocess
import time

import pytest
from PIL import Image

from processing import xmp_export
from processing.xmp_export import (
    XmpRating, _iptc_text_args, _remove_stale_temp, _undamaged_iptc, exiftool_available, exiftool_defective_version,
    write_metadata,
)

NAMES = ['北京湖', 'Москва', 'café']
needs_exiftool = pytest.mark.skipif(
    not exiftool_available() or exiftool_defective_version() is not None, reason='needs a safe exiftool')


@pytest.fixture()
def photo(tmp_path):
    path = str(tmp_path / 'p.jpg')
    Image.new('RGB', (16, 16), 'red').save(path)
    return path


def _set(path, *assignments):
    subprocess.run(['exiftool', '-q', '-m', '-overwrite_original', *assignments, path], check=True)


def _read(path, *tags):
    out = subprocess.run(['exiftool', '-json', *tags, path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)[0]


def _embed(path, **fields):
    return write_metadata(path, XmpRating(**fields), embed_original=True)


class TestDamagedNamesReadBack:
    def test_the_damaged_copy_of_a_name_is_left_out(self):
        assert _undamaged_iptc(['??????', 'café', '???'], ['Москва', 'café', '北京湖']) == ['café']

    def test_a_name_of_another_program_stays(self):
        assert _undamaged_iptc(['why?', '??', 'lake'], ['Москва', 'why?']) == ['why?', '??', 'lake']


class TestWhichTextGoesToIptc:
    ARGS = ['-XMP-dc:Subject=Москва', '-IPTC:Keywords=', '-IPTC:Keywords=Москва', '-IPTC:Keywords=café',
            '-IPTC:Caption-Abstract=Озеро']

    def _args(self, monkeypatch, answer):
        asked = []
        monkeypatch.setattr(xmp_export, '_iptc_takes_any_text', lambda *a, **k: asked.append(a) or answer)
        return _iptc_text_args(list(self.ARGS), 'p.jpg', 'exiftool', timeout=5), asked

    def test_a_block_that_declares_utf8_takes_everything(self, monkeypatch):
        assert self._args(monkeypatch, True)[0] == self.ARGS

    def test_a_block_of_plain_text_is_declared_utf8(self, monkeypatch):
        assert self._args(monkeypatch, None)[0] == [*self.ARGS, '-IPTC:CodedCharacterSet=UTF8']

    def test_a_block_with_older_latin_text_takes_only_what_latin_holds(self, monkeypatch):
        assert self._args(monkeypatch, False)[0] == [
            '-XMP-dc:Subject=Москва', '-IPTC:Keywords=', '-IPTC:Keywords=café']

    def test_text_that_latin_holds_asks_nothing(self, monkeypatch):
        monkeypatch.setattr(xmp_export, '_iptc_takes_any_text', lambda *a, **k: pytest.fail('read for nothing'))
        args = ['-IPTC:Keywords=', '-IPTC:Keywords=café €', '-XMP-dc:Subject=Москва']
        assert _iptc_text_args(list(args), 'p.jpg', 'exiftool', timeout=5) == args


@needs_exiftool
class TestEmbeddedText:
    def test_names_outside_western_european_reach_iptc_whole(self, photo):
        _embed(photo, tags=NAMES, caption='Озеро в Пекине')
        iptc = _read(photo, '-IPTC:all')
        assert iptc['Keywords'] == NAMES and iptc['Caption-Abstract'] == 'Озеро в Пекине'
        assert iptc['CodedCharacterSet'] == 'UTF8'

    def test_plain_text_already_there_is_kept(self, photo):
        _set(photo, '-IPTC:By-line=Jose Munoz', '-IPTC:Keywords=lake')
        _embed(photo, tags=NAMES)
        iptc = _read(photo, '-IPTC:all')
        assert iptc['By-line'] == 'Jose Munoz' and iptc['Keywords'] == ['lake', *NAMES]

    def test_older_latin_text_is_not_reread_as_utf8(self, photo):
        _set(photo, '-IPTC:By-line=José Muñoz')
        _embed(photo, tags=NAMES, caption='Озеро')
        iptc = _read(photo, '-IPTC:all')
        assert iptc['By-line'] == 'José Muñoz' and 'CodedCharacterSet' not in iptc
        assert iptc['Keywords'] == 'café' and 'Caption-Abstract' not in iptc
        assert _read(photo, '-XMP-dc:Subject')['Subject'] == NAMES

    def test_a_block_that_declares_utf8_takes_them(self, photo):
        _set(photo, '-IPTC:CodedCharacterSet=UTF8', '-IPTC:By-line=José Muñoz')
        _embed(photo, tags=NAMES)
        iptc = _read(photo, '-IPTC:all')
        assert iptc['By-line'] == 'José Muñoz' and iptc['Keywords'] == NAMES

    def test_names_an_older_export_damaged_do_not_join_the_keywords(self, photo):
        _set(photo, *(f'-XMP-dc:Subject={name}' for name in NAMES), *(f'-IPTC:Keywords={name}' for name in NAMES))
        assert _read(photo, '-IPTC:Keywords')['Keywords'] == ['???', '??????', 'café']
        _embed(photo, tags=NAMES)
        assert _read(photo, '-XMP-dc:Subject')['Subject'] == NAMES
        assert _read(photo, '-IPTC:Keywords')['Keywords'] == 'café'

    def test_a_second_export_changes_nothing(self, photo):
        _embed(photo, tags=NAMES)
        first = _read(photo, '-IPTC:all', '-XMP-dc:Subject')
        _embed(photo, tags=NAMES)
        assert _read(photo, '-IPTC:all', '-XMP-dc:Subject') == first


class TestLeftoverTemporaryFile:
    def _leftover(self, target, age):
        temp = target + '_exiftool_tmp'
        with open(temp, 'wb') as handle:
            handle.write(b'half a file')
        then = time.time() - age
        os.utime(temp, (then, then))
        return temp

    def test_one_older_than_the_timeout_is_removed(self, tmp_path):
        temp = self._leftover(str(tmp_path / 'p.jpg'), 120)
        _remove_stale_temp(str(tmp_path / 'p.jpg'), 60)
        assert not os.path.exists(temp)

    def test_one_a_running_exiftool_may_own_stays(self, tmp_path):
        temp = self._leftover(str(tmp_path / 'p.jpg'), 5)
        _remove_stale_temp(str(tmp_path / 'p.jpg'), 60)
        assert os.path.exists(temp)

    def test_a_folder_or_a_link_of_that_name_stays(self, tmp_path):
        os.mkdir(tmp_path / 'a.jpg_exiftool_tmp')
        os.symlink(tmp_path / 'kept', tmp_path / 'b.jpg_exiftool_tmp')
        for name in ('a.jpg', 'b.jpg', 'none.jpg'):
            _remove_stale_temp(str(tmp_path / name), 0)
        assert os.path.isdir(tmp_path / 'a.jpg_exiftool_tmp') and os.path.islink(tmp_path / 'b.jpg_exiftool_tmp')

    @needs_exiftool
    @pytest.mark.parametrize('embed', [False, True])
    def test_the_photo_exports_again(self, photo, embed):
        write_metadata(photo, XmpRating(star_rating=1), embed_original=embed)
        temps = [self._leftover(photo + '.xmp', 3600)] + ([self._leftover(photo, 3600)] if embed else [])
        result = write_metadata(photo, XmpRating(star_rating=3), embed_original=embed)
        assert result['ok'] and not any(os.path.exists(temp) for temp in temps)
        assert _read(photo + '.xmp', '-XMP:Rating')['Rating'] == 3
        assert _read(photo, '-XMP:Rating').get('Rating') == (3 if embed else None)

    @needs_exiftool
    def test_a_recent_one_still_refuses_the_export(self, photo):
        write_metadata(photo, XmpRating(star_rating=1))
        temp = self._leftover(photo + '.xmp', 0)
        with pytest.raises(RuntimeError, match='Temporary file already exists'):
            write_metadata(photo, XmpRating(star_rating=3))
        assert os.path.exists(temp) and _read(photo + '.xmp', '-XMP:Rating')['Rating'] == 1
