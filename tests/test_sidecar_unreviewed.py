"""Ratings that meet a photo nobody reviewed in Facet, in both directions.

An import gives such a photo the stars of its sidecar whatever their age: there is
no review in Facet to protect. An export leaves the rating, label and decision that
are in the file alone: Facet has none to replace them with. A photo that was rated
and then cleared is a reviewed one, and keeps winning over an older sidecar. Stars
made from the score are nobody's rating: they are marked, never take the place of a
rating that somebody gave, and are not imported. Each field counts for itself: a
favourite says nothing about the stars.
"""
import json
import os
import sqlite3
from xml.etree import ElementTree as ET

import pytest
from PIL import Image

from api.db_helpers import REJECT_SET
from db.camera_dates import record_camera_dates
from db.schema import init_database
from processing.rating_writer import upsert_rating_state
from processing.xmp_export import (
    NS_FACET, NS_XMP, FileReview, MetadataPreconditionError, OnlyCopyLeftError, TargetDates, XmpRating,
    _review_args, _sidecar_held, build_xmp, export_sidecars, preview_metadata_write, write_metadata,
)
from processing.xmp_import import import_sidecars, parse_sidecar
from tests._sidecar_helpers import needs_exiftool, read_tags, set_tags
from tests.test_xmp_import import _attr_xmp, _elem_xmp

OLD = '2020-01-01T00:00:00Z'
SCANNED = '2024-01-01 00:00:00'
REVIEW = ('star_rating', 'is_favorite', 'is_rejected', 'is_kept')
REPLACE = {'score_to_rating': {'enabled': True, 'only_when_unrated': False}}
NOTHING = frozenset()


def write_packet(path, rating=None, label=None, date=OLD, decision=None, score=None):
    """A sidecar as another program, or an earlier export, left it."""
    text = _attr_xmp(rating, label, mdate=date)
    for name, value in (('ReviewDecision', decision), ('ScoreRating', score)):
        if value is not None:
            text = text.replace(' rdf:about=', f' facet:{name}="{value}" rdf:about=')
    with open(path, 'w', encoding='utf-8') as handle:
        handle.write(text.replace(' rdf:about=', f' xmlns:facet="{NS_FACET}" rdf:about='))


class Library:
    """One photo on disk, scanned after its sidecar was written."""

    def __init__(self, folder):
        self.image = str(folder / 'p.jpg')
        self.sidecar = self.image + '.xmp'
        with open(self.image, 'wb') as handle:
            handle.write(b'not a real picture')
        database = str(folder / 'library.db')
        init_database(database)
        self.conn = sqlite3.connect(database)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('INSERT INTO photos(path, scanned_at) VALUES (?,?)', (self.image, SCANNED))
        self.conn.commit()

    def write_sidecar(self, *args, **fields):
        write_packet(self.sidecar, *args, **fields)

    def score(self, aggregate):
        self.conn.execute('UPDATE photos SET aggregate=?', (aggregate,))
        self.conn.commit()

    def rate(self, user=None, **values):
        columns = ', '.join(values)
        if user is None:
            self.conn.execute(f"UPDATE photos SET {', '.join(f'{name}=?' for name in values)}", list(values.values()))
        else:
            self.conn.execute(
                f"INSERT INTO user_preferences(user_id, photo_path, {columns}) "
                f"VALUES (?,?{',?' * len(values)}) ON CONFLICT(user_id, photo_path) DO UPDATE SET "
                + ', '.join(f'{name}=excluded.{name}' for name in values), [user, self.image, *values.values()])
        self.conn.commit()

    def correct(self):
        """Moves the capture time three minutes on by hand, as the viewer does (CORRECTED_DATES)."""
        record_camera_dates(self.conn, [
            {'path': self.image, 'date_taken': '2024:12:20 21:00:10', 'date_manually_set': 0}])
        self.conn.execute("UPDATE photos SET date_taken='2024:12:20 21:03:10', date_manually_set=1")
        self.conn.commit()

    def use_file_date(self):
        self.conn.execute("UPDATE photos SET date_taken='2024:12:20 21:00:10', date_manually_set=0")
        self.conn.commit()

    def review(self, user=None):
        if user is None:
            row = self.conn.execute(f"SELECT {', '.join(REVIEW)} FROM photos").fetchone()
        else:
            row = self.conn.execute(
                f"SELECT {', '.join(REVIEW)} FROM user_preferences WHERE user_id=?", (user,)).fetchone()
        return tuple(value or 0 for value in row) if row else None

    def receipts(self, user=''):
        return {row['field']: (row['source'], row['source_path']) for row in self.conn.execute(
            'SELECT * FROM photo_metadata_edits WHERE user_id=?', (user,))}

    def reasons(self, stats):
        return [item['reason'] for entry in stats['entries'] for item in entry['diagnostics']]


@pytest.fixture()
def library(tmp_path):
    made = Library(tmp_path)
    yield made
    made.conn.close()


def _written(path):
    """The review fields a sidecar holds, as text: what each program reads, marked or not."""
    names = {f'{{{NS_XMP}}}Rating': 'Rating', f'{{{NS_XMP}}}Label': 'Label',
             f'{{{NS_FACET}}}ScoreRating': 'ScoreRating', f'{{{NS_FACET}}}ReviewDecision': 'ReviewDecision',
             f'{{{NS_FACET}}}Favorite': 'Favorite'}
    found = {}
    for node in ET.parse(path).iter():
        found.update({names[name]: value for name, value in node.attrib.items() if name in names})
        if node.tag in names:
            found[names[node.tag]] = node.text
    return found


@pytest.fixture()
def accounts(monkeypatch, tmp_path):
    from api import config
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {
        name: {'role': 'user', 'directories': ['/', str(tmp_path)]} for name in ('alice', 'bob')})


class TestImport:
    def test_an_unreviewed_photo_takes_the_stars_of_a_sidecar_older_than_its_scan(self, library):
        library.write_sidecar(4, 'Yellow')
        stats = import_sidecars(library.conn)
        assert library.review() == (4, 1, 0, 0)
        assert stats['updated'] == 1 and stats['older_than_scan'] == 0
        assert 'older_than_scan' not in library.reasons(stats)

    def test_a_reject_written_by_another_program_arrives_too(self, library):
        library.write_sidecar(-1)
        import_sidecars(library.conn)
        assert library.review() == (0, 0, 1, 0)

    def test_the_import_leaves_a_receipt_and_a_second_one_changes_nothing(self, library):
        library.write_sidecar(4)
        import_sidecars(library.conn)
        receipt = {'star_rating': ('xmp', library.sidecar)}
        assert library.receipts() == receipt
        again = import_sidecars(library.conn)
        assert again['updated'] == 0 and again['unchanged'] == 1
        assert library.review() == (4, 0, 0, 0)
        assert library.receipts() == receipt

    def test_a_later_scan_does_not_bring_the_refusal_back(self, library):
        library.write_sidecar(None, date=OLD)
        assert import_sidecars(library.conn)['updated'] == 0
        library.conn.execute("UPDATE photos SET scanned_at='2026-01-01 00:00:00'")
        library.write_sidecar(3)
        assert import_sidecars(library.conn)['updated'] == 1
        library.conn.execute("UPDATE photos SET scanned_at='2099-01-01 00:00:00'")
        library.write_sidecar(2, date='2098-01-01T00:00:00Z')
        stats = import_sidecars(library.conn)
        assert stats['updated'] == 1 and stats['older_than_scan'] == 0
        assert library.review() == (2, 0, 0, 0)

    def test_a_photo_rated_then_cleared_wins_over_an_older_sidecar(self, library):
        library.write_sidecar(4)
        library.rate(star_rating=5)
        library.rate(star_rating=0)
        stats = import_sidecars(library.conn)
        assert library.review() == (0, 0, 0, 0)
        assert stats['conflicts'] == 1 and library.reasons(stats) == ['newer_local_edit']

    def test_a_reviewed_photo_without_an_edit_time_is_still_protected_and_counted(self, library):
        library.rate(star_rating=5)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar(2)
        stats = import_sidecars(library.conn)
        assert library.review() == (5, 0, 0, 0)
        assert stats['older_than_scan'] == 1 and library.reasons(stats) == ['older_than_scan']

    def test_a_refused_sidecar_that_says_the_same_is_not_counted_as_refused(self, library):
        library.rate(star_rating=4)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar(4)
        stats = import_sidecars(library.conn)
        assert library.review() == (4, 0, 0, 0)
        assert stats['older_than_scan'] == 0 and stats['unchanged'] == 1

    def test_a_refused_keep_decision_is_counted(self, library):
        library.rate(star_rating=4)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar(4, decision='kept')
        stats = import_sidecars(library.conn)
        assert library.review() == (4, 0, 0, 0)
        assert stats['older_than_scan'] == 1 and library.reasons(stats) == ['older_than_scan']

    @pytest.mark.parametrize('decision,after', [('kept', (0, 0, 0, 1)), ('undecided', (0, 0, 0, 0))])
    def test_a_decision_alone_replaces_an_undated_reject_only_when_it_is_newer(self, library, decision, after):
        library.rate(is_rejected=1)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar(decision=decision)
        stats = import_sidecars(library.conn)
        assert library.review() == (0, 0, 1, 0)
        assert stats['older_than_scan'] == 1 and library.reasons(stats) == ['older_than_scan']
        library.write_sidecar(decision=decision, date='2025-01-01T00:00:00Z')
        import_sidecars(library.conn)
        assert library.review() == after

    @pytest.mark.parametrize('packet', [
        {'label': 'Red', 'decision': 'undecided'}, {'rating': -1, 'label': 'Yellow'},
        {'rating': 4, 'label': 'Red'}, {'rating': 4, 'label': 'Red', 'decision': 'undecided'},
    ])
    def test_a_reject_leaves_no_stars_or_favourite(self, library, packet):
        library.rate(star_rating=5)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar(**packet, date='2025-01-01T00:00:00Z')
        import_sidecars(library.conn)
        assert library.review() == (0, 0, 1, 0)

    def test_a_reject_held_in_facet_keeps_its_stars_against_an_older_sidecar(self, library):
        library.rate(star_rating=4, is_rejected=1)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar(2)
        assert import_sidecars(library.conn)['updated'] == 0
        assert library.review() == (4, 0, 1, 0)

    def test_a_reject_an_older_version_imported_with_its_stars_loses_them(self, library):
        library.write_sidecar(4, 'Red')
        import_sidecars(library.conn)
        library.rate(star_rating=4)
        library.conn.execute("UPDATE photo_metadata_edits SET source='xmp', source_path=?, source_at="
                             "(SELECT source_at FROM photo_metadata_edits WHERE field='is_rejected')", (library.sidecar,))
        assert import_sidecars(library.conn)['conflicts'] == 0
        assert library.review() == (0, 0, 1, 0)
        library.rate(star_rating=4)
        assert library.reasons(import_sidecars(library.conn)) == ['newer_local_edit']

    def test_a_zero_nobody_gave_is_no_review(self, library):
        nothing = {'star_rating': 0, 'is_favorite': False, 'is_rejected': False, 'is_kept': False}
        library.rate(**dict.fromkeys(nothing))
        library.conn.execute('DELETE FROM photo_metadata_edits')
        upsert_rating_state(library.conn, library.image, None, **nothing)
        assert library.conn.execute('SELECT COUNT(*) FROM photo_metadata_edits').fetchone()[0] == 0
        library.rate(star_rating=5, is_favorite=1)
        upsert_rating_state(library.conn, library.image, None, **nothing)
        assert library.review() == (0, 0, 0, 0)

    def test_a_rating_that_cannot_be_read_is_not_counted_as_refused(self, library):
        library.rate(star_rating=5)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar('abc')
        stats = import_sidecars(library.conn)
        assert library.review() == (5, 0, 0, 0)
        assert stats['older_than_scan'] == 0 and 'invalid_rating' in library.reasons(stats)

    @pytest.mark.parametrize('reviewed', [False, True])
    def test_a_preview_counts_what_the_real_run_counts(self, library, reviewed):
        if reviewed:
            library.rate(star_rating=5)
            library.conn.execute('DELETE FROM photo_metadata_edits')
        library.write_sidecar(2)
        library.conn.commit()
        preview = import_sidecars(library.conn, dry_run=True)
        real = import_sidecars(library.conn)
        counts = {key: value for key, value in real.items() if isinstance(value, int) and key != 'dry_run'}
        assert {key: preview[key] for key in counts} == counts
        assert counts['older_than_scan'] == int(reviewed) and counts['updated'] == int(not reviewed)


class TestImportOfStarsMadeFromTheScore:
    def test_they_are_not_a_rating(self, library):
        library.write_sidecar(5, score=5)
        assert parse_sidecar(library.sidecar)['star_rating'] == 0
        stats = import_sidecars(library.conn)
        assert stats['updated'] == 0 and library.review() == (0, 0, 0, 0) and library.receipts() == {}

    @pytest.mark.parametrize('rating', [3, 0, -1])
    def test_a_rating_given_since_is_one(self, library, rating):
        library.write_sidecar(rating, score=5)
        assert _standard(library.sidecar)[:2] == (True, max(rating, 0))
        import_sidecars(library.conn)
        assert library.review() == (max(rating, 0), 0, int(rating < 0), 0)

    def test_the_label_and_decision_beside_them_are_imported(self, library):
        library.write_sidecar(5, 'Yellow', decision='kept', score=5)
        import_sidecars(library.conn)
        assert library.review() == (0, 1, 0, 1)

    def test_they_leave_the_stars_the_photo_has(self, library):
        """With ``only_when_unrated`` off the file holds score stars for a photo rated in Facet."""
        library.rate(star_rating=3)
        library.write_sidecar(5, date='2098-01-01T00:00:00Z', decision='undecided', score=5)
        assert import_sidecars(library.conn)['updated'] == 0
        assert library.review() == (3, 0, 0, 0)


class TestImportOfAnExportThatLeftFieldsOut:
    LATER = '2098-01-01T00:00:00Z'

    def test_an_absent_rating_leaves_the_stars_the_photo_has(self, library):
        library.rate(star_rating=3)
        library.write_sidecar(None, 'Yellow', date=self.LATER, decision='undecided')
        import_sidecars(library.conn)
        assert library.review() == (3, 1, 0, 0)

    def test_a_decision_alone_leaves_them_too(self, library):
        library.rate(star_rating=3)
        library.write_sidecar(None, date=self.LATER, decision='kept')
        import_sidecars(library.conn)
        assert library.review() == (3, 0, 0, 1)

    def test_a_cleared_rating_still_clears(self, library):
        library.rate(star_rating=3)
        library.write_sidecar(0, date=self.LATER, decision='undecided')
        import_sidecars(library.conn)
        assert library.review() == (0, 0, 0, 0)


class TestImportPerAccount:
    def test_the_importing_account_decides_not_the_columns_of_the_photo(self, library, accounts):
        library.rate(star_rating=5)
        library.rate(user='bob', star_rating=1)
        library.write_sidecar(4)
        assert import_sidecars(library.conn, user_id='alice')['updated'] == 1
        assert library.review('alice') == (4, 0, 0, 0)
        assert library.review('bob') == (1, 0, 0, 0)
        assert library.review() == (5, 0, 0, 0)
        assert library.receipts('alice') == {'star_rating': ('xmp', library.sidecar)}

    def test_a_clear_by_one_account_does_not_protect_another(self, library, accounts):
        library.rate(user='bob', star_rating=5)
        library.rate(user='bob', star_rating=0)
        library.write_sidecar(4)
        assert import_sidecars(library.conn, user_id='bob')['conflicts'] == 1
        assert library.review('bob') == (0, 0, 0, 0)
        assert import_sidecars(library.conn, user_id='alice')['updated'] == 1
        assert library.review('alice') == (4, 0, 0, 0)


def _standard(path):
    parsed = parse_sidecar(path)
    return parsed['has_rating'], parsed['star_rating'], parsed['is_favorite'], parsed['review_decision']


class TestExportWithoutExiftool:
    """The dependency-free writer replaces the whole file, so it only has to say nothing."""

    @pytest.fixture(autouse=True)
    def _no_exiftool(self, monkeypatch):
        monkeypatch.setattr('processing.xmp_export.exiftool_available', lambda: False)

    def test_an_unreviewed_photo_exports_no_rating_label_or_decision(self, library):
        assert export_sidecars(library.conn)['written'] == 1
        text = open(library.sidecar, encoding='utf-8').read()
        assert not any(name in text for name in ('xmp:Rating', 'xmp:Label', 'ReviewDecision'))
        assert 'MetadataDate' in text

    @pytest.mark.parametrize('values,expected', [
        ({'star_rating': 3}, {'Rating': '3', 'ReviewDecision': 'undecided'}),
        ({'is_favorite': 1}, {'Label': 'Yellow', 'ReviewDecision': 'undecided'}),
        ({'is_kept': 1}, {'ReviewDecision': 'kept'}),
        ({'is_rejected': 1}, {'Rating': '-1', 'Label': 'Red', 'ReviewDecision': 'rejected'}),
    ])
    def test_a_review_value_exports_its_field_and_the_decision(self, library, values, expected):
        library.rate(**values)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == expected

    def test_a_photo_rated_then_cleared_exports_the_clear(self, library):
        library.rate(star_rating=5)
        library.rate(star_rating=0)
        export_sidecars(library.conn)
        assert _standard(library.sidecar) == (True, 0, False, 'undecided')

    def test_a_favourite_taken_back_is_taken_back_in_another_library(self, library):
        library.rate(is_favorite=1)
        library.rate(is_favorite=0)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == {'ReviewDecision': 'undecided', 'Favorite': '0'}
        library.rate(is_favorite=1)
        library.conn.execute('UPDATE photo_metadata_edits SET changed_at=?', (OLD,))
        import_sidecars(library.conn)
        assert library.review() == (0, 0, 0, 0)

    def test_an_account_exports_its_own_review_only(self, library, accounts):
        library.rate(star_rating=5, is_kept=1)
        library.rate(user='bob', star_rating=2)
        export_sidecars(library.conn, user_id='alice')
        assert _standard(library.sidecar) == (False, 0, False, None)
        os.remove(library.sidecar)
        export_sidecars(library.conn, user_id='bob')
        assert _standard(library.sidecar) == (True, 2, False, 'undecided')

    def test_stars_made_from_the_score_are_written_alone(self, library):
        library.score(9.5)
        export_sidecars(library.conn, derive_stars=True)
        assert _written(library.sidecar) == {'Rating': '5', 'ScoreRating': '5'}

    def test_a_cleared_photo_gets_them_marked(self, library):
        library.rate(star_rating=5)
        library.rate(star_rating=0)
        library.score(8.5)
        export_sidecars(library.conn, derive_stars=True)
        assert _written(library.sidecar) == {'Rating': '4', 'ScoreRating': '4', 'ReviewDecision': 'undecided'}

    def test_a_lone_temporary_file_refuses_the_export(self, library):
        _lone_temp(library)
        assert export_sidecars(library.conn)['errors'] == 1
        assert not os.path.exists(library.sidecar)

    def test_a_library_without_edit_times_still_exports(self, library):
        library.conn.execute('DROP TABLE photo_metadata_edits')
        assert export_sidecars(library.conn) == {'written': 1, 'unchanged': 0, 'embedded': 0, 'missing': 0, 'errors': 0}

    def test_the_preview_shows_what_a_replaced_file_loses(self, library):
        unreviewed = XmpRating(reviewed_fields=NOTHING)
        assert preview_metadata_write(library.image, unreviewed, overwrite=True)['review'] == {}
        library.write_sidecar(4, 'Green')
        assert preview_metadata_write(library.image, unreviewed, overwrite=True)['review'] == {
            'Rating': '', 'Label': '', 'ReviewDecision': ''}

    def test_a_rating_built_by_hand_is_a_reviewed_one(self):
        assert 'xmp:Rating="0"' in build_xmp(XmpRating())
        assert 'xmp:Rating' not in build_xmp(XmpRating(reviewed_fields=NOTHING))


class TestScoreMapping:
    """``apply_score_mapping`` says where the stars come from."""

    @staticmethod
    def _fields(cfg, **values):
        return XmpRating(aggregate=9.5, **values).apply_score_mapping(cfg).review_fields()

    def test_stars_that_replace_a_rating_are_marked_too(self):
        assert self._fields(REPLACE, star_rating=2)['ScoreRating'] == '5'

    def test_a_reject_is_not_marked(self):
        fields = self._fields(REPLACE, is_rejected=True)
        assert fields['Rating'] == '-1' and 'ScoreRating' not in fields

    def test_a_rating_equal_to_the_score_is_not_marked(self):
        assert 'ScoreRating' not in self._fields({'score_to_rating': {'enabled': True}}, star_rating=5)


class TestStarsMadeFromTheScore:
    """What one write says about the rating, given the rating and the marker the file holds."""

    UNREVIEWED = XmpRating(reviewed_fields=NOTHING)
    SCORED = XmpRating(star_rating=4, reviewed_fields=NOTHING, stars_from_score=True)
    MARKED = ['-XMP:Rating=4', '-XMP-facet:ScoreRating=4']
    TAKEN_BACK = ['-XMP-facet:ScoreRating=', '-XMP:Rating=']

    @pytest.mark.parametrize('held', [(None, None), ('', None), ('0', None), ('0.0', None), ('5', '5'), ('5.0', '5')])
    def test_they_are_marked_as_facets(self, held):
        assert _review_args(self.SCORED, FileReview(*held)) == self.MARKED

    @pytest.mark.parametrize('held,args', [
        (('3', None), []), (('4', None), []), (('-1', None), []), (('unreadable', None), []),
        (('3', '5'), ['-XMP-facet:ScoreRating=']),
        ((None, None, None, True), []), (('5', '5', None, True), TAKEN_BACK)])
    def test_they_do_not_replace_a_rating_somebody_gave(self, held, args):
        assert _review_args(self.SCORED, FileReview(*held)) == args

    @pytest.mark.parametrize('field,args', [
        ('is_favorite', ['-XMP:Label=', '-XMP-facet:Favorite=0']), ('is_kept', []), ('is_rejected', []), ('star_rating', MARKED)])
    def test_only_a_rating_cleared_in_facet_gives_way_to_them(self, field, args):
        rating = XmpRating(star_rating=4, reviewed_fields=frozenset({field}), stars_from_score=True)
        assert _review_args(rating, FileReview('3')) == [*args, '-XMP-facet:ReviewDecision=undecided']

    def test_they_replace_it_when_the_score_may(self):
        rating = XmpRating(star_rating=4, reviewed_fields=NOTHING, stars_from_score=True, score_replaces_rating=True)
        assert _review_args(rating, FileReview('3')) == self.MARKED

    def test_a_cleared_photo_gets_them_with_its_empty_review(self):
        assert _review_args(XmpRating(star_rating=4, stars_from_score=True), FileReview('3')) == [
            *self.MARKED, '-XMP:Label=', '-XMP-facet:Favorite=0', '-XMP-facet:ReviewDecision=undecided']

    def test_they_are_taken_back_when_the_score_earns_none(self):
        assert _review_args(self.UNREVIEWED, FileReview('5', '5')) == self.TAKEN_BACK

    def test_a_rating_another_program_changed_since_stays(self):
        assert _review_args(self.UNREVIEWED, FileReview('3', '5')) == ['-XMP-facet:ScoreRating=']
        assert _review_args(self.UNREVIEWED, FileReview(None, '5')) == ['-XMP-facet:ScoreRating=']

    def test_a_rating_without_the_marker_is_left_alone(self):
        assert _review_args(self.UNREVIEWED, FileReview('5')) == []

    def test_a_review_replaces_them_and_removes_the_marker(self):
        reviewed = ['-XMP:Rating=2', '-XMP:Label=', '-XMP-facet:Favorite=0', '-XMP-facet:ReviewDecision=undecided']
        assert _review_args(XmpRating(star_rating=2), FileReview('5', '5')) == [*reviewed, '-XMP-facet:ScoreRating=']
        assert _review_args(XmpRating(star_rating=2), FileReview('5')) == reviewed

    @pytest.mark.parametrize('field,label,decision', [
        ('is_favorite', ['-XMP:Label=Yellow'], 'undecided'), ('is_kept', [], 'kept')])
    def test_a_favourite_or_keep_takes_them_back(self, field, label, decision):
        rating = XmpRating(aggregate=9.5, reviewed_fields=frozenset({field}), **{field: True})
        rating.apply_score_mapping({'score_to_rating': {'enabled': True}})
        assert _review_args(rating, FileReview('5', '5')) == [
            *label, f'-XMP-facet:ReviewDecision={decision}', *self.TAKEN_BACK]


@needs_exiftool
class TestEachFieldCountsForItself:
    """A photo that another program gave 4 stars and a green label."""

    @staticmethod
    def _without_values(library):
        """The flags of a photo in an older library: NULL, which the viewer turns into 0 beside a favourite or Keep."""
        library.conn.execute('UPDATE photos SET star_rating=NULL, is_favorite=NULL, is_rejected=NULL, is_kept=NULL')
        library.conn.execute('DELETE FROM photo_metadata_edits')

    @pytest.mark.parametrize('values,after,imported', [
        pytest.param({'is_favorite': 1, 'is_rejected': 0}, {'Rating': '4', 'Label': 'Yellow', 'ReviewDecision': 'undecided'},
                     (4, 1, 0, 0), id='favourite'),
        pytest.param({'is_kept': 1, 'is_rejected': 0}, {'Rating': '4', 'Label': 'Green', 'ReviewDecision': 'kept'},
                     (4, 0, 0, 1), id='kept'),
        pytest.param({'star_rating': 2}, {'Rating': '2', 'Label': 'Green', 'ReviewDecision': 'undecided'},
                     (2, 0, 0, 0), id='rated'),
        pytest.param({'is_rejected': 1}, {'Rating': '-1', 'Label': 'Red', 'ReviewDecision': 'rejected'},
                     (0, 0, 1, 0), id='rejected'),
    ])
    def test_an_export_writes_what_was_reviewed_and_the_import_agrees(self, library, values, after, imported):
        self._without_values(library)
        library.write_sidecar(4, 'Green')
        library.rate(**values)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == after
        import_sidecars(library.conn)
        assert library.review() == imported

    @pytest.mark.parametrize('values,after', [
        pytest.param({'star_rating': 2}, {'Rating': '0', 'Label': 'Green', 'ReviewDecision': 'undecided'}, id='rating'),
        pytest.param({'is_favorite': 1}, {'Rating': '4', 'ReviewDecision': 'undecided', 'Favorite': '0'}, id='favourite'),
        pytest.param({'is_kept': 1}, {'Rating': '4', 'Label': 'Green', 'ReviewDecision': 'undecided'}, id='keep'),
        pytest.param({'is_rejected': 1}, {'Rating': '0', 'ReviewDecision': 'undecided'}, id='reject'),
    ])
    def test_a_value_taken_back_in_facet_goes_from_the_file(self, library, values, after):
        library.write_sidecar(4, 'Green')
        library.rate(**values)
        export_sidecars(library.conn)
        library.rate(**dict.fromkeys(values, 0))
        export_sidecars(library.conn)
        assert _written(library.sidecar) == after

    def test_a_reject_taken_back_before_the_export_leaves_the_rating_and_label(self, library):
        self._without_values(library)
        library.write_sidecar(4, 'Green')
        library.conn.execute(f'UPDATE photos SET {REJECT_SET}')
        library.rate(is_rejected=0)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == {'Rating': '4', 'Label': 'Green', 'ReviewDecision': 'undecided'}

    def test_a_favourite_taken_back_is_taken_back_in_another_library_too(self, library):
        library.rate(is_favorite=1)
        export_sidecars(library.conn)
        library.rate(is_favorite=0)
        for _ in range(2):
            export_sidecars(library.conn)
            assert _written(library.sidecar) == {'ReviewDecision': 'undecided', 'Favorite': '0'}
        library.rate(is_favorite=1, star_rating=3)
        library.conn.execute("UPDATE photo_metadata_edits SET changed_at='2021-01-01T00:00:00Z'")
        import_sidecars(library.conn)
        assert library.review() == (3, 0, 0, 0)
        library.rate(is_favorite=1)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == {'Rating': '3', 'Label': 'Yellow', 'ReviewDecision': 'undecided'}

    @pytest.mark.parametrize('held', [None, (4,), (4, 'Green'), (4, 'Yellow')])
    def test_a_favourite_taken_back_is_marked_whatever_the_file_holds(self, library, held):
        if held:
            library.write_sidecar(*held)
        library.rate(is_favorite=1)
        library.rate(is_favorite=0)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == {
            **({'Rating': '4'} if held else {}), 'ReviewDecision': 'undecided', 'Favorite': '0'}

    @pytest.mark.parametrize('values,after', [
        ({'is_favorite': 1}, {'Rating': '0', 'Label': 'Yellow', 'ReviewDecision': 'undecided'}),
        ({'is_kept': 1}, {'Rating': '0', 'ReviewDecision': 'kept'}),
        ({'star_rating': 3}, {'Rating': '3', 'ReviewDecision': 'undecided'}),
    ])
    def test_a_reject_in_the_file_goes_when_the_photo_was_chosen_in_facet(self, library, values, after):
        """It would come back as a reject with the next import."""
        library.write_sidecar(-1, 'Red')
        library.rate(**values)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == after
        import_sidecars(library.conn)
        assert library.review() == tuple(values.get(field, 0) for field in REVIEW)


class TestTheReviewOfAnEditorsSidecar:
    """Without ExifTool, Facet's own newer file holds no review of a photo nobody reviewed."""

    @pytest.fixture(autouse=True)
    def _own_sidecar(self, monkeypatch, library):
        monkeypatch.setattr('processing.xmp_export.exiftool_available', lambda: False)
        self.own = library.image + '.facet.xmp'
        library.write_sidecar(4, 'Red')
        os.utime(library.sidecar, (1, 1))
        library.conn.execute("UPDATE photos SET tags='harbor'")
        library.conn.commit()

    def test_it_is_imported_with_its_own_date(self, library):
        export_sidecars(library.conn)
        assert os.path.exists(self.own) and _written(self.own) == {}
        stats = import_sidecars(library.conn)
        assert library.review() == (0, 0, 1, 0)
        assert 'review_from_editor_sidecar' in library.reasons(stats)
        assert {source for source in library.receipts().values()} == {('xmp', library.sidecar)}
        assert stats['entries'][0]['source']['effective_at'].startswith('2020-01-01')
        assert import_sidecars(library.conn)['updated'] == 0

    def test_an_undated_editor_file_counts_with_its_own_time(self, library):
        library.write_sidecar(4, 'Red', date=None)
        os.utime(library.sidecar, (1_600_000_000, 1_600_000_000))
        export_sidecars(library.conn)
        source = import_sidecars(library.conn)['entries'][0]['source']
        assert source['clock'] == 'file_mtime' and source['effective_at'].startswith('2020-09-13')

    def test_a_newer_review_in_facet_still_wins(self, library):
        export_sidecars(library.conn)
        library.rate(star_rating=2)
        assert import_sidecars(library.conn)['conflicts'] == 1
        assert library.review() == (2, 0, 0, 0)

    def test_a_review_in_facets_own_file_is_the_one_read(self, library):
        library.rate(star_rating=2)
        export_sidecars(library.conn)
        library.conn.execute('UPDATE photos SET star_rating=NULL')
        library.conn.execute('DELETE FROM photo_metadata_edits')
        import_sidecars(library.conn)
        assert library.review() == (2, 0, 0, 0)

    def test_an_unreadable_rating_of_the_editor_changes_nothing(self, library):
        library.write_sidecar('abc')
        os.utime(library.sidecar, (1, 1))
        export_sidecars(library.conn)
        library.rate(star_rating=3)
        library.conn.execute('DELETE FROM photo_metadata_edits')
        stats = import_sidecars(library.conn)
        assert library.review() == (3, 0, 0, 0)
        assert {'review_from_editor_sidecar', 'invalid_rating'} <= set(library.reasons(stats))

    def test_a_broken_file_of_an_editor_does_not_stop_the_import(self, library, caplog):
        export_sidecars(library.conn)
        with open(library.sidecar, 'w', encoding='utf-8') as handle:
            handle.write('not XMP')
        os.utime(library.sidecar, (1, 1))
        caplog.clear()
        stats = import_sidecars(library.conn)
        assert stats['skipped'] == 0 and library.review() == (0, 0, 0, 0)
        assert library.reasons(stats) == ['unparseable_sidecar']
        assert [library.sidecar in record.getMessage() for record in caplog.records] == [True]

    def test_no_file_of_an_editor_is_nothing_to_report(self, library, caplog):
        export_sidecars(library.conn)
        os.remove(library.sidecar)
        caplog.clear()
        assert library.reasons(import_sidecars(library.conn)) == [] and not caplog.records


@needs_exiftool
class TestExportMergesWithExiftool:
    def test_the_rating_of_another_program_survives_an_export(self, library):
        library.write_sidecar(4, 'Green')
        library.conn.execute("UPDATE photos SET tags='harbor'")
        assert export_sidecars(library.conn)['written'] == 1
        text = open(library.sidecar, encoding='utf-8').read()
        parsed = parse_sidecar(library.sidecar)
        assert parsed['star_rating'] == 4 and 'Green' in text
        assert parsed['review_decision'] is None
        assert import_sidecars(library.conn)['updated'] == 1
        assert library.review() == (4, 0, 0, 0)

    @pytest.mark.parametrize('values', [{}, {'is_favorite': 1}])
    def test_a_rating_that_is_a_list_counts_as_somebodys_rating(self, library, values):
        listed = '<rdf:Seq><rdf:li>4</rdf:li></rdf:Seq>'
        with open(library.sidecar, 'w', encoding='utf-8') as handle:
            handle.write(_elem_xmp(rating=4).replace('>4<', f'>{listed}<'))
        if values:
            library.rate(**values)
        library.score(9.5)
        assert export_sidecars(library.conn, derive_stars=True)['written'] == len(values)
        text = open(library.sidecar, encoding='utf-8').read()
        assert '<rdf:li>4</rdf:li>' in text and 'ScoreRating' not in text
        assert ('Yellow' in text) == bool(values)

    @pytest.mark.parametrize('fields,review', [
        (NOTHING, {'Rating': '', 'ScoreRating': ''}),
        ({'is_favorite'}, {'Label': '', 'ReviewDecision': 'undecided', 'Favorite': '0', 'Rating': '', 'ScoreRating': ''}),
    ])
    def test_the_preview_shows_what_the_export_removes(self, library, fields, review):
        library.write_sidecar(5, 'Yellow', score=5)
        rating = XmpRating(reviewed_fields=frozenset(fields))
        assert preview_metadata_write(library.image, rating)['review'] == review

    def test_a_clear_in_facet_reaches_the_file(self, library):
        library.write_sidecar(4, 'Yellow')
        import_sidecars(library.conn)
        library.rate(star_rating=0, is_favorite=0)
        export_sidecars(library.conn)
        assert _standard(library.sidecar) == (True, 0, False, 'undecided')

    def test_stars_made_from_the_score_leave_the_label(self, library):
        library.write_sidecar(None, 'Green')
        write_metadata(library.image, XmpRating(star_rating=4, reviewed_fields=NOTHING, stars_from_score=True))
        assert _written(library.sidecar) == {'Rating': '4', 'ScoreRating': '4', 'Label': 'Green'}

    def _scored(self, library):
        library.score(9.5)
        export_sidecars(library.conn, derive_stars=True)
        assert _written(library.sidecar) == {'Rating': '5', 'ScoreRating': '5'}

    def test_stars_made_from_the_score_do_not_come_back_as_a_rating(self, library):
        self._scored(library)
        assert import_sidecars(library.conn)['updated'] == 0
        assert library.review() == (0, 0, 0, 0) and library.receipts() == {}
        export_sidecars(library.conn)
        assert _written(library.sidecar) == {}

    def test_the_stars_of_an_editor_survive_the_mapping_on_and_off(self, library):
        library.write_sidecar(5, 'Green')
        library.score(7.5)
        for derive, tag in ((True, 'harbor'), (False, 'boat')):
            library.conn.execute('UPDATE photos SET tags=?', (tag,))
            assert export_sidecars(library.conn, derive_stars=derive)['written'] == 1
            assert _written(library.sidecar) == {'Rating': '5', 'Label': 'Green'}

    def test_the_score_replaces_them_when_told_to(self, library):
        library.write_sidecar(5)
        library.score(7.5)
        export_sidecars(library.conn, xmp_export_cfg=REPLACE)
        assert _written(library.sidecar) == {'Rating': '3', 'ScoreRating': '3'}

    def test_a_cleared_photo_gets_marked_stars_that_are_taken_back(self, library):
        library.rate(star_rating=3)
        library.rate(star_rating=0)
        library.score(9.5)
        export_sidecars(library.conn, derive_stars=True)
        assert _written(library.sidecar) == {'Rating': '5', 'ScoreRating': '5', 'ReviewDecision': 'undecided'}
        export_sidecars(library.conn)
        assert _written(library.sidecar) == {'Rating': '0', 'ReviewDecision': 'undecided'}

    @staticmethod
    def _real_photo(library):
        Image.new('RGB', (16, 16), 'red').save(library.image)
        library.score(9.5)

    @pytest.mark.parametrize('embed', [False, True])
    def test_a_rating_made_in_the_camera_keeps_them_out_of_photo_and_sidecar(self, library, embed):
        self._real_photo(library)
        set_tags(library.image, '-XMP:Rating=4', '-XMP:Label=Green')
        write_packet(library.sidecar, 5, score=5)
        stats = export_sidecars(library.conn, embed_original=embed, derive_stars=True)
        assert (stats['written'], stats['embedded']) == (1, 0)  # the photo has nothing to change
        held = read_tags(library.image, '-XMP:Rating', '-XMP:Label')
        assert (held['Rating'], held['Label']) == (4, 'Green')
        assert b'ScoreRating' not in open(library.image, 'rb').read()
        assert _written(library.sidecar) == {}
        export_sidecars(library.conn, xmp_export_cfg=REPLACE)
        assert _written(library.sidecar) == {'Rating': '5', 'ScoreRating': '5'}

    def test_a_rating_in_the_sidecar_keeps_them_out_of_the_photo(self, library):
        self._real_photo(library)
        write_packet(library.sidecar, 2, 'Green')
        export_sidecars(library.conn, embed_original=True, derive_stars=True)
        assert 'Rating' not in read_tags(library.image, '-XMP:Rating')
        assert _written(library.sidecar) == {'Rating': '2', 'Label': 'Green'}
        write_packet(library.sidecar, 5, 'Green', score=3)
        export_sidecars(library.conn, embed_original=True, derive_stars=True)
        assert 'Rating' not in read_tags(library.image, '-XMP:Rating')
        export_sidecars(library.conn, embed_original=True, xmp_export_cfg=REPLACE)
        assert read_tags(library.image, '-XMP:Rating')['Rating'] == 5

    def test_stars_facet_marked_in_the_photo_do_not_keep_them_out(self, library):
        self._real_photo(library)
        for aggregate, stars in ((9.5, '5'), (8.5, '4')):
            library.score(aggregate)
            export_sidecars(library.conn, embed_original=True, derive_stars=True)
            assert _written(library.sidecar) == {'Rating': stars, 'ScoreRating': stars}
            assert read_tags(library.image, '-XMP:Rating')['Rating'] == int(stars)

    @pytest.mark.parametrize('still_mapped', [True, False])
    def test_stars_made_from_the_score_go_when_it_earns_none(self, library, still_mapped):
        self._scored(library)
        library.conn.execute('UPDATE photos SET aggregate=2.0')
        export_sidecars(library.conn, derive_stars=still_mapped)
        assert _standard(library.sidecar)[:2] == (False, 0)
        assert 'ScoreRating' not in open(library.sidecar, encoding='utf-8').read()

    @pytest.mark.parametrize('still_mapped', [True, False])
    def test_a_rating_changed_in_another_program_since_stays(self, library, still_mapped):
        self._scored(library)
        set_tags(library.sidecar, '-XMP:Rating=3')
        export_sidecars(library.conn, derive_stars=still_mapped)
        assert _written(library.sidecar) == {'Rating': '3'}

    def test_a_review_replaces_stars_made_from_the_score(self, library):
        self._scored(library)
        library.rate(star_rating=2)
        export_sidecars(library.conn)
        assert _standard(library.sidecar) == (True, 2, False, 'undecided')
        assert 'ScoreRating' not in open(library.sidecar, encoding='utf-8').read()


def _lone_temp(library):
    """What a killed ExifTool leaves: no sidecar, and its only copy under the temporary name."""
    library.write_sidecar(4)
    temp = library.sidecar + '_exiftool_tmp'
    os.rename(library.sidecar, temp)
    os.utime(temp, (1, 1))
    return temp


@needs_exiftool
class TestTheOnlyCopyOfASidecar:
    @pytest.mark.parametrize('embed', [False, True])
    def test_the_export_is_refused_and_names_both_files(self, library, caplog, embed):
        Image.new('RGB', (16, 16), 'red').save(library.image)
        temp = _lone_temp(library)
        before = [open(name, 'rb').read() for name in (library.image, temp)]
        for _ in range(2):
            caplog.clear()
            stats = export_sidecars(library.conn, embed_original=embed)
            assert (stats['written'], stats['embedded'], stats['errors']) == (0, 0, 1)
            assert temp in caplog.text and f'rename it to {os.path.basename(library.sidecar)}' in caplog.text
        assert [open(name, 'rb').read() for name in (library.image, temp)] == before
        assert not os.path.exists(library.sidecar)
        os.rename(temp, library.sidecar)
        assert export_sidecars(library.conn)['unchanged'] == 1
        assert _written(library.sidecar) == {'Rating': '4'}

    def test_it_is_named_when_another_photo_failed_first(self, library, caplog):
        with open(library.sidecar, 'w', encoding='utf-8') as handle:
            handle.write('not XMP')
        second = os.path.join(os.path.dirname(library.image), 'q.jpg')
        open(second, 'wb').close()
        library.conn.execute('INSERT INTO photos(path) VALUES (?)', (second,))
        temp = second + '.xmp_exiftool_tmp'
        write_packet(temp, 4)
        assert export_sidecars(library.conn)['errors'] == 2
        assert temp in caplog.text

    def test_the_preview_is_refused_too(self, library):
        _lone_temp(library)
        with pytest.raises(MetadataPreconditionError, match='only copy'):
            preview_metadata_write(library.image, XmpRating())


# What Library.correct() puts into a sidecar.
_CORRECTED = '2024-12-20T21:03:10'
CORRECTED_DATES = TargetDates(created=_CORRECTED, created_written=_CORRECTED, taken=_CORRECTED, taken_written=_CORRECTED,
                              camera='2024-12-20T21:00:10', correction='+3m', state='set')


class TestACorrectedCaptureTime:
    """The dates and the review go into one write, and neither decides about the other."""

    @pytest.fixture(params=['xml', pytest.param('exiftool', marks=needs_exiftool)])
    def writer(self, request, monkeypatch):
        if request.param == 'xml':
            monkeypatch.setattr('processing.xmp_export.exiftool_available', lambda: False)
        return request.param

    def test_a_photo_nobody_reviewed_gets_the_dates_and_no_review(self, library, writer):
        library.correct()
        assert export_sidecars(library.conn)['written'] == 1
        assert _sidecar_held(library.sidecar)[0] == CORRECTED_DATES
        assert _written(library.sidecar) == {}

    @needs_exiftool
    def test_its_dates_leave_the_rating_of_another_program(self, library):
        library.write_sidecar(4, 'Green')
        for change, dates in ((library.correct, CORRECTED_DATES), (library.use_file_date, TargetDates())):
            change()
            assert export_sidecars(library.conn)['written'] == 1
            assert _sidecar_held(library.sidecar)[0] == dates
            assert _written(library.sidecar) == {'Rating': '4', 'Label': 'Green'}

    def test_stars_made_from_the_score_go_beside_the_dates(self, library, writer):
        library.correct()
        library.score(9.5)
        assert export_sidecars(library.conn, derive_stars=True)['written'] == 1
        assert _sidecar_held(library.sidecar)[0] == CORRECTED_DATES
        assert _written(library.sidecar) == {'Rating': '5', 'ScoreRating': '5'}

    @needs_exiftool
    def test_the_stars_and_the_dates_are_taken_back_separately(self, library):
        library.correct()
        library.score(9.5)
        export_sidecars(library.conn, derive_stars=True)
        export_sidecars(library.conn)
        assert _written(library.sidecar) == {} and _sidecar_held(library.sidecar)[0] == CORRECTED_DATES
        export_sidecars(library.conn, derive_stars=True)
        library.use_file_date()
        export_sidecars(library.conn, derive_stars=True)
        assert _written(library.sidecar) == {'Rating': '5', 'ScoreRating': '5'}
        assert _sidecar_held(library.sidecar)[0] == TargetDates()

    def test_a_lone_temporary_file_refuses_the_export_and_the_preview(self, library, writer, caplog):
        library.correct()
        temp = _lone_temp(library)
        before = open(temp, 'rb').read()
        assert export_sidecars(library.conn)['errors'] == 1
        assert f'rename it to {os.path.basename(library.sidecar)}' in caplog.text
        with pytest.raises(OnlyCopyLeftError):
            preview_metadata_write(library.image, XmpRating(date_taken='2024:12:20 21:03:10', date_manually_set=True))
        assert open(temp, 'rb').read() == before and not os.path.exists(library.sidecar)

    @needs_exiftool
    def test_the_renamed_file_takes_the_dates_and_keeps_its_rating(self, library):
        library.correct()
        temp = _lone_temp(library)
        export_sidecars(library.conn)
        os.rename(temp, library.sidecar)
        assert export_sidecars(library.conn)['written'] == 1
        assert _sidecar_held(library.sidecar)[0] == CORRECTED_DATES
        assert _written(library.sidecar) == {'Rating': '4'}


class TestViewerExport:
    """The same rule for the viewer's export, its preview and its confirmed write."""

    PREFIX = '/unreviewed-export/'

    @pytest.fixture()
    def photo(self, seed_photos_prefix):
        path = self.PREFIX + 'a.jpg'
        seed_photos_prefix(self.PREFIX, [{'path': path, 'filename': 'a.jpg'}])
        return path

    @staticmethod
    def _rows(path, user_id=None):
        from api.database import get_db
        from api.routers.export import _fetch_rating_rows
        with get_db() as conn:
            return _fetch_rating_rows(conn, [path], user_id)[path]

    @staticmethod
    def _execute(*statement):
        from api.database import get_db
        with get_db() as conn:
            conn.execute(*statement)
            conn.commit()

    def test_a_field_is_reviewed_once_it_has_a_value_or_an_edit(self, photo):
        assert self._rows(photo)['reviewed_fields'] == []
        self._execute('UPDATE photos SET is_kept=1 WHERE path=?', (photo,))
        assert self._rows(photo)['reviewed_fields'] == ['is_kept']
        self._execute('UPDATE photos SET is_kept=0 WHERE path=?', (photo,))
        assert self._rows(photo)['reviewed_fields'] == ['is_kept']

    def test_the_review_of_one_account_is_not_the_review_of_another(self, photo, accounts):
        self._execute("INSERT INTO user_preferences(user_id,photo_path,star_rating) VALUES ('bob',?,4)", (photo,))
        assert self._rows(photo, 'bob')['reviewed_fields'] == ['star_rating']
        assert self._rows(photo, 'alice')['reviewed_fields'] == []

    def test_a_clear_by_one_account_is_not_the_review_of_another(self, photo, accounts):
        self._execute("INSERT INTO user_preferences(user_id,photo_path,star_rating) VALUES ('bob',?,4)", (photo,))
        self._execute("UPDATE user_preferences SET star_rating=0 WHERE user_id='bob' AND photo_path=?", (photo,))
        assert self._rows(photo, 'bob')['reviewed_fields'] == ['star_rating']
        assert self._rows(photo, 'alice')['reviewed_fields'] == []

    def test_the_preview_shows_that_nothing_is_written(self, photo):
        from api.database import get_db
        from api.export_preview import export_metadata
        from api.models.export_preview import ExportMetadata
        from api.routers.export import _rating_from
        row = self._rows(photo)
        rating = _rating_from(row, {})
        with get_db() as conn:
            shown = export_metadata(conn, row, rating, None,
                                    planned={'review': rating.review_fields(), 'face_regions': True})
        parsed = json.loads(ExportMetadata(**shown).model_dump_json())
        assert (parsed['xmp_rating'], parsed['xmp_label'], parsed['review_decision']) == (None, None, None)


class TestLogicalReview:
    """Files kept as one photo export the review of the group."""

    @staticmethod
    def _attached(library, monkeypatch, account=None, *, revision=0, reviewed=True):
        """The row of the photo once it is the one file of a group whose review holds no value."""
        from api import logical_export
        library.conn.execute("INSERT OR IGNORE INTO logical_assets(id,revision) VALUES ('g',1)")
        library.conn.execute("INSERT OR IGNORE INTO logical_asset_members(asset_id,photo_path,position) "
                             "VALUES ('g',?,0)", (library.image,))
        state = {'asset_id': 'g', 'values': dict.fromkeys(REVIEW, 0), 'origins': dict.fromkeys(REVIEW, 'file'),
                 'source_path': library.image, 'revision': revision}
        monkeypatch.setattr(logical_export.logical_reviews, 'read', lambda *args: state)
        rows = {library.image: {'path': library.image}}
        logical_export.attach(library.conn, rows, account, reviewed=reviewed)
        return rows[library.image]

    @pytest.mark.parametrize('changed,expected', [
        (None, []), ('is_favorite', ['is_favorite']), ('decision', ['is_kept', 'is_rejected'])])
    def test_only_a_change_to_the_group_review_counts_without_a_value(self, library, monkeypatch, changed, expected):
        if changed:
            library.conn.execute("INSERT INTO logical_review_field_versions VALUES ('g','',?,1)", (changed,))
        row = self._attached(library, monkeypatch, revision=int(changed is not None))
        assert row['reviewed_fields'] == expected

    def test_a_caller_that_does_not_ask_is_not_told(self, library, monkeypatch):
        row = self._attached(library, monkeypatch, revision=1, reviewed=False)
        assert 'reviewed_fields' not in row and row['star_rating'] == 0

    def test_a_cleared_source_file_counts(self, library, monkeypatch):
        library.rate(star_rating=5)
        library.rate(star_rating=0)
        assert self._attached(library, monkeypatch)['reviewed_fields'] == ['star_rating']

    def test_a_source_file_cleared_by_one_account_counts_for_that_account_only(self, library, monkeypatch, accounts):
        library.rate(user='bob', star_rating=5)
        library.rate(user='bob', star_rating=0)
        for account, expected in (('bob', ['star_rating']), ('alice', [])):
            assert self._attached(library, monkeypatch, account)['reviewed_fields'] == expected

    def test_a_group_review_that_was_reset_still_counts(self, library):
        from api.logical_export import _reviewed_fields
        from db import logical_assets, logical_review
        conn, raw = library.conn, library.image[:-3] + 'cr2'
        conn.execute('INSERT INTO photos(path, scanned_at) VALUES (?,?)', (raw, SCANNED))
        conn.commit()
        labels = {path: dict.fromkeys(REVIEW, 0) for path in (library.image, raw)}
        options = dict(visibility_sql='1=1', file_labels=labels)
        conn.execute('BEGIN')
        group = logical_assets.create(conn, [library.image, raw], library.image, visibility_sql='1=1')
        logical_review.seed(conn, group, library.image, 1, visibility_sql='1=1')
        untouched = logical_review.read(conn, group, '', labels)
        assert _reviewed_fields(conn, {**untouched, 'asset_id': group}, None) == set()
        logical_review.set_fields(conn, group, '', 1, untouched['revision'], {'star_rating': 5}, origin='user',
                                  input_token=untouched['input_token'], **options)
        rated = logical_review.read(conn, group, '', labels)
        assert _reviewed_fields(conn, {**rated, 'asset_id': group}, None) == {'star_rating'}
        logical_review.reset_fields(conn, group, '', 1, rated['revision'], ['star_rating'],
                                    input_token=rated['input_token'], **options)
        cleared = logical_review.read(conn, group, '', labels)
        assert set(cleared['origins'].values()) == {'file'} and cleared['values']['star_rating'] == 0
        assert _reviewed_fields(conn, {**cleared, 'asset_id': group}, None) == {'star_rating'}
