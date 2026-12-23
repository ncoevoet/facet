"""Ratings that meet a photo nobody reviewed in Facet, in both directions.

An import gives such a photo the stars of its sidecar whatever their age: there is
no review in Facet to protect. An export leaves the rating, label and decision that
are in the file alone: Facet has none to replace them with. A photo that was rated
and then cleared is a reviewed one, and keeps winning over an older sidecar.
"""
import json
import os
import sqlite3
import subprocess

import pytest

from db.schema import init_database
from processing.xmp_export import (
    NS_FACET, XmpRating, _review_args, build_xmp, exiftool_available, exiftool_defective_version, export_sidecars,
    write_metadata,
)
from processing.xmp_import import import_sidecars, parse_sidecar
from tests.test_xmp_import import _attr_xmp

OLD = '2020-01-01T00:00:00Z'
SCANNED = '2024-01-01 00:00:00'
REVIEW = ('star_rating', 'is_favorite', 'is_rejected', 'is_kept')

needs_exiftool = pytest.mark.skipif(
    not exiftool_available() or exiftool_defective_version() is not None, reason='needs a safe exiftool')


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

    def write_sidecar(self, rating=None, label=None, date=OLD, decision=None):
        text = _attr_xmp(rating, label, mdate=date)
        if decision is not None:
            text = text.replace(' xmp:MetadataDate=', f' xmlns:facet="{NS_FACET}" facet:ReviewDecision="{decision}"'
                                                      ' xmp:MetadataDate=')
        with open(self.sidecar, 'w', encoding='utf-8') as handle:
            handle.write(text)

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


@pytest.fixture()
def accounts(monkeypatch):
    from api import config
    monkeypatch.setitem(config._FULL_CONFIG, 'users', {
        name: {'role': 'user', 'directories': ['/']} for name in ('alice', 'bob')})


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
        ({'star_rating': 3}, (True, 3, False, 'undecided')),
        ({'is_favorite': 1}, (True, 0, True, 'undecided')),
        ({'is_kept': 1}, (True, 0, False, 'kept')),
        ({'is_rejected': 1}, (True, 0, False, 'rejected')),
    ])
    def test_any_review_value_exports_all_three(self, library, values, expected):
        library.rate(**values)
        export_sidecars(library.conn)
        assert _standard(library.sidecar) == expected

    def test_a_photo_rated_then_cleared_exports_the_clear(self, library):
        library.rate(star_rating=5)
        library.rate(star_rating=0)
        export_sidecars(library.conn)
        assert _standard(library.sidecar) == (True, 0, False, 'undecided')

    def test_an_account_exports_its_own_review_only(self, library, accounts):
        library.rate(star_rating=5, is_kept=1)
        library.rate(user='bob', star_rating=2)
        export_sidecars(library.conn, user_id='alice')
        assert _standard(library.sidecar) == (False, 0, False, None)
        os.remove(library.sidecar)
        export_sidecars(library.conn, user_id='bob')
        assert _standard(library.sidecar) == (True, 2, False, 'undecided')

    def test_stars_made_from_the_score_are_written_alone(self, library):
        library.conn.execute('UPDATE photos SET aggregate=9.5')
        export_sidecars(library.conn, derive_stars=True)
        text = open(library.sidecar, encoding='utf-8').read()
        assert 'xmp:Rating="5"' in text and 'ScoreRating="5"' in text
        assert not any(name in text for name in ('xmp:Label', 'ReviewDecision'))

    def test_a_library_without_edit_times_still_exports(self, library):
        library.conn.execute('DROP TABLE photo_metadata_edits')
        assert export_sidecars(library.conn) == {'written': 1, 'embedded': 0, 'missing': 0, 'errors': 0}

    def test_a_rating_built_by_hand_is_a_reviewed_one(self):
        assert 'xmp:Rating="0"' in build_xmp(XmpRating())
        assert 'xmp:Rating' not in build_xmp(XmpRating(reviewed=False))


class TestStarsMadeFromTheScore:
    """What one write says about the rating, given the rating and the marker the file holds."""

    UNREVIEWED = XmpRating(reviewed=False)
    TAKEN_BACK = ['-XMP-facet:ScoreRating=', '-XMP:Rating=']

    def test_they_are_marked_as_facets(self):
        assert _review_args(XmpRating(star_rating=4, reviewed=False), None, None) == [
            '-XMP:Rating=4', '-XMP-facet:ScoreRating=4']

    def test_they_are_taken_back_when_the_score_earns_none(self):
        assert _review_args(self.UNREVIEWED, '5', '5') == self.TAKEN_BACK

    def test_a_rating_another_program_changed_since_stays(self):
        assert _review_args(self.UNREVIEWED, '3', '5') == ['-XMP-facet:ScoreRating=']
        assert _review_args(self.UNREVIEWED, None, '5') == ['-XMP-facet:ScoreRating=']

    def test_a_rating_without_the_marker_is_left_alone(self):
        assert _review_args(self.UNREVIEWED, '5', None) == []

    def test_a_review_replaces_them_and_removes_the_marker(self):
        reviewed = ['-XMP:Rating=2', '-XMP:Label=', '-XMP-facet:ReviewDecision=undecided']
        assert _review_args(XmpRating(star_rating=2), '5', '5') == [*reviewed, '-XMP-facet:ScoreRating=']
        assert _review_args(XmpRating(star_rating=2), '5', None) == reviewed


@needs_exiftool
class TestExportMergesWithExiftool:
    def test_the_rating_of_another_program_survives_an_export(self, library):
        library.write_sidecar(4, 'Green')
        assert export_sidecars(library.conn)['written'] == 1
        text = open(library.sidecar, encoding='utf-8').read()
        parsed = parse_sidecar(library.sidecar)
        assert parsed['star_rating'] == 4 and 'Green' in text
        assert parsed['review_decision'] is None
        assert import_sidecars(library.conn)['updated'] == 1
        assert library.review() == (4, 0, 0, 0)

    def test_a_clear_in_facet_reaches_the_file(self, library):
        library.write_sidecar(4, 'Yellow')
        import_sidecars(library.conn)
        library.rate(star_rating=0, is_favorite=0)
        export_sidecars(library.conn)
        assert _standard(library.sidecar) == (True, 0, False, 'undecided')

    def test_stars_made_from_the_score_leave_the_label(self, library):
        library.write_sidecar(None, 'Green')
        write_metadata(library.image, XmpRating(star_rating=4, reviewed=False), embed_original=False)
        text = open(library.sidecar, encoding='utf-8').read()
        assert parse_sidecar(library.sidecar)['star_rating'] == 4 and 'Green' in text

    def _scored(self, library):
        library.conn.execute('UPDATE photos SET aggregate=9.5')
        export_sidecars(library.conn, derive_stars=True)
        assert _standard(library.sidecar)[:2] == (True, 5)
        assert 'ScoreRating' in open(library.sidecar, encoding='utf-8').read()

    @pytest.mark.parametrize('still_mapped', [True, False])
    def test_stars_made_from_the_score_go_when_it_earns_none(self, library, still_mapped):
        self._scored(library)
        library.conn.execute('UPDATE photos SET aggregate=2.0')
        export_sidecars(library.conn, derive_stars=still_mapped)
        assert _standard(library.sidecar)[:2] == (False, 0)
        assert 'ScoreRating' not in open(library.sidecar, encoding='utf-8').read()

    def test_a_rating_changed_in_another_program_since_stays(self, library):
        self._scored(library)
        subprocess.run(['exiftool', '-q', '-overwrite_original', '-XMP:Rating=3', library.sidecar], check=True)
        export_sidecars(library.conn)
        assert _standard(library.sidecar)[:2] == (True, 3)
        assert 'ScoreRating' not in open(library.sidecar, encoding='utf-8').read()

    def test_a_review_replaces_stars_made_from_the_score(self, library):
        self._scored(library)
        library.rate(star_rating=2)
        export_sidecars(library.conn)
        assert _standard(library.sidecar) == (True, 2, False, 'undecided')
        assert 'ScoreRating' not in open(library.sidecar, encoding='utf-8').read()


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

    def test_a_photo_is_reviewed_once_it_has_a_value_or_an_edit(self, photo):
        assert self._rows(photo)['reviewed'] is False
        self._execute('UPDATE photos SET is_kept=1 WHERE path=?', (photo,))
        assert self._rows(photo)['reviewed'] is True
        self._execute('UPDATE photos SET is_kept=0 WHERE path=?', (photo,))
        assert self._rows(photo)['reviewed'] is True

    def test_the_review_of_one_account_is_not_the_review_of_another(self, photo, accounts):
        self._execute("INSERT INTO user_preferences(user_id,photo_path,star_rating) VALUES ('bob',?,4)", (photo,))
        try:
            assert self._rows(photo, 'bob')['reviewed'] is True
            assert self._rows(photo, 'alice')['reviewed'] is False
        finally:
            self._execute('DELETE FROM user_preferences WHERE photo_path=?', (photo,))
            self._execute('DELETE FROM photo_metadata_edits WHERE photo_path=?', (photo,))

    def test_a_clear_by_one_account_is_not_the_review_of_another(self, photo, accounts):
        self._execute("INSERT INTO user_preferences(user_id,photo_path,star_rating) VALUES ('bob',?,4)", (photo,))
        try:
            self._execute("UPDATE user_preferences SET star_rating=0 WHERE user_id='bob' AND photo_path=?", (photo,))
            assert self._rows(photo, 'bob')['reviewed'] is True
            assert self._rows(photo, 'alice')['reviewed'] is False
        finally:
            self._execute('DELETE FROM user_preferences WHERE photo_path=?', (photo,))
            self._execute('DELETE FROM photo_metadata_edits WHERE photo_path=?', (photo,))

    def test_the_preview_shows_that_nothing_is_written(self, photo):
        from api.database import get_db
        from api.export_preview import export_metadata
        from api.models.export_preview import ExportMetadata
        from api.routers.export import _rating_from
        row = self._rows(photo)
        with get_db() as conn:
            shown = export_metadata(conn, row, _rating_from(row, {}), None, face_regions=True)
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
        state = {'values': dict.fromkeys(REVIEW, 0), 'origins': dict.fromkeys(REVIEW, 'file'),
                 'source_path': library.image, 'revision': revision}
        monkeypatch.setattr(logical_export.logical_reviews, 'read', lambda *args: state)
        rows = {library.image: {'path': library.image}}
        logical_export.attach(library.conn, rows, account, reviewed=reviewed)
        return rows[library.image]

    @pytest.mark.parametrize('revision,expected', [(0, False), (1, True)])
    def test_only_a_change_to_the_group_review_counts_without_a_value(self, library, monkeypatch, revision, expected):
        assert self._attached(library, monkeypatch, revision=revision)['reviewed'] is expected

    def test_a_caller_that_does_not_ask_is_not_told(self, library, monkeypatch):
        row = self._attached(library, monkeypatch, revision=1, reviewed=False)
        assert 'reviewed' not in row and row['star_rating'] == 0

    def test_a_cleared_source_file_counts(self, library, monkeypatch):
        library.rate(star_rating=5)
        library.rate(star_rating=0)
        assert self._attached(library, monkeypatch)['reviewed'] is True

    def test_a_source_file_cleared_by_one_account_counts_for_that_account_only(self, library, monkeypatch, accounts):
        library.rate(user='bob', star_rating=5)
        library.rate(user='bob', star_rating=0)
        for account, expected in (('bob', True), ('alice', False)):
            assert self._attached(library, monkeypatch, account)['reviewed'] is expected

    def test_a_group_review_that_was_reset_still_counts(self, library):
        from api.logical_export import _reviewed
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
        assert _reviewed(conn, untouched, None) is False
        logical_review.set_fields(conn, group, '', 1, untouched['revision'], {'star_rating': 5}, origin='user',
                                  input_token=untouched['input_token'], **options)
        rated = logical_review.read(conn, group, '', labels)
        assert _reviewed(conn, rated, None) is True
        logical_review.reset_fields(conn, group, '', 1, rated['revision'], ['star_rating'],
                                    input_token=rated['input_token'], **options)
        cleared = logical_review.read(conn, group, '', labels)
        assert set(cleared['origins'].values()) == {'file'} and cleared['values']['star_rating'] == 0
        assert _reviewed(conn, cleared, None) is True
