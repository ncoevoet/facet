"""The camera time and the correction in XMP: sidecars, embedded originals and reading the file's date back."""
import json
import os
import re
import shutil
import sqlite3
import subprocess

import pytest

from api.database import get_db
from tests.test_camera_dates import _Failing, apply, seed, stored


def test_locked_read_during_export_writes_no_sidecar(tmp_path, monkeypatch):
    """A locked camera-time read stops the export before any write (it once wrote empty fields over a good sidecar)."""
    import processing.xmp_export as xmp
    from db.schema import init_database
    db = str(tmp_path / 'locked.db')
    init_database(db)
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    conn.execute("INSERT INTO photos(path, filename, date_taken, date_manually_set) VALUES (?, 'a.jpg', '2024:01:01 00:03:00', 1)",
                 (str(tmp_path / 'a.jpg'),))
    conn.commit()
    writes = []
    monkeypatch.setattr(xmp, 'write_metadata', lambda *a, **k: writes.append(a) or {'embedded': None})
    with pytest.raises(sqlite3.OperationalError):
        xmp.export_sidecars(_Failing(conn, 'database is locked'))
    assert writes == []
    conn.close()


CORRECTED = dict(date_taken='2024:12:20 21:03:10', date_manually_set=1, date_taken_camera='2024:12:20 21:00:10')


def _rating(row):
    from processing.xmp_export import XmpRating
    return XmpRating.from_row(row)


def _attrs(xml: bytes) -> dict[str, str]:
    import xml.etree.ElementTree as ET
    from processing.xmp_export import NS_EXIF, NS_FACET, NS_PHOTOSHOP, NS_RDF
    desc = ET.fromstring(xml).find(f'.//{{{NS_RDF}}}Description')
    names = {'DateState': NS_FACET, 'CameraDateTimeOriginal': NS_FACET, 'TimeCorrection': NS_FACET,
             'DateTimeOriginal': NS_EXIF, 'OffsetTimeOriginal': NS_EXIF, 'DateCreated': NS_PHOTOSHOP}
    return {name: desc.get(f'{{{ns}}}{name}') for name, ns in names.items()}


def test_build_xmp_writes_the_corrected_time_the_camera_time_and_the_correction():
    from processing.xmp_export import build_xmp
    attrs = _attrs(build_xmp(_rating(CORRECTED)))
    assert attrs['DateState'] == 'set'
    assert attrs['DateTimeOriginal'] == '2024-12-20T21:03:10'
    assert attrs['DateCreated'] == '2024-12-20T21:03:10'  # full date and time, the same value
    assert attrs['CameraDateTimeOriginal'] == '2024-12-20T21:00:10'
    assert attrs['TimeCorrection'] == '+3m'
    assert attrs['OffsetTimeOriginal'] is None  # Facet stores no zone


def test_build_xmp_uncorrected_writes_no_facet_capture_fields():
    """An uncorrected photo's camera time is the file's own: nothing to add, so no sidecar churn."""
    from processing.xmp_export import XmpRating, build_xmp
    attrs = _attrs(build_xmp(XmpRating.from_row(dict(date_taken='2024:12:20 21:00:10', date_taken_camera='2024:12:20 21:00:10'))))
    assert (attrs['DateState'], attrs['DateTimeOriginal'], attrs['TimeCorrection'], attrs['CameraDateTimeOriginal'],
            attrs['DateCreated']) == (None, None, None, None, None)


@pytest.mark.parametrize('stored_camera,written', [
    ('2024:12:20', '2024:12:20'),                                 # date only
    ('2024:12:20 21:00:10.25', '2024:12:20 21:00:10.25'),         # subseconds
    ('2024:12:20 21:00:10+01:00', '2024:12:20 21:00:10+01:00'),   # zoned
    ('2024:12:20 21:00:10', '2024-12-20T21:00:10'),               # full walltime -> ISO
])
def test_camera_time_that_is_not_a_full_walltime_is_written_as_stored(stored_camera, written):
    from processing.xmp_export import build_xmp
    attrs = _attrs(build_xmp(_rating(dict(CORRECTED, date_taken_camera=stored_camera))))
    assert attrs['CameraDateTimeOriginal'] == written


def _capture_args(args):
    return [a for a in args if 'CameraDateTimeOriginal' in a or 'TimeCorrection' in a]


def test_uncorrected_export_leaves_capture_fields_alone_unless_present():
    from processing.xmp_export import TargetDates, XmpRating, _exiftool_tag_args
    plain = XmpRating.from_row(dict(date_taken='2024:12:20 21:00:10', date_manually_set=0))
    assert _capture_args(_exiftool_tag_args(plain, [], [])) == []
    # An earlier export left the fields: they are cleared.
    present = TargetDates(camera='2024-12-20T21:00:10', correction='+3m')
    assert _capture_args(_exiftool_tag_args(plain, [], [], dates=present)) == [
        '-XMP-facet:CameraDateTimeOriginal=', '-XMP-facet:TimeCorrection=']
    assert _capture_args(_exiftool_tag_args(_rating(CORRECTED), [], [])) == [
        '-XMP-facet:CameraDateTimeOriginal=2024-12-20T21:00:10', '-XMP-facet:TimeCorrection=+3m']


def _date_args(args):
    return [a for a in args if a.startswith(('-XMP-exif:DateTimeOriginal', '-XMP-photoshop:DateCreated',
                                             '-XMP-facet:DateCreatedWritten'))]


def test_date_created_is_written_only_where_absent_or_facets_own():
    """``facet:DateCreatedWritten`` records the value Facet wrote; only a DateCreated still equal to it is Facet's."""
    from processing.xmp_export import TargetDates, XmpRating, _exiftool_tag_args
    corrected = ['-XMP-exif:DateTimeOriginal=2024-12-20T21:03:10']
    written = ['-XMP-photoshop:DateCreated=2024-12-20T21:03:10', '-XMP-facet:DateCreatedWritten=2024-12-20T21:03:10']
    cleared = ['-XMP-photoshop:DateCreated=', '-XMP-facet:DateCreatedWritten=']
    own = TargetDates(created='2024:12:20 21:01:00', created_written='2024-12-20T21:01:00')
    edited = TargetDates(created='2024:12:20 21:01:00.5', created_written='2024-12-20T21:01:00')
    foreign = TargetDates(created='1987:06:01')
    rating = _rating(CORRECTED)
    assert _date_args(_exiftool_tag_args(rating, [], [])) == corrected + written          # absent
    assert _date_args(_exiftool_tag_args(rating, [], [], True, dates=own)) == corrected + written
    assert _date_args(_exiftool_tag_args(rating, [], [], True, dates=foreign)) == corrected   # another tool's: kept
    # Edited by another tool since Facet wrote it: kept, and Facet's claim to it is dropped.
    assert _date_args(_exiftool_tag_args(rating, [], [], True, dates=edited)) == corrected + cleared[1:]

    plain = XmpRating.from_row(dict(date_taken='2024:12:20 21:00:10', date_manually_set=0))
    reset = ['-XMP-exif:DateTimeOriginal=']
    assert _date_args(_exiftool_tag_args(plain, [], [], True, dates=own)) == reset + cleared
    assert _date_args(_exiftool_tag_args(plain, [], [], True, dates=edited)) == reset + cleared[1:]
    # DateState=set proves only the DateTimeOriginal: an unclaimed DateCreated is never deleted, not even
    # one equal to the corrected time (Lightroom keeps the two in step).
    assert _date_args(_exiftool_tag_args(plain, [], [], True, dates=foreign)) == reset
    assert _date_args(_exiftool_tag_args(plain, [], [], True, dates=TargetDates(created='2024:12:20 21:03:10'))) == reset
    assert _date_args(_exiftool_tag_args(plain, [], [])) == []


@pytest.fixture
def exiftool():
    exe = shutil.which('exiftool')
    if not exe:
        if os.environ.get('CI'):
            pytest.fail('CI installs ExifTool: these round trips must run there, not skip')
        pytest.skip('ExifTool is unavailable')
    return exe


def _read(exe, target):
    from processing.xmp_export import _exiftool_config
    return json.loads(subprocess.check_output(
        [exe, '-config', _exiftool_config(), '-json', '-n', '-G1', '-XMP-exif:DateTimeOriginal', '-XMP-facet:all',
         '-XMP-photoshop:DateCreated', '-XMP-exif:OffsetTimeOriginal',
         '-ExifIFD:DateTimeOriginal', target], encoding='utf-8'))[0]


def _image(tmp_path, name):
    from PIL import Image
    image = tmp_path / name
    Image.new('RGB', (12, 12), 'black').save(image)
    return str(image)


def test_exiftool_round_trip_and_clear(tmp_path, exiftool):
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'astro.jpg')
    sidecar = write_metadata(image, _rating(CORRECTED))['sidecar']
    # A second write goes through the exiftool merge path into the existing sidecar.
    write_metadata(image, _rating(CORRECTED))
    packet = _read(exiftool, sidecar)
    assert packet['XMP-exif:DateTimeOriginal'] == '2024:12:20 21:03:10'
    assert packet['XMP-photoshop:DateCreated'] == '2024:12:20 21:03:10'
    assert packet['XMP-facet:DateCreatedWritten'] == '2024-12-20T21:03:10'
    assert packet['XMP-facet:CameraDateTimeOriginal'] == '2024-12-20T21:00:10'
    assert packet['XMP-facet:TimeCorrection'] == '+3m'
    assert packet['XMP-facet:DateState'] == 'set'
    assert 'XMP-exif:OffsetTimeOriginal' not in packet
    # Reset to the file date: every correction field Facet wrote goes (the file's own time is the camera
    # time). DateCreated is among them only because this sidecar had none before Facet's.
    write_metadata(image, _rating(dict(CORRECTED, date_taken='2024:12:20 21:00:10', date_manually_set=0)))
    packet = _read(exiftool, sidecar)
    for gone in ('XMP-exif:DateTimeOriginal', 'XMP-photoshop:DateCreated', 'XMP-facet:DateCreatedWritten',
                 'XMP-facet:TimeCorrection', 'XMP-facet:CameraDateTimeOriginal'):
        assert gone not in packet


RESET = dict(CORRECTED, date_taken='2024:12:20 21:00:10', date_manually_set=0)
FOREIGN_DATES = ['1987:06:01', '2024:12:20 21:00:10.55-08:00', '2024:12:20 21:03:10']


def _exiftool_set(exe, target, *args):
    from processing.xmp_export import _exiftool_config
    subprocess.run([exe, '-config', _exiftool_config(), '-q', '-overwrite_original', *args, target], check=True)


def _date_created(exe, target):
    return _read(exe, target).get('XMP-photoshop:DateCreated')


@pytest.mark.parametrize('foreign', FOREIGN_DATES)  # date only, fraction + zone, equal to the correction
@pytest.mark.parametrize('embed', [False, True])
def test_exiftool_never_touches_another_tools_date_created(tmp_path, exiftool, embed, foreign):
    """Correct, correct again, "Use file date", correct again: the user's DateCreated survives every export."""
    from processing.xmp_export import XmpRating, write_metadata
    image = _image(tmp_path, 'scan.jpg')
    sidecar = write_metadata(image, XmpRating())['sidecar']
    targets = [sidecar, image] if embed else [sidecar]
    for target in targets:
        _exiftool_set(exiftool, target, f'-XMP-photoshop:DateCreated={foreign}')
    again = dict(CORRECTED, date_taken='2024:12:20 21:05:00')
    for row in (CORRECTED, again, RESET, RESET, CORRECTED, RESET):
        write_metadata(image, _rating(row), embed_original=embed)
        for target in targets:
            assert _date_created(exiftool, target) == foreign
            assert 'XMP-facet:DateCreatedWritten' not in _read(exiftool, target)


@pytest.mark.parametrize('foreign', FOREIGN_DATES)
@pytest.mark.parametrize('embed', [False, True])
def test_exiftool_reset_puts_back_the_date_time_original_it_replaced(tmp_path, exiftool, embed, foreign):
    """Another editor's exif:DateTimeOriginal gives way to a correction and returns, as it was, with the reset."""
    from processing.xmp_export import XmpRating, write_metadata
    image = _image(tmp_path, 'scan.jpg')
    sidecar = write_metadata(image, XmpRating())['sidecar']
    targets = [sidecar, image] if embed else [sidecar]
    for target in targets:
        _exiftool_set(exiftool, target, f'-XMP-exif:DateTimeOriginal={foreign}')
    again = dict(CORRECTED, date_taken='2024:12:20 21:05:00')
    for row, expected in ((CORRECTED, '2024:12:20 21:03:10'), (again, '2024:12:20 21:05:00'), (RESET, foreign),
                          (RESET, foreign), (CORRECTED, '2024:12:20 21:03:10'), (RESET, foreign)):
        write_metadata(image, _rating(row), embed_original=embed)
        for target in targets:
            assert _read(exiftool, target)['XMP-exif:DateTimeOriginal'] == expected


@pytest.mark.parametrize('embed', [False, True])
def test_exiftool_own_date_created_follows_each_correction_and_the_reset(tmp_path, exiftool, embed):
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'own.jpg')
    for row, expected in ((CORRECTED, '2024:12:20 21:03:10'),
                          (dict(CORRECTED, date_taken='2024:12:20 21:05:00'), '2024:12:20 21:05:00'),
                          (RESET, None), (CORRECTED, '2024:12:20 21:03:10')):
        sidecar = write_metadata(image, _rating(row), embed_original=embed)['sidecar']
        for target in [sidecar, image] if embed else [sidecar]:
            assert _date_created(exiftool, target) == expected
    # Ownership is in the file, so a library that lost the row still removes only Facet's own value.
    write_metadata(image, _rating(dict(date_taken=None, date_manually_set=0)), embed_original=embed)
    assert _date_created(exiftool, sidecar) is None


def test_exiftool_date_created_edited_after_facet_wrote_it_is_the_editors(tmp_path, exiftool):
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'edited.jpg')
    sidecar = write_metadata(image, _rating(CORRECTED))['sidecar']
    write_metadata(image, _rating(CORRECTED))
    _exiftool_set(exiftool, sidecar, '-XMP-photoshop:DateCreated=2024:12:20 20:59:00')
    for row in (CORRECTED, RESET):
        write_metadata(image, _rating(row))
        assert _date_created(exiftool, sidecar) == '2024:12:20 20:59:00'


@pytest.mark.parametrize('created', ['2024:12:20 21:00:10-08:00', '2024:12:20 21:03:10'])
def test_exiftool_facet_date_marker_alone_does_not_claim_date_created(tmp_path, exiftool, created):
    """A Facet that wrote only DateTimeOriginal left DateState=set; the DateCreated beside it is another tool's."""
    from processing.xmp_export import XmpRating, write_metadata
    image = _image(tmp_path, 'older.jpg')
    sidecar = write_metadata(image, XmpRating())['sidecar']
    _exiftool_set(exiftool, sidecar, '-XMP-facet:DateState=set', '-XMP-exif:DateTimeOriginal=2024:12:20 21:03:10',
                  f'-XMP-photoshop:DateCreated={created}')
    write_metadata(image, _rating(RESET))
    packet = _read(exiftool, sidecar)
    assert packet['XMP-photoshop:DateCreated'] == created
    assert 'XMP-exif:DateTimeOriginal' not in packet


@pytest.mark.parametrize('form', ['attribute', 'element'])
def test_xml_writer_keeps_another_tools_date_created(tmp_path, monkeypatch, form):
    """Without exiftool the sidecar is rebuilt from scratch: a foreign DateCreated is carried over."""
    from processing import xmp_export
    from processing.xmp_export import NS_PHOTOSHOP, NS_RDF, write_sidecar
    monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: False)
    image = _image(tmp_path, 'plain.jpg')
    foreign = '1987-06-01T10:00:00.5+01:00'
    attribute, element = ((f' photoshop:DateCreated="{foreign}"', '') if form == 'attribute'
                          else ('', f'<photoshop:DateCreated>{foreign}</photoshop:DateCreated>'))
    with open(image + '.xmp', 'w', encoding='utf-8') as handle:
        handle.write(f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="{NS_RDF}"><rdf:Description rdf:about="" '
                     f'xmlns:photoshop="{NS_PHOTOSHOP}"{attribute}>{element}</rdf:Description></rdf:RDF></x:xmpmeta>')
    for row in (CORRECTED, RESET):
        with open(write_sidecar(image, _rating(row), overwrite=True)['sidecar'], 'rb') as handle:
            assert _attrs(handle.read())['DateCreated'] == foreign


def test_xml_writer_puts_back_another_tools_date_time_original(tmp_path):
    from processing.xmp_export import NS_EXIF, NS_RDF, write_sidecar
    image = _image(tmp_path, 'plain.jpg')
    foreign = '1987-06-01T10:00:00.5+01:00'
    with open(image + '.xmp', 'w', encoding='utf-8') as handle:
        handle.write(f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="{NS_RDF}"><rdf:Description rdf:about="" '
                     f'xmlns:exif="{NS_EXIF}" exif:DateTimeOriginal="{foreign}"/></rdf:RDF></x:xmpmeta>')
    for row, expected in ((CORRECTED, '2024-12-20T21:03:10'), (CORRECTED, '2024-12-20T21:03:10'), (RESET, foreign),
                          (RESET, foreign)):
        with open(write_sidecar(image, _rating(row), overwrite=True)['sidecar'], 'rb') as handle:
            assert _attrs(handle.read())['DateTimeOriginal'] == expected


@pytest.mark.parametrize('confirmed', [False, True])
def test_xml_writer_refuses_a_sidecar_it_cannot_read(tmp_path, monkeypatch, confirmed):
    """A sidecar that exists but cannot be read may hold another tool's dates: no write."""
    from processing import xmp_export
    monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: False)
    image = _image(tmp_path, 'plain.jpg')
    sidecar = xmp_export.write_sidecar(image, _rating(RESET))['sidecar']
    with open(sidecar, 'rb') as handle:
        before = handle.read()

    def unreadable(path):
        raise PermissionError(13, 'Permission denied', path)
    monkeypatch.setattr(xmp_export, '_parse_xmp', unreadable)
    with pytest.raises(xmp_export.MetadataPreconditionError):
        if confirmed:
            xmp_export.write_confirmed_metadata(image, _rating(CORRECTED), target=sidecar, writer='xml',
                                                expected_identity=xmp_export._preview_packet_identity(sidecar))
        else:
            xmp_export.write_sidecar(image, _rating(CORRECTED), overwrite=True)
    with open(sidecar, 'rb') as handle:
        assert handle.read() == before


def test_xml_writer_replaces_and_drops_its_own_date_created(tmp_path):
    from processing.xmp_export import write_sidecar
    image = _image(tmp_path, 'plain.jpg')
    for row, expected in ((CORRECTED, '2024-12-20T21:03:10'),
                          (dict(CORRECTED, date_taken='2024:12:20 21:05:00'), '2024-12-20T21:05:00'), (RESET, None)):
        with open(write_sidecar(image, _rating(row), overwrite=True)['sidecar'], 'rb') as handle:
            assert _attrs(handle.read())['DateCreated'] == expected


def test_exiftool_embed_never_overwrites_the_original_camera_time(tmp_path, exiftool):
    """Write to file keeps the original's EXIF DateTimeOriginal; the corrected time goes to XMP only."""
    from exiftool.exiftool_batch import get_exif_batch
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'cam.jpg')
    subprocess.run([exiftool, '-q', '-overwrite_original', '-EXIF:DateTimeOriginal=2024:12:20 21:00:10', image], check=True)
    result = write_metadata(image, _rating(CORRECTED), embed_original=True)
    assert result['embedded'] == image
    packet = _read(exiftool, image)
    assert packet['ExifIFD:DateTimeOriginal'] == '2024:12:20 21:00:10'
    assert packet['XMP-exif:DateTimeOriginal'] == '2024:12:20 21:03:10'
    assert packet['XMP-facet:CameraDateTimeOriginal'] == '2024-12-20T21:00:10'
    # "Use file date" reads the camera time back, not the correction.
    assert get_exif_batch([image])[image]['date_taken'] == '2024:12:20 21:00:10'


def test_api_export_rows_carry_camera_time(edition_client, seed_photos_prefix):
    from api.routers.export import _fetch_file_rating_rows
    from processing.xmp_export import XmpRating
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:10'])
    apply(edition_client, photo_paths=paths, offset_seconds=180)
    with get_db() as conn:
        row = _fetch_file_rating_rows(conn, paths, None)[paths[0]]
    rating = XmpRating.from_row(row)
    assert (rating.camera_date(), rating.time_correction()) == ('2024-12-20T21:00:10', '+3m')


# --- The file's own date after an embed ------------------------------------------------

@pytest.mark.parametrize('tags,file_date', [
    (['-EXIF:CreateDate=2024:12:20 21:00:10'], '2024:12:20 21:00:10'),
    ([], None),                                                          # undated: the user's date is not the camera's
    (['-XMP-exif:DateTimeOriginal=2024:12:20 21:00:10', '-EXIF:CreateDate=2026:01:01 09:00:00'], '2024:12:20 21:00:10'),
    (['-XMP-exif:DateTimeOriginal=2024:12:20 21:00:10'], '2024:12:20 21:00:10'),
    (['-EXIF:DateTimeOriginal=2024:12:20 21:00:10', '-EXIF:CreateDate=2026:01:01 09:00:00'], '2024:12:20 21:00:10'),
])
def test_use_file_date_after_an_embed_is_never_the_correction(edition_client, seed_photos_prefix, tmp_path, exiftool,
                                                              tags, file_date):
    """Every reader of the file's date (batch, single, scan) skips the date Facet embedded; the reset keeps
    the recorded camera time, and the embed after it leaves the file with the date it had."""
    from exiftool.exiftool_batch import get_exif_batch, get_exif_single
    from processing.scorer import Facet
    from processing.xmp_export import XmpRating, write_metadata
    image = _image(tmp_path, 'embedded.jpg')
    if tags:
        _exiftool_set(exiftool, image, *tags)
    assert get_exif_batch([image])[image]['date_taken'] == file_date
    seed_photos_prefix(str(tmp_path), [dict(path=image, filename='embedded.jpg', date_taken=file_date)])
    apply(edition_client, photo_paths=[image],
          **(dict(offset_seconds=180) if file_date else dict(set_date='2024:12:20 21:03:10')))
    row = edition_client.get('/api/photo', params={'path': image}).json()
    write_metadata(image, XmpRating.from_row(row), embed_original=True)
    assert _read(exiftool, image)['XMP-exif:DateTimeOriginal'] == '2024:12:20 21:03:10'

    assert get_exif_batch([image])[image]['date_taken'] == file_date
    assert get_exif_single(image)['date_taken'] == file_date
    assert Facet.get_exif_data(None, image)['date_taken'] == file_date  # no camera model: the subprocess fallback

    answer = edition_client.delete('/api/photo/capture_date', params={'path': image})
    assert answer.status_code == 200, answer.text
    assert (answer.json()['date_taken'], answer.json()['date_manually_set']) == (file_date, 0)
    assert stored([image]) == [((file_date, 0), file_date)]

    original = _read(exiftool, image).get('ExifIFD:DateTimeOriginal')
    write_metadata(image, XmpRating.from_row(edition_client.get('/api/photo', params={'path': image}).json()),
                   embed_original=True)
    after = _read(exiftool, image)
    own_xmp = next((tag.split('=')[1] for tag in tags if tag.startswith('-XMP-exif')), None)
    assert (after.get('XMP-exif:DateTimeOriginal'), after.get('ExifIFD:DateTimeOriginal')) == (own_xmp, original)
    assert not [name for name in after if 'Replaced' in name or name == 'XMP-facet:DateState']
    assert get_exif_batch([image])[image]['date_taken'] == file_date
    assert get_exif_single(image)['date_taken'] == file_date
    assert Facet.get_exif_data(None, image)['date_taken'] == file_date


def test_use_file_date_finds_the_replaced_date_of_a_hand_set_photo(tmp_path, exiftool):
    """A set date records no camera time when the library had none; the file still says what it said."""
    from exiftool.exiftool_batch import get_exif_batch
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'set.jpg')
    _exiftool_set(exiftool, image, '-XMP-exif:DateTimeOriginal=1987:06:01 10:00:00')
    write_metadata(image, _rating(dict(CORRECTED, date_taken_camera=None)), embed_original=True)
    assert get_exif_batch([image])[image]['date_taken'] == '1987:06:01 10:00:00'


def test_rescan_fill_after_an_embed_records_no_correction(tmp_path, exiftool):
    """A legacy correction (no camera row): the rescan's fill reads the file's own time, not Facet's embedded one."""
    from exiftool.exiftool_batch import get_exif_batch
    from processing.xmp_export import write_metadata
    dated, undated = _image(tmp_path, 'dated.jpg'), _image(tmp_path, 'undated.jpg')
    _exiftool_set(exiftool, dated, '-EXIF:CreateDate=2024:12:20 21:00:10')
    for image in (dated, undated):
        write_metadata(image, _rating(dict(CORRECTED, date_taken_camera=None)), embed_original=True)
    found = get_exif_batch([dated, undated])
    assert [found[image]['date_taken'] for image in (dated, undated)] == ['2024:12:20 21:00:10', None]


def test_a_failed_second_read_leaves_the_photo_unread(monkeypatch):
    """Without the second read the date cannot be told from Facet's: the file counts as not read (fail closed)."""
    from exiftool import exiftool_batch

    class Tool:
        process = object()

        def get_metadata_batch(self, paths, extra_args=(), **kwargs):
            return {} if extra_args else {p: {'DateTimeOriginal': '2024:12:20 21:03:10', 'DateState': 'set'} for p in paths}

        def get_metadata(self, path, extra_args=()):
            return {} if extra_args else {'DateTimeOriginal': '2024:12:20 21:03:10', 'DateState': 'set', 'Model': 'X'}
    monkeypatch.setattr(exiftool_batch, 'get_exiftool', Tool)
    assert exiftool_batch.get_exif_batch(['/x.jpg']) == {}
    single = exiftool_batch.get_exif_single('/x.jpg')
    assert (single['date_taken'], single['camera_model']) == (None, None)


UNCORRECTED = dict(CORRECTED, date_taken='2024:12:20 21:00:10', date_manually_set=0, date_taken_camera=None)


@pytest.mark.parametrize('embed', [False, True], ids=['sidecar', 'embedded'])
def test_exiftool_date_time_original_edited_after_facet_wrote_it_is_the_editors(tmp_path, exiftool, embed):
    """The reset leaves another editor's later date, and a new correction keeps it for the next reset."""
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'edited.jpg')
    target = image if embed else image + '.xmp'
    write_metadata(image, _rating(CORRECTED), embed_original=embed)
    _exiftool_set(exiftool, target, '-XMP-exif:DateTimeOriginal=1999:01:02 03:04:05')
    write_metadata(image, _rating(UNCORRECTED), embed_original=embed)
    after = _read(exiftool, target)
    assert after['XMP-exif:DateTimeOriginal'] == '1999:01:02 03:04:05'
    assert not [name for name in after if name.endswith(('Written', 'Replaced', ':DateState'))]

    write_metadata(image, _rating(CORRECTED), embed_original=embed)
    _exiftool_set(exiftool, target, '-XMP-exif:DateTimeOriginal=2001:01:02 03:04:05')
    write_metadata(image, _rating(CORRECTED), embed_original=embed)
    assert _read(exiftool, target)['XMP-exif:DateTimeOriginal'] == '2024:12:20 21:03:10'
    write_metadata(image, _rating(UNCORRECTED), embed_original=embed)
    assert _read(exiftool, target)['XMP-exif:DateTimeOriginal'] == '2001:01:02 03:04:05'


def test_use_file_date_reads_the_date_another_editor_set_after_an_embed(tmp_path, exiftool):
    from exiftool.exiftool_batch import get_exif_batch, get_exif_single
    from processing.xmp_export import write_metadata
    image, dated = _image(tmp_path, 'edited.jpg'), _image(tmp_path, 'dated.jpg')
    _exiftool_set(exiftool, dated, '-EXIF:DateTimeOriginal=2024:12:20 21:00:10')
    for path in (image, dated):
        write_metadata(path, _rating(CORRECTED), embed_original=True)
        _exiftool_set(exiftool, path, '-XMP-exif:DateTimeOriginal=1999:01:02 03:04:05')
    found = get_exif_batch([image, dated])
    assert found[image]['date_taken'] == get_exif_single(image)['date_taken'] == '1999:01:02 03:04:05'
    assert found[dated]['date_taken'] == '2024:12:20 21:00:10'  # the EXIF date still wins


def test_xml_writer_keeps_a_date_time_original_edited_after_facet_wrote_it(tmp_path):
    from processing.xmp_export import write_sidecar
    image = _image(tmp_path, 'edited.jpg')
    sidecar = write_sidecar(image, _rating(CORRECTED), overwrite=True)['sidecar']
    text = open(sidecar, encoding='utf-8').read()
    changed = re.sub(r'(exif:DateTimeOriginal=")[^"]*', r'\g<1>1999-01-02T03:04:05', text)
    assert changed != text
    with open(sidecar, 'w', encoding='utf-8') as handle:
        handle.write(changed)
    write_sidecar(image, _rating(UNCORRECTED), overwrite=True)
    after = open(sidecar, encoding='utf-8').read()
    assert 'exif:DateTimeOriginal="1999-01-02T03:04:05"' in after
    assert 'DateTimeOriginalWritten' not in after


@pytest.mark.parametrize('content', [b'<?xml version="1.0" encoding="no-such-codec"?><x/>',
                                     b'<?xml version="1.0" encoding="shift_jis"?><x/>'])
def test_xml_writer_refuses_a_sidecar_in_an_encoding_it_cannot_decode(tmp_path, content):
    """Refused like any other sidecar it cannot read, and left as it was."""
    from processing.xmp_export import MetadataPreconditionError, write_sidecar
    image = _image(tmp_path, 'odd.jpg')
    sidecar = tmp_path / 'odd.jpg.xmp'
    sidecar.write_bytes(content)
    with pytest.raises(MetadataPreconditionError):
        write_sidecar(image, _rating(CORRECTED), overwrite=True)
    assert sidecar.read_bytes() == content


@pytest.mark.parametrize('suffix', ['-08:00', '.00', '.25-08:00'])
@pytest.mark.parametrize('embed', [False, True], ids=['sidecar', 'embedded'])
def test_a_zone_or_fraction_added_to_facets_date_leaves_it_facets(tmp_path, exiftool, suffix, embed):
    """The file's own date survives a second correction, and the correction is never read as the file's date."""
    from exiftool.exiftool_batch import get_exif_single
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'scan.jpg')
    target = image if embed else image + '.xmp'
    if not embed:
        write_metadata(image, _rating(UNCORRECTED), embed_original=False)
    _exiftool_set(exiftool, target, '-XMP-exif:DateTimeOriginal=1987:06:01 10:00:00')
    write_metadata(image, _rating(CORRECTED), embed_original=embed)
    _exiftool_set(exiftool, target, '-XMP-exif:DateTimeOriginal=2024:12:20 21:03:10' + suffix)
    if embed:
        assert '21:03:10' not in str(get_exif_single(image).get('date_taken'))
    write_metadata(image, _rating(CORRECTED), embed_original=embed)
    write_metadata(image, _rating(UNCORRECTED), embed_original=embed)
    assert _read(exiftool, target)['XMP-exif:DateTimeOriginal'] == '1987:06:01 10:00:00'


def test_xml_writer_takes_a_zone_added_to_facets_date_as_facets(tmp_path):
    from processing.xmp_export import write_sidecar
    image = _image(tmp_path, 'zone.jpg')
    sidecar = write_sidecar(image, _rating(CORRECTED), overwrite=True)['sidecar']
    text = open(sidecar, encoding='utf-8').read()
    changed = re.sub(r'(exif:DateTimeOriginal="[^"]*)', r'\g<1>-08:00', text)
    assert changed != text
    with open(sidecar, 'w', encoding='utf-8') as handle:
        handle.write(changed)
    write_sidecar(image, _rating(UNCORRECTED), overwrite=True)
    assert 'exif:DateTimeOriginal=' not in open(sidecar, encoding='utf-8').read()


def test_attach_fails_on_a_locked_read():
    """A busy read must fail the export, never pass as "no camera time recorded"."""
    from db.camera_dates import attach_capture_times
    rows = [{'path': '/a.jpg', 'date_taken': '2024:01:01 00:03:00', 'date_manually_set': 1}]
    with pytest.raises(sqlite3.OperationalError):
        attach_capture_times(_Failing(sqlite3.connect(':memory:'), 'database is locked'), rows)


def test_a_sidecar_written_before_the_records_existed_is_reset_like_facets(tmp_path, exiftool):
    """Released versions left only facet:DateState beside the date: it still counts as Facet's."""
    from processing.xmp_export import XmpRating, write_metadata
    image = _image(tmp_path, 'released.jpg')
    sidecar = write_metadata(image, XmpRating())['sidecar']
    _exiftool_set(exiftool, sidecar, '-XMP-facet:DateState=set', '-XMP-exif:DateTimeOriginal=2024:12:20 21:01:00')
    write_metadata(image, _rating(CORRECTED))
    assert 'XMP-facet:DateTimeOriginalReplaced' not in _read(exiftool, sidecar)
    write_metadata(image, _rating(UNCORRECTED))
    after = _read(exiftool, sidecar)
    assert not [name for name in after if name.startswith(('XMP-facet:Date', 'XMP-exif:Date', 'XMP-photoshop'))]
