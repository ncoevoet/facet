"""An export that would change nothing leaves the file alone.

The time of a sidecar, or the ``xmp:MetadataDate`` in it, is what an import takes as
the time of the review. A write that changes no review must not renew either, and a
write that changes nothing at all must not happen.
"""
import os

import pillow_heif
import pytest
from PIL import Image

from processing import xmp_export
from processing.xmp_export import (
    FaceRegion, XmpRating, export_sidecars, newest_sidecar, preview_metadata_write, write_metadata,
)
from processing.xmp_import import import_sidecars
from tests._sidecar_helpers import needs_exiftool, read_tags, set_tags
from tests.test_camera_dates_xmp import CORRECTED, FOREIGN_DATES, RESET
from tests.test_sidecar_unreviewed import OLD, accounts, library  # noqa: F401

LONG_AGO = 1_500_000_000
FACE = FaceRegion('Dana', 0.4, 0.3, 0.123457, 0.2, 40, 30)
EVERYTHING = {
    'star_rating': 4, 'is_favorite': True, 'tags': ['harbor', 'True'], 'ai_tags': ['harbor'],
    'manual_tags': ['True'], 'hierarchy_paths': ['Places|Coast'], 'caption': 'A "quiet" day\nat <sea> & shore',
    'category': 'landscape', 'person_names': ['Dana'], 'regions': [FACE],
    'date_taken': '2024:05:06 07:08:09', 'date_manually_set': True,
    'gps_latitude': -33.8567844, 'gps_longitude': -0.1277583, 'gps_manually_set': True,
}
CHANGES = {
    'stars': {'star_rating': 3}, 'label': {'is_favorite': False}, 'keyword': {'tags': ['harbor', 'False']},
    'path': {'hierarchy_paths': ['Places|Port']}, 'caption': {'caption': 'Another day'},
    'face': {'regions': [FACE, FaceRegion('Eli', 0.7, 0.3, 0.1, 0.2, 40, 30)]},
    'face_moved': {'regions': [FaceRegion('Dana', 0.41, 0.3, 0.123457, 0.2, 40, 30)]},
    'no_face': {'regions': []}, 'date': {'date_taken': '2024:05:06 07:08:10'},
    'place': {'gps_latitude': -33.85678}, 'place_removed': {'gps_latitude': None, 'gps_longitude': None},
    'hemisphere': {'gps_latitude': 33.8567844},
}
CORRECTIONS = [CORRECTED, {**CORRECTED, 'date_taken': '2024:12:20 21:05:00'}, RESET]


def _age(path, seconds=0):
    os.utime(path, (LONG_AGO + seconds, LONG_AGO + seconds))


def _state(path):
    with open(path, 'rb') as handle:
        return handle.read(), os.stat(path).st_mtime


def _picture(folder, extension='.jpg'):
    path = str(folder / f'photo{extension}')
    image = Image.new('RGB', (40, 30))
    (pillow_heif.from_pillow(image) if extension == '.heic' else image).save(path)
    return path


@needs_exiftool
class TestWithExifTool:
    def test_a_second_export_leaves_the_sidecar_and_the_original(self, tmp_path):
        photo = _picture(tmp_path)
        first = write_metadata(photo, XmpRating(**EVERYTHING), embed_original=True)
        assert first['unchanged'] is False and first['embedded'] == photo
        files = (photo, photo + '.xmp')
        for path in files:
            _age(path)
        before = [_state(path) for path in files]
        again = write_metadata(photo, XmpRating(**EVERYTHING), embed_original=True)
        assert again['unchanged'] is True and again['embedded'] is None
        assert [_state(path) for path in files] == before

    @pytest.mark.parametrize('change', CHANGES)
    def test_every_single_change_is_written_to_both_files(self, tmp_path, change):
        photo = _picture(tmp_path)
        write_metadata(photo, XmpRating(**EVERYTHING), embed_original=True)
        before = [_state(path)[0] for path in (photo, photo + '.xmp')]
        rating = XmpRating(**{**EVERYTHING, **CHANGES[change]})
        assert write_metadata(photo, rating, embed_original=True)['unchanged'] is False
        assert all(_state(path)[0] != old for path, old in zip((photo, photo + '.xmp'), before))
        assert write_metadata(photo, rating, embed_original=True)['unchanged'] is True

    @pytest.mark.parametrize('foreign', [None, *FOREIGN_DATES])
    def test_a_corrected_capture_time_is_written_once(self, tmp_path, foreign):
        photo = _picture(tmp_path)
        write_metadata(photo, XmpRating(star_rating=1), embed_original=True)
        set_tags(photo, '-EXIF:DateTimeOriginal=2024:12:20 21:00:10')
        for path in (photo, photo + '.xmp') if foreign else ():
            set_tags(path, f'-XMP-exif:DateTimeOriginal={foreign}', f'-XMP-photoshop:DateCreated={foreign}')
        for row in CORRECTIONS:
            rating = XmpRating.from_row({**row, 'star_rating': 1})
            first = write_metadata(photo, rating, embed_original=True)
            assert first['unchanged'] is False and first['embedded'] == photo
            again = write_metadata(photo, rating, embed_original=True)
            assert again['unchanged'] is True and again['embedded'] is None

    @pytest.mark.parametrize('extension', ['.jpg', '.tif', '.png', '.heic'])
    def test_letters_that_iptc_must_declare_are_compared_too(self, tmp_path, extension):
        photo = _picture(tmp_path, extension)
        rating = XmpRating(star_rating=2, tags=['море', '港口', 'x' * 90], caption='Тихий день')
        assert write_metadata(photo, rating, embed_original=True)['embedded'] == photo
        again = write_metadata(photo, rating, embed_original=True)
        assert again['unchanged'] is True and again['embedded'] is None

    @pytest.mark.parametrize('caption', ['true', 'FALSE', '1.50'])
    def test_a_caption_that_reads_as_another_type_is_compared_as_text(self, tmp_path, caption):
        photo = _picture(tmp_path)
        write_metadata(photo, XmpRating(caption=caption), embed_original=True)
        assert write_metadata(photo, XmpRating(caption=caption), embed_original=True)['unchanged'] is True
        assert write_metadata(photo, XmpRating(caption='no'), embed_original=True)['unchanged'] is False

    def test_only_the_file_that_differs_is_written(self, tmp_path):
        photo = _picture(tmp_path)
        rating = XmpRating(**EVERYTHING)
        write_metadata(photo, rating, embed_original=True)
        os.remove(photo + '.xmp')
        _age(photo)
        before = _state(photo)
        again = write_metadata(photo, rating, embed_original=True)
        assert again['unchanged'] is False and again['embedded'] is None
        assert _state(photo) == before and read_tags(photo + '.xmp', '-XMP-xmp:Rating')['Rating'] == 4

    def test_a_value_another_program_changed_is_written_again(self, tmp_path):
        photo = _picture(tmp_path)
        rating = XmpRating(**EVERYTHING)
        write_metadata(photo, rating)
        set_tags(photo + '.xmp', '-XMP-xmp:Rating=1')
        assert write_metadata(photo, rating)['unchanged'] is False
        assert read_tags(photo + '.xmp', '-XMP-xmp:Rating')['Rating'] == 4

    @pytest.mark.parametrize('fields,embed', [
        ({'tags': ['harbor'], 'manual_tags': []}, False), ({'tags': ['море'], 'manual_tags': []}, True)])
    def test_one_read_per_file_and_no_write_for_an_unchanged_photo(self, tmp_path, monkeypatch, fields, embed):
        photo = _picture(tmp_path)
        rating = XmpRating(**{**EVERYTHING, **fields})
        write_metadata(photo, rating, embed_original=embed)
        commands = []
        run = xmp_export.run_exiftool_process
        monkeypatch.setattr(xmp_export, 'run_exiftool_process',
                            lambda args, **kwargs: commands.append(args) or run(args, **kwargs))
        write_metadata(photo, rating, embed_original=embed)
        assert ['-struct' in args for args in commands] == [True] * (1 + embed)

    def test_the_preview_says_so(self, tmp_path):
        photo = _picture(tmp_path)
        assert preview_metadata_write(photo, XmpRating(star_rating=4))['unchanged'] is False
        write_metadata(photo, XmpRating(star_rating=4))
        assert preview_metadata_write(photo, XmpRating(star_rating=4))['unchanged'] is True
        assert preview_metadata_write(photo, XmpRating(star_rating=5))['unchanged'] is False

    def test_an_account_without_a_review_does_not_make_an_editors_rating_new(self, library, accounts):  # noqa: F811
        library.write_sidecar(2, date=None)
        _age(library.sidecar)
        library.conn.execute("UPDATE photos SET tags='harbor'")
        library.conn.commit()
        library.rate(user='bob', star_rating=5)
        for _ in range(2):
            export_sidecars(library.conn, user_id='alice')
            assert os.stat(library.sidecar).st_mtime == LONG_AGO
        assert read_tags(library.sidecar, '-XMP-dc:Subject')['Subject'] == 'harbor'
        import_sidecars(library.conn, user_id='bob')
        assert library.review('bob')[0] == 5

    def test_a_write_that_changes_no_review_keeps_its_date(self, library):  # noqa: F811
        library.write_sidecar(4)
        library.rate(star_rating=4)
        library.conn.execute("UPDATE photos SET tags='harbor'")
        assert export_sidecars(library.conn)['written'] == 1
        set_tags(library.sidecar, f'-XMP-xmp:MetadataDate={OLD}')
        library.conn.execute("UPDATE photos SET tags='harbor,boat'")
        assert export_sidecars(library.conn)['written'] == 1
        held = read_tags(library.sidecar, '-XMP-xmp:MetadataDate', '-XMP-dc:Subject')
        assert held['MetadataDate'].startswith('2020') and held['Subject'] == ['harbor', 'boat']

    def test_a_changed_review_renews_the_date_of_the_file(self, library, accounts):  # noqa: F811
        library.write_sidecar(2, date=OLD)
        library.rate(user='bob', star_rating=1)
        library.rate(user='alice', star_rating=5)
        assert export_sidecars(library.conn, user_id='alice')['written'] == 1
        assert not read_tags(library.sidecar, '-XMP-xmp:MetadataDate')['MetadataDate'].startswith('2020')
        library.conn.execute("UPDATE photo_metadata_edits SET changed_at='2024' || substr(changed_at, 5) WHERE user_id='bob'")
        library.conn.commit()
        import_sidecars(library.conn, user_id='bob')
        assert library.review('bob')[0] == 5

    def test_a_file_without_a_date_gets_none(self, library):  # noqa: F811
        library.write_sidecar(2, date=None)
        _age(library.sidecar)
        library.rate(star_rating=5)
        export_sidecars(library.conn)
        assert 'MetadataDate' not in read_tags(library.sidecar, '-XMP-xmp:MetadataDate')
        assert os.stat(library.sidecar).st_mtime > LONG_AGO

    def test_stars_from_a_new_score_do_not_renew_an_editors_label(self, library):  # noqa: F811
        library.write_sidecar(None, 'Green')
        library.score(9.5)
        export_sidecars(library.conn, derive_stars=True)
        held = read_tags(library.sidecar, '-XMP-xmp:MetadataDate', '-XMP-xmp:Rating')
        assert held['Rating'] == 5 and held['MetadataDate'].startswith('2020')

    @pytest.mark.parametrize('held', [
        {'rating': 2, 'score': 4}, {'rating': 4, 'label': 'Yellow', 'score': 4}, {'rating': 4, 'label': 'Green', 'score': 5}])
    @pytest.mark.parametrize('date', [OLD, None])
    def test_score_stars_that_go_do_not_make_another_review_new(self, library, held, date):  # noqa: F811
        library.write_sidecar(**held, date=date)
        _age(library.sidecar)
        assert export_sidecars(library.conn)['written'] == 1
        after = read_tags(library.sidecar, '-XMP-xmp:MetadataDate', '-XMP-xmp:Rating', '-XMP-xmp:Label')
        assert (after.get('Rating'), after.get('Label')) == (
            None if held['rating'] == held['score'] else held['rating'], held.get('label'))
        assert after['MetadataDate'].startswith('2020') if date else os.stat(library.sidecar).st_mtime == LONG_AGO

    @pytest.mark.parametrize('date', [OLD, None])
    def test_score_stars_in_place_of_a_reject_taken_back_are_a_new_review(self, library, date):  # noqa: F811
        library.write_sidecar(-1, date=date, decision='undecided')
        _age(library.sidecar)
        library.score(9.5)
        library.rate(is_rejected=1)
        library.rate(is_rejected=0)
        export_sidecars(library.conn, derive_stars=True)
        after = read_tags(library.sidecar, '-XMP-xmp:MetadataDate', '-XMP-xmp:Rating')
        assert after['Rating'] == 5
        assert not after['MetadataDate'].startswith('2020') if date else os.stat(library.sidecar).st_mtime > LONG_AGO

    def test_a_rating_that_replaces_score_stars_is_a_new_review(self, library):  # noqa: F811
        library.write_sidecar(4, score=4)
        library.rate(star_rating=3)
        export_sidecars(library.conn)
        assert not read_tags(library.sidecar, '-XMP-xmp:MetadataDate')['MetadataDate'].startswith('2020')

    def test_the_summary_counts_them(self, library):  # noqa: F811
        library.rate(star_rating=3)
        assert export_sidecars(library.conn) == {
            'written': 1, 'unchanged': 0, 'embedded': 0, 'missing': 0, 'errors': 0}
        assert export_sidecars(library.conn) == {
            'written': 0, 'unchanged': 1, 'embedded': 0, 'missing': 0, 'errors': 0}


class TestTheFileAnImportReads:
    """An import reads the newer of ``<image>.xmp`` and ``<image>.facet.xmp``: that is the one exported last."""

    @pytest.fixture(autouse=True)
    def _without_exiftool(self, monkeypatch, library):  # noqa: F811
        self.own, self.exiftool = library.image + '.facet.xmp', False
        monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: self.exiftool)

    @pytest.mark.parametrize('exiftool', [False, pytest.param(True, marks=needs_exiftool)])
    @pytest.mark.parametrize('first,then,review', [
        ({'star_rating': 2}, {'star_rating': 3}, (2, 0, 0, 0)), ({}, {'is_rejected': True}, (0, 0, 0, 0))])
    def test_a_review_that_comes_back_counts_again(self, library, exiftool, first, then, review):  # noqa: F811
        for seconds, fields in enumerate((first, then)):
            _age(write_metadata(library.image, XmpRating(**fields))['sidecar'], seconds)
        assert os.path.exists(self.own)
        self.exiftool, rating = exiftool, XmpRating(**first)
        assert preview_metadata_write(library.image, rating, overwrite=True)['unchanged'] is False
        assert write_metadata(library.image, rating, overwrite=True)['unchanged'] is False
        assert write_metadata(library.image, rating, overwrite=True)['unchanged'] is True
        import_sidecars(library.conn)
        assert library.review() == review

    def test_the_same_goes_for_facets_own_file(self, library):  # noqa: F811
        for seconds, stars in enumerate((2, 3, 4)):
            _age(write_metadata(library.image, XmpRating(star_rating=stars), overwrite=stars == 4)['sidecar'], seconds)
        result = write_metadata(library.image, XmpRating(star_rating=3))
        assert result['unchanged'] is False and result['sidecar'] == self.own
        import_sidecars(library.conn)
        assert library.review()[0] == 3

    @needs_exiftool
    def test_a_refused_file_time_does_not_fail_the_export(self, library, monkeypatch, caplog):  # noqa: F811
        library.write_sidecar(2)
        _age(library.sidecar)
        _age(write_metadata(library.image, XmpRating(star_rating=3))['sidecar'], 1)

        def refuse(*_, **__):
            raise PermissionError('the drive keeps its own times')

        monkeypatch.setattr(os, 'utime', refuse)
        self.exiftool = True
        rating = XmpRating(star_rating=2, reviewed_fields=frozenset())
        assert write_metadata(library.image, rating)['unchanged'] is True
        assert self.own in caplog.text and os.stat(self.own).st_mtime == LONG_AGO + 1

    @needs_exiftool
    @pytest.mark.parametrize('date', [OLD, None])
    @pytest.mark.parametrize('reviewed', [True, False])
    def test_only_a_review_of_ones_own_makes_the_file_the_newest(self, library, date, reviewed):  # noqa: F811
        library.write_sidecar(2, date=date, decision='undecided')
        _age(library.sidecar)
        _age(write_metadata(library.image, XmpRating(star_rating=3))['sidecar'], 1)
        self.exiftool = True
        rating = XmpRating(star_rating=2, reviewed_fields=frozenset({'star_rating'} if reviewed else ()))
        for _ in range(2):
            write_metadata(library.image, rating)
        assert (os.path.getmtime(library.sidecar) > os.path.getmtime(self.own)) is reviewed
        held = read_tags(library.sidecar, '-XMP-xmp:MetadataDate').get('MetadataDate')
        assert held is None if date is None else held.startswith('2020') is not reviewed

    @pytest.mark.parametrize('exiftool', [False, pytest.param(True, marks=needs_exiftool)])
    def test_an_account_that_reviewed_nothing_does_not_make_an_old_rating_new(
            self, library, accounts, exiftool):  # noqa: F811
        library.write_sidecar(2, date=None)
        _age(library.sidecar)
        export_sidecars(library.conn, user_id='bob')
        _age(self.own, 1 if exiftool else -1)  # the file this export writes is the older one
        self.exiftool = exiftool
        library.rate('alice', star_rating=5)
        assert export_sidecars(library.conn, user_id='bob')['unchanged' if exiftool else 'written'] == 1
        import_sidecars(library.conn, user_id='alice')
        assert library.review('alice')[0] == 5
        assert os.stat(library.sidecar).st_mtime == LONG_AGO

    @needs_exiftool
    @pytest.mark.parametrize('date', [OLD, None])
    @pytest.mark.parametrize('place', [(1.0, 2.0, 0), (50.0, 60.0, 1)], ids=['taken back', 'moved'])
    def test_an_older_place_does_not_come_back(self, library, date, place):  # noqa: F811
        library.write_sidecar(2, date=date)
        _age(library.sidecar)
        self._place(library, 10.0, 20.0, 1)
        export_sidecars(library.conn)
        _age(self.own, 1)
        self._place(library, *place)
        self.exiftool = True
        export_sidecars(library.conn)
        self._place(library, None, None, 0)
        import_sidecars(library.conn)
        assert self._place(library) == (place if place[2] else (None, None, 0))
        if date is None:  # the rating of the editor keeps the only date it has
            assert os.stat(library.sidecar).st_mtime == LONG_AGO

    def test_an_editor_that_saves_later_does_not_hide_the_place(self, library):  # noqa: F811
        library.write_sidecar(2, date=None)
        self._place(library, 10.0, 20.0, 1)
        export_sidecars(library.conn)
        _age(self.own)
        assert export_sidecars(library.conn)['written'] == 1
        self._place(library, None, None, 0)
        import_sidecars(library.conn)
        assert self._place(library) == (10.0, 20.0, 1) and library.review()[0] == 2

    @needs_exiftool
    def test_embedding_does_not_change_that(self, tmp_path):
        self.exiftool = True
        photo, rating = _picture(tmp_path), XmpRating(tags=['harbor'], reviewed_fields=frozenset())
        write_metadata(photo, rating, embed_original=True)
        with open(photo + '.facet.xmp', 'w', encoding='utf-8') as handle:
            handle.write(xmp_export.build_xmp(rating))
        _age(photo + '.xmp')
        assert write_metadata(photo, rating, embed_original=True)['unchanged'] is True
        assert newest_sidecar(photo) == photo + '.xmp'
        assert os.stat(photo + '.xmp').st_mtime == LONG_AGO

    @staticmethod
    def _place(library, *values):  # noqa: F811
        if values:
            library.rate(**dict(zip(('gps_latitude', 'gps_longitude', 'gps_manually_set'), values)))
        return tuple(library.conn.execute('SELECT gps_latitude, gps_longitude, gps_manually_set FROM photos').fetchone())


class TestWithoutExifTool:
    @pytest.fixture(autouse=True)
    def _xml(self, monkeypatch):
        monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: False)

    @pytest.mark.parametrize('overwrite', [False, True])
    def test_a_second_export_leaves_the_sidecar(self, tmp_path, overwrite):
        photo = _picture(tmp_path)
        rating = XmpRating(**{**EVERYTHING, 'regions': []})
        write_metadata(photo, rating, overwrite=overwrite)
        _age(photo + '.xmp')
        before = _state(photo + '.xmp')
        assert write_metadata(photo, rating, overwrite=overwrite)['unchanged'] is True
        assert _state(photo + '.xmp') == before and not os.path.exists(photo + '.facet.xmp')

    @pytest.mark.parametrize('overwrite', [False, True])
    @pytest.mark.parametrize('foreign', [None, *FOREIGN_DATES])
    def test_a_corrected_capture_time_is_written_once(self, tmp_path, overwrite, foreign):
        photo = _picture(tmp_path)
        if foreign:
            with open(photo + '.xmp', 'w', encoding='utf-8') as handle:
                handle.write(xmp_export.build_xmp(XmpRating(star_rating=1),
                                                  xmp_export.TargetDates(created=foreign, taken=foreign)))
        for row in CORRECTIONS:
            if os.path.exists(photo + '.xmp'):
                _age(photo + '.xmp')  # not as new as a .facet.xmp written in the same moment
            rating = XmpRating.from_row({**row, 'star_rating': 1})
            for unchanged in (False, True):
                assert preview_metadata_write(photo, rating, overwrite=overwrite)['unchanged'] is unchanged
                assert write_metadata(photo, rating, overwrite=overwrite)['unchanged'] is unchanged

    def test_a_change_still_goes_to_facets_own_sidecar(self, tmp_path):
        photo = _picture(tmp_path)
        write_metadata(photo, XmpRating(star_rating=2))
        _age(photo + '.xmp')
        for expected in (False, True):
            result = write_metadata(photo, XmpRating(star_rating=3))
            assert result['unchanged'] is expected and result['sidecar'] == photo + '.facet.xmp'
        # Back to what <image>.xmp holds: the newer .facet.xmp must follow.
        assert write_metadata(photo, XmpRating(star_rating=2))['unchanged'] is False

    def test_the_preview_says_so(self, tmp_path):
        photo = _picture(tmp_path)
        write_metadata(photo, XmpRating(star_rating=2))
        assert preview_metadata_write(photo, XmpRating(star_rating=2))['unchanged'] is True
        assert preview_metadata_write(photo, XmpRating(star_rating=3))['unchanged'] is False
