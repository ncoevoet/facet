"""The coordinates of a manual location in a sidecar, and what an undone one leaves there."""
import json
import os
import sqlite3
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from db.maintenance import export_viewer_db
from db.past_locations import attach_past_locations
from db.schema import init_database
from processing import xmp_export
from processing.xmp_export import NS_EXIF, NS_FACET, XmpRating, exiftool_available, export_sidecars, write_metadata
from processing.xmp_import import import_sidecars, parse_sidecar
from tests.test_xmp_organization import database

needs_exiftool = pytest.mark.skipif(not exiftool_available(), reason='requires ExifTool')

# More digits than a file keeps, in the south and the west.
PLACE = (-33.123456789012345, -151.98765432109876)
OTHER = (48.858333333333334, 2.35)
THIRD = (5.0, 6.0)


def _undone(*past):
    """A photo with the file's own location, in a library that knows it had the locations ``past``."""
    return XmpRating.from_row({'gps_latitude': 1.0, 'gps_longitude': 2.0, 'past_locations': list(past)})


UNDONE = _undone(PLACE, THIRD, (None, None))
CLEARED = XmpRating.from_row({'gps_manually_set': 1})


def _set(place):
    return XmpRating.from_row({'gps_manually_set': 1, 'gps_latitude': place[0], 'gps_longitude': place[1]})


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / 'photo.jpg'
    Image.new('RGB', (12, 12)).save(path)
    return str(path)


@pytest.fixture(params=[pytest.param('exiftool', marks=needs_exiftool), 'xml'])
def export(request, monkeypatch, photo):
    """Export ``photo`` with one of the two writers; the original must never change."""
    if request.param == 'xml':
        monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: False)
    original = Path(photo).read_bytes()

    def run(rating):
        result = write_metadata(photo, rating, overwrite=True)
        assert result['sidecar'] == photo + '.xmp'
        assert Path(photo).read_bytes() == original
        return result
    return run


def _held(photo):
    return xmp_export._sidecar_held(photo + '.xmp')[1]


def _place(photo):
    return _held(photo).place


def _write_packet(photo, **fields):
    """A sidecar with these ``exif:`` / ``facet:`` attributes, as another program or an earlier version left it."""
    attributes = ' '.join(f'{name.replace("_", ":")}="{value}"' for name, value in fields.items())
    Path(photo + '.xmp').write_text(
        '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        f'<rdf:Description rdf:about="" xmlns:exif="{NS_EXIF}" xmlns:facet="{NS_FACET}" {attributes}/>'
        '</rdf:RDF></x:xmpmeta>', encoding='utf-8')


def _move(photo, latitude):
    """Another program changes the latitude in the sidecar."""
    root = xmp_export._read_xmp(photo + '.xmp')
    name = f'{{{NS_EXIF}}}GPSLatitude'
    for node in root.iter():
        if name in node.attrib:
            node.set(name, latitude)
        elif node.tag == name:
            node.text = latitude
    Path(photo + '.xmp').write_bytes(xmp_export.ET.tostring(root))


FOREIGN = {'exif_GPSLatitude': '48,51.5N', 'exif_GPSLongitude': '2,21.0E'}


def test_an_undone_location_leaves_the_sidecar(photo, export):
    export(_set(PLACE))
    assert _place(photo) == pytest.approx(PLACE, abs=1e-8)
    assert export(_set(PLACE))['unchanged'] is True
    export(UNDONE)
    held = _held(photo)
    assert held == xmp_export.TargetGps()
    assert export(UNDONE)['unchanged'] is True


def test_a_location_a_hair_short_of_a_whole_degree_can_be_undone_too(photo, export):
    place = (47.99999999999999, -9.99999999999999)
    export(_set(place))
    assert _place(photo) == pytest.approx((48, -10), abs=1e-8)
    export(_undone(place))
    assert _held(photo) == xmp_export.TargetGps()


def test_importing_that_sidecar_does_not_bring_the_location_back(tmp_path, photo, export):
    export(_set(PLACE))
    export(UNDONE)
    conn = database(tmp_path)
    conn.execute('INSERT INTO photos(path, gps_latitude, gps_longitude) VALUES (?, 1, 2)', (photo,))
    import_sidecars(conn, overwrite_manual_gps=True)
    assert tuple(conn.execute('SELECT gps_latitude, gps_longitude, gps_manually_set FROM photos').fetchone()) == (1, 2, 0)
    conn.close()


@pytest.mark.parametrize('between', [[_set(PLACE)], [CLEARED], [_set(PLACE), _set(THIRD), CLEARED, _set(PLACE)]],
                         ids=['set', 'cleared', 'several'])
def test_the_replaced_location_of_another_program_comes_back(photo, export, between):
    _write_packet(photo, **FOREIGN)
    for rating in between:
        export(rating)
        assert export(rating)['unchanged'] is True
        assert _place(photo) != pytest.approx(OTHER)
    export(UNDONE)
    held = _held(photo)
    assert held.place == pytest.approx(OTHER, abs=1e-8)
    assert (held.written, held.replaced, held.state) == (None, None, None)
    assert parse_sidecar(photo + '.xmp')['gps'] is None


@pytest.mark.parametrize('minutes', ['10.5', '7.4074'])  # far away, and less than ten metres
def test_a_location_another_program_changed_since_stays(photo, export, minutes):
    _write_packet(photo, **FOREIGN)
    export(_set(PLACE))
    _move(photo, f'33,{minutes}S')
    changed = _place(photo)
    assert changed != pytest.approx(PLACE, abs=1e-8)
    export(UNDONE)
    held = _held(photo)
    assert held.place == pytest.approx(changed, abs=1e-8)
    assert (held.written, held.replaced, held.state) == (None, None, None)


def test_a_location_set_over_a_changed_one_keeps_the_changed_one(photo, export):
    export(_set(PLACE))
    _move(photo, '10,30.0N')
    changed = _place(photo)
    export(_set(THIRD))
    export(UNDONE)
    assert _place(photo) == pytest.approx(changed, abs=1e-8)


@pytest.mark.parametrize('later', [_set(OTHER), CLEARED], ids=['another location', 'a clear'])
def test_a_location_replaced_before_another_program_removed_ours_does_not_come_back(photo, export, later):
    _write_packet(photo, **FOREIGN)
    export(_set(PLACE))
    ours = _held(photo)
    _write_packet(photo, facet_GPSState='set', facet_GPSWritten=xmp_export._gps_text(ours.written),
                  facet_GPSReplaced=xmp_export._gps_text(ours.replaced))
    assert _held(photo) == ours._replace(latitude=None, longitude=None, place=None)
    export(later)
    assert _held(photo).replaced is None
    export(_undone(PLACE, OTHER, (None, None)))
    assert _held(photo) == xmp_export.TargetGps()


def test_a_location_added_after_a_clear_stays(photo, export):
    export(CLEARED)
    _write_packet(photo, facet_GPSState='cleared', **FOREIGN)
    export(UNDONE)
    assert _place(photo) == pytest.approx(OTHER, abs=1e-8)


@pytest.mark.parametrize('marker', [{}, {'facet_GPSState': 'set'}], ids=['foreign', 'earlier version'])
def test_coordinates_without_a_copy_stay(photo, export, marker):
    _write_packet(photo, **FOREIGN, **marker)
    export(UNDONE)
    assert _place(photo) == pytest.approx(OTHER, abs=1e-8)


def test_an_undone_location_without_a_copy_loses_its_marker(photo, export):
    """An earlier version wrote it, so nothing tells whether these are still Facet's coordinates."""
    _write_packet(photo, **FOREIGN, facet_GPSState='set')
    export(_undone(OTHER))
    held = _held(photo)
    assert held.place == pytest.approx(OTHER, abs=1e-8)
    assert held.state is None


def test_a_new_location_over_an_earlier_versions_leaves_nothing_behind(photo, export):
    _write_packet(photo, **FOREIGN, facet_GPSState='set')
    export(XmpRating.from_row({'gps_manually_set': 1, 'gps_latitude': PLACE[0], 'gps_longitude': PLACE[1],
                               'past_locations': [OTHER]}))
    export(_undone(OTHER, PLACE))
    assert _held(photo) == xmp_export.TargetGps()


@pytest.mark.parametrize('past', [(), (OTHER,), ((None, None),)], ids=['none', 'another location', 'a clear'])
def test_a_library_that_never_had_the_location_leaves_it(photo, export, past):
    """A rebuilt or second library knows it only from the sidecar, where the next import finds it."""
    _write_packet(photo, **FOREIGN)
    export(_set(PLACE))
    held = _held(photo)
    export(_undone(*past))
    assert _held(photo) == held
    assert held.state == 'set' and held.replaced == pytest.approx(OTHER, abs=1e-8)
    assert parse_sidecar(photo + '.xmp')['gps'] == pytest.approx(PLACE, abs=1e-8)


def test_a_library_that_never_cleared_the_location_leaves_the_clear(photo, export):
    _write_packet(photo, **FOREIGN)
    export(CLEARED)
    held = _held(photo)
    export(_undone(PLACE))
    assert _held(photo) == held
    assert (held.state, held.place) == ('cleared', None)


@pytest.mark.parametrize('marker', [{}, {'facet_GPSWritten': '48.858333333333334,2.35'}], ids=['no copy', 'copy'])
def test_a_location_over_one_of_another_library_gives_that_one_back(photo, export, marker):
    _write_packet(photo, **FOREIGN, facet_GPSState='set', **marker)
    export(_set(PLACE))
    export(UNDONE)
    assert _place(photo) == pytest.approx(OTHER, abs=1e-8)


def _library(folder, photo):
    folder.mkdir()
    conn = database(folder)
    conn.execute('PRAGMA foreign_keys = ON')
    conn.execute('INSERT INTO photos(path, filename, gps_latitude, gps_longitude) VALUES (?, ?, 1, 2)', (photo, 'photo.jpg'))
    return conn


def _past(conn):
    return [tuple(row) for row in conn.execute(
        'SELECT photo_path, latitude, longitude FROM photo_past_locations ORDER BY photo_path, latitude')]


def _locate(conn, latitude, longitude, manual):
    conn.execute('UPDATE photos SET gps_latitude=?, gps_longitude=?, gps_manually_set=?', (latitude, longitude, manual))


@needs_exiftool
def test_only_the_library_that_had_the_location_removes_it(tmp_path, photo):
    conn, rebuilt = _library(tmp_path / 'one', photo), _library(tmp_path / 'two', photo)
    try:
        _locate(conn, *PLACE, 1)
        assert export_sidecars(conn)['written'] == 1
        held = _held(photo)
        export_sidecars(rebuilt)
        assert _held(photo) == held
        _locate(conn, 1, 2, 0)
        assert export_sidecars(conn)['written'] == 1
        assert _held(photo) == xmp_export.TargetGps()
    finally:
        conn.close()
        rebuilt.close()


@needs_exiftool
def test_a_location_undone_in_the_history_leaves_the_sidecar(edition_client, seed_photos_prefix, photo):
    seed_photos_prefix(os.path.dirname(photo), [dict(path=photo, filename='photo.jpg', gps_latitude=1, gps_longitude=2)])
    assert edition_client.put('/api/photo/gps', json=dict(path=photo, gps_latitude=3, gps_longitude=4)).status_code == 200
    assert edition_client.post('/api/photo/export_xmp', json={'path': photo}).status_code == 200
    assert _place(photo) == pytest.approx((3, 4), abs=1e-8)
    entry = edition_client.get('/api/organization_history').json()['entries'][0]
    assert edition_client.post(f"/api/organization_history/{entry['id']}/revert").status_code == 200
    assert edition_client.post('/api/photo/export_xmp', json={'path': photo}).status_code == 200
    assert _held(photo) == xmp_export.TargetGps()


def test_the_list_holds_each_manual_location_a_photo_lost_once(tmp_path):
    conn = _library(tmp_path / 'one', '/a.jpg')
    try:
        _locate(conn, 3, 4, 0)  # a scan reads another location from the file
        _locate(conn, 5, 6, 1)
        conn.execute("UPDATE photos SET gps_latitude=5, star_rating=1")
        assert _past(conn) == []
        for _ in range(2):
            for place in ((7, 8), (None, None), (5, 6)):
                _locate(conn, *place, 1)
        _locate(conn, 5, 6, 0)  # the file has the same location
        assert _past(conn) == [('/a.jpg', None, None), ('/a.jpg', 5, 6), ('/a.jpg', 7, 8)]
        conn.execute("UPDATE photos SET path='/b.jpg'")
        assert _past(conn) == [('/b.jpg', None, None), ('/b.jpg', 5, 6), ('/b.jpg', 7, 8)]
        conn.execute("DELETE FROM photos WHERE path='/b.jpg'")
        assert _past(conn) == []
    finally:
        conn.close()


def test_a_viewer_export_carries_the_list_and_the_present_locations(tmp_path):
    src, dest = str(tmp_path / 'one' / 'test.db'), str(tmp_path / 'viewer.db')
    conn = _library(tmp_path / 'one', '/a.jpg')
    listed = 'SELECT photo_path, latitude, longitude FROM photo_past_locations ORDER BY latitude'
    try:
        _locate(conn, None, None, 1)
        _locate(conn, 5, 6, 1)
        conn.commit()
        cleared, present = ('/a.jpg', None, None), ('/a.jpg', 5, 6)
        for expected in ([cleared], [cleared, present], [cleared, present]):  # a full export, then two updates
            export_viewer_db(src, dest)
            with sqlite3.connect(dest) as viewer:
                assert viewer.execute(listed).fetchall() == expected
        _locate(conn, 7, 8, 1)
        _locate(conn, 1, 2, 0)
        conn.commit()
        export_viewer_db(src, dest)
        with sqlite3.connect(dest) as viewer:
            assert viewer.execute(listed).fetchall() == [cleared, present, ('/a.jpg', 7, 8)]
    finally:
        conn.close()


def test_a_library_from_before_the_list_gets_it_and_keeps_its_photos(tmp_path):
    conn = _library(tmp_path / 'one', '/a.jpg')
    try:
        _locate(conn, 5, 6, 1)
        for (trigger,) in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' "
                                       "AND sql LIKE '%photo_past_locations%'").fetchall():
            conn.execute(f'DROP TRIGGER {trigger}')
        conn.execute('DROP TABLE photo_past_locations')
        conn.commit()
        rows = [{'path': '/a.jpg'}]
        attach_past_locations(conn, rows)
        assert rows == [{'path': '/a.jpg', 'past_locations': []}]
        init_database(str(tmp_path / 'one' / 'test.db'))
        assert _past(conn) == []
        _locate(conn, 1, 2, 0)
        assert _past(conn) == [('/a.jpg', 5, 6)]
    finally:
        conn.close()


@pytest.mark.parametrize('fields', [{'exif_GPSLatitude': '48,51.5N'},
                                    {**FOREIGN, 'facet_GPSState': 'set', 'facet_GPSWritten': 'nowhere'}],
                         ids=['half a location', 'unreadable copy'])
def test_what_facet_cannot_recognise_stays(photo, export, fields):
    _write_packet(photo, **fields)
    before = _held(photo)
    assert before.latitude is not None
    export(UNDONE)
    assert _held(photo)[:3] == before[:3]


def test_a_confirmed_export_keeps_the_location_of_another_program(photo, monkeypatch):
    monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: False)
    sidecar = photo + '.xmp'
    for ratings, expected in (([UNDONE], OTHER), ([_set(PLACE), UNDONE], OTHER), ([_set(PLACE)], PLACE)):
        _write_packet(photo, **FOREIGN)
        for rating in ratings:
            xmp_export.write_confirmed_metadata(photo, rating, target=sidecar, writer='xml',
                                                expected_identity=xmp_export._preview_packet_identity(sidecar))
        assert _place(photo) == pytest.approx(expected, abs=1e-8)


@needs_exiftool
def test_an_embedded_original_gets_no_copy_and_keeps_its_location(photo):
    def tags():
        return json.loads(subprocess.check_output(
            ['exiftool', '-config', xmp_export._exiftool_config(), '-j', '-n', '-G1', '-GPS:all', '-XMP-exif:all',
             '-XMP-facet:GPSState', '-XMP-facet:GPSWritten', '-XMP-facet:GPSReplaced', os.path.abspath(photo)]))[0]
    write_metadata(photo, _set(OTHER), embed_original=True)
    before = tags()
    assert before.pop('XMP-facet:GPSState') == 'set'
    assert not {'XMP-facet:GPSWritten', 'XMP-facet:GPSReplaced'} & set(before)
    write_metadata(photo, _undone(OTHER), embed_original=True)
    assert tags() == before
    assert _held(photo) == xmp_export.TargetGps()
