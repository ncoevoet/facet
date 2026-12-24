"""What an export into the original file must not damage, and what must not block it.

ExifTool stores IPTC text as Latin unless the block declares UTF-8, and turns every
other letter into a question mark. A killed ExifTool leaves a temporary file beside
its target, and refuses that target for as long as the file is there.
"""
import os
import subprocess
import time

import pytest
from PIL import Image

from processing import xmp_export
from processing.xmp_export import (
    XmpRating, _iptc_takes_any_text, _iptc_text_args, _remove_stale_temp, _undamaged_iptc, write_metadata,
)
from tests._sidecar_helpers import needs_exiftool, read_tags, set_tags
from tests.conftest import symlink_or_skip

NAMES = ['北京湖', 'Москва', 'café']


@pytest.fixture()
def photo(tmp_path):
    path = str(tmp_path / 'p.jpg')
    Image.new('RGB', (16, 16), 'red').save(path)
    return path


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

    def _args(self, monkeypatch, answer, declared=False):
        asked = []
        monkeypatch.setattr(xmp_export, '_iptc_takes_any_text', lambda *a, **k: asked.append(k) or answer)
        return _iptc_text_args(list(self.ARGS), 'p.jpg', 'exiftool', timeout=5, declared=declared), asked

    def test_a_block_that_takes_any_text_is_declared_utf8(self, monkeypatch):
        args, asked = self._args(monkeypatch, True)
        assert args == [*self.ARGS, '-IPTC:CodedCharacterSet=UTF8']
        assert asked == [{'replaced': {'Keywords', 'Caption-Abstract'}, 'timeout': 5}]

    def test_a_block_that_declares_utf8_is_not_read_again(self, monkeypatch):
        args, asked = self._args(monkeypatch, False, declared=True)
        assert args == [*self.ARGS, '-IPTC:CodedCharacterSet=UTF8'] and asked == []

    def test_a_block_with_older_latin_text_takes_only_what_latin_holds(self, monkeypatch):
        assert self._args(monkeypatch, False)[0] == [
            '-XMP-dc:Subject=Москва', '-IPTC:Keywords=', '-IPTC:Keywords=café', '-IPTC:Caption-Abstract=']

    def test_text_that_latin_holds_asks_nothing(self, monkeypatch):
        monkeypatch.setattr(xmp_export, '_iptc_takes_any_text', lambda *a, **k: pytest.fail('read for nothing'))
        args = ['-IPTC:Keywords=', '-IPTC:Keywords=café €', '-XMP-dc:Subject=Москва']
        assert _iptc_text_args(list(args), 'p.jpg', 'exiftool', timeout=5, declared=False) == args


class TestABlockThatCannotBeRead:
    @pytest.mark.parametrize('answer', [
        subprocess.CompletedProcess([], 1, '', 'no'), subprocess.CompletedProcess([], 0, '[{"Error": "x"}]', ''),
        subprocess.CompletedProcess([], 0, 'not json', ''), subprocess.TimeoutExpired('exiftool', 5), OSError('gone')])
    def test_it_is_never_declared_utf8(self, monkeypatch, answer):
        def run(*args, **kwargs):
            if isinstance(answer, Exception):
                raise answer
            return answer
        monkeypatch.setattr(xmp_export, 'run_exiftool_process', run)
        monkeypatch.setattr(xmp_export, '_exiftool_config', lambda: 'config')
        assert _iptc_takes_any_text('p.jpg', 'exiftool', replaced=set(), timeout=5) is False

    def test_what_the_write_replaces_does_not_count(self, monkeypatch):
        block = '[{"SourceFile": "Été/p.jpg", "Keywords": ["café"], "Caption-Abstract": "Été", "By-line": "Jose"}]'
        monkeypatch.setattr(xmp_export, 'run_exiftool_process', lambda *a, **k: subprocess.CompletedProcess([], 0, block, ''))
        monkeypatch.setattr(xmp_export, '_exiftool_config', lambda: 'config')
        assert _iptc_takes_any_text('p.jpg', 'exiftool', replaced={'Keywords', 'Caption-Abstract'}, timeout=5) is True
        assert _iptc_takes_any_text('p.jpg', 'exiftool', replaced={'Keywords'}, timeout=5) is False


@needs_exiftool
class TestEmbeddedText:
    def test_names_outside_western_european_reach_iptc_whole(self, photo):
        _embed(photo, tags=NAMES, caption='Озеро в Пекине')
        iptc = read_tags(photo, '-IPTC:all')
        assert iptc['Keywords'] == NAMES and iptc['Caption-Abstract'] == 'Озеро в Пекине'
        assert iptc['CodedCharacterSet'] == 'UTF8'

    def test_plain_text_already_there_is_kept(self, photo):
        set_tags(photo, '-IPTC:By-line=Jose Munoz', '-IPTC:Keywords=lake')
        _embed(photo, tags=NAMES)
        iptc = read_tags(photo, '-IPTC:all')
        assert iptc['By-line'] == 'Jose Munoz' and iptc['Keywords'] == ['lake', *NAMES]

    def test_older_latin_text_is_not_reread_as_utf8(self, photo):
        set_tags(photo, '-IPTC:By-line=José Muñoz')
        _embed(photo, tags=NAMES, caption='Озеро')
        iptc = read_tags(photo, '-IPTC:all')
        assert iptc['By-line'] == 'José Muñoz' and 'CodedCharacterSet' not in iptc
        assert iptc['Keywords'] == 'café' and 'Caption-Abstract' not in iptc
        assert read_tags(photo, '-XMP-dc:Subject')['Subject'] == NAMES

    def test_a_caption_latin_cannot_hold_takes_the_older_one_out(self, photo):
        set_tags(photo, '-IPTC:By-line=José Muñoz', '-IPTC:Caption-Abstract=Old caption')
        _embed(photo, caption='Озеро')
        iptc = read_tags(photo, '-IPTC:all', '-XMP-dc:Description')
        assert 'Caption-Abstract' not in iptc and iptc['Description'] == 'Озеро' and iptc['By-line'] == 'José Muñoz'

    def test_an_accented_name_of_an_earlier_export_keeps_no_other_out(self, photo):
        _embed(photo, tags=['café'], caption='Été à la plage')
        _embed(photo, tags=['café', 'Москва'], caption='Озеро')
        iptc = read_tags(photo, '-IPTC:all')
        assert iptc['Keywords'] == ['café', 'Москва'] and iptc['Caption-Abstract'] == 'Озеро'
        assert iptc['CodedCharacterSet'] == 'UTF8'

    def test_a_photo_under_an_accented_folder_takes_them(self, tmp_path):
        os.mkdir(tmp_path / 'Été')
        path = str(tmp_path / 'Été' / 'p.jpg')
        Image.new('RGB', (16, 16), 'red').save(path)
        _embed(path, tags=NAMES)
        assert read_tags(path, '-IPTC:Keywords')['Keywords'] == NAMES

    def test_a_block_that_declares_utf8_takes_them(self, photo):
        set_tags(photo, '-IPTC:CodedCharacterSet=UTF8', '-IPTC:By-line=José Muñoz')
        _embed(photo, tags=NAMES)
        iptc = read_tags(photo, '-IPTC:all')
        assert iptc['By-line'] == 'José Muñoz' and iptc['Keywords'] == NAMES

    def test_names_an_older_export_damaged_do_not_join_the_keywords(self, photo):
        set_tags(photo, *(f'-XMP-dc:Subject={name}' for name in NAMES), *(f'-IPTC:Keywords={name}' for name in NAMES))
        assert read_tags(photo, '-IPTC:Keywords')['Keywords'] == ['???', '??????', 'café']
        _embed(photo, tags=NAMES)
        assert read_tags(photo, '-XMP-dc:Subject')['Subject'] == NAMES
        assert read_tags(photo, '-IPTC:Keywords')['Keywords'] == NAMES

    def test_a_second_export_changes_nothing(self, photo):
        _embed(photo, tags=NAMES)
        first = read_tags(photo, '-IPTC:all', '-XMP-dc:Subject')
        _embed(photo, tags=NAMES)
        assert read_tags(photo, '-IPTC:all', '-XMP-dc:Subject') == first


class TestLeftoverTemporaryFile:
    def _leftover(self, target, age):
        if not os.path.exists(target):
            with open(target, 'wb') as handle:
                handle.write(b'the file')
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

    def test_the_only_copy_exiftool_left_stays(self, tmp_path):
        temp = self._leftover(str(tmp_path / 'p.jpg.xmp'), 3600)
        os.remove(tmp_path / 'p.jpg.xmp')
        _remove_stale_temp(str(tmp_path / 'p.jpg.xmp'), 60)
        assert os.path.exists(temp)

    def test_a_folder_of_that_name_stays(self, tmp_path):
        os.mkdir(tmp_path / 'a.jpg_exiftool_tmp')
        (tmp_path / 'a.jpg').write_bytes(b'the file')
        for name in ('a.jpg', 'none.jpg'):
            _remove_stale_temp(str(tmp_path / name), 0)
        assert os.path.isdir(tmp_path / 'a.jpg_exiftool_tmp')

    def test_a_link_of_that_name_stays(self, tmp_path):
        old = self._leftover(str(tmp_path / 'kept'), 3600)
        symlink_or_skip(tmp_path / 'b.jpg_exiftool_tmp', old)
        (tmp_path / 'b.jpg').write_bytes(b'the file')
        _remove_stale_temp(str(tmp_path / 'b.jpg'), 0)
        assert os.path.islink(tmp_path / 'b.jpg_exiftool_tmp') and os.path.exists(old)

    @needs_exiftool
    @pytest.mark.parametrize('embed', [False, True])
    def test_the_photo_exports_again(self, photo, embed):
        write_metadata(photo, XmpRating(star_rating=1), embed_original=embed)
        temps = [self._leftover(photo + '.xmp', 3600)] + ([self._leftover(photo, 3600)] if embed else [])
        result = write_metadata(photo, XmpRating(star_rating=3), embed_original=embed)
        assert result['ok'] and not any(os.path.exists(temp) for temp in temps)
        assert read_tags(photo + '.xmp', '-XMP:Rating')['Rating'] == 3
        assert read_tags(photo, '-XMP:Rating').get('Rating') == (3 if embed else None)

    @needs_exiftool
    def test_a_recent_one_still_refuses_the_export(self, photo):
        write_metadata(photo, XmpRating(star_rating=1))
        temp = self._leftover(photo + '.xmp', 0)
        with pytest.raises(RuntimeError, match='Temporary file already exists'):
            write_metadata(photo, XmpRating(star_rating=3))
        assert os.path.exists(temp) and read_tags(photo + '.xmp', '-XMP:Rating')['Rating'] == 1
