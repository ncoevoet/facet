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


CORRECTED = dict(date_taken='2024:12:20 21:03:10', date_manually_set=1, date_taken_camera='2024:12:20 21:00:10',
                 # The library knows every correction the photo had, also after "Use file date" (RESET).
                 past_corrections=['2024:12:20 21:01:00', '2024:12:20 21:03:10', '2024:12:20 21:05:00'])
RESET = dict(CORRECTED, date_taken='2024:12:20 21:00:10', date_manually_set=0)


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
    # An export before the reset left the fields: they are cleared, by the library that had the correction.
    present = TargetDates(taken='2024:12:20 21:03:10', state='set', camera='2024-12-20T21:00:10', correction='+3m')
    assert _capture_args(_exiftool_tag_args(plain, [], [], dates=present)) == []
    assert _capture_args(_exiftool_tag_args(_rating(RESET), [], [], dates=present)) == [
        '-XMP-facet:CameraDateTimeOriginal=', '-XMP-facet:TimeCorrection=']
    assert _capture_args(_exiftool_tag_args(_rating(CORRECTED), [], [])) == [
        '-XMP-facet:CameraDateTimeOriginal=2024-12-20T21:00:10', '-XMP-facet:TimeCorrection=+3m']


def _date_args(args):
    return [a for a in args if a.startswith(('-XMP-exif:DateTimeOriginal', '-XMP-photoshop:DateCreated',
                                             '-XMP-facet:DateCreatedWritten'))]


def test_date_created_is_written_only_where_absent_or_facets_own():
    """``facet:DateCreatedWritten`` records the value Facet wrote; only a DateCreated still equal to it is Facet's."""
    from processing.xmp_export import TargetDates, _exiftool_tag_args
    corrected = ['-XMP-exif:DateTimeOriginal=2024-12-20T21:03:10']
    written = ['-XMP-photoshop:DateCreated=2024-12-20T21:03:10', '-XMP-facet:DateCreatedWritten=2024-12-20T21:03:10']
    cleared = ['-XMP-photoshop:DateCreated=', '-XMP-facet:DateCreatedWritten=']
    own = TargetDates(created='2024:12:20 21:01:00', created_written='2024-12-20T21:01:00', state='set')
    edited = TargetDates(created='2024:12:20 21:01:00.5', created_written='2024-12-20T21:01:00', state='set')
    # A sidecar from a released version: the marker, and no record of what Facet wrote.
    foreign = TargetDates(created='1987:06:01', taken='2024:12:20 21:03:10', state='set')
    rating = _rating(CORRECTED)
    assert _date_args(_exiftool_tag_args(rating, [], [])) == corrected + written          # absent
    assert _date_args(_exiftool_tag_args(rating, [], [], dates=own)) == corrected + written
    assert _date_args(_exiftool_tag_args(rating, [], [], dates=foreign)) == corrected   # another tool's: kept
    # Edited by another tool since Facet wrote it: kept, and Facet's claim to it is dropped.
    assert _date_args(_exiftool_tag_args(rating, [], [], dates=edited)) == corrected + cleared[1:]

    plain = _rating(RESET)
    reset = ['-XMP-exif:DateTimeOriginal=']
    assert _date_args(_exiftool_tag_args(plain, [], [], dates=own)) == reset + cleared
    assert _date_args(_exiftool_tag_args(plain, [], [], dates=edited)) == reset + cleared[1:]
    # DateState=set proves only the DateTimeOriginal: an unclaimed DateCreated is never deleted, not even
    # one equal to the corrected time (Lightroom keeps the two in step).
    assert _date_args(_exiftool_tag_args(plain, [], [], dates=foreign)) == reset
    assert _date_args(_exiftool_tag_args(plain, [], [], dates=foreign._replace(created='2024:12:20 21:03:10'))) == reset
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
    write_metadata(image, _rating(RESET))
    packet = _read(exiftool, sidecar)
    for gone in ('XMP-exif:DateTimeOriginal', 'XMP-photoshop:DateCreated', 'XMP-facet:DateCreatedWritten',
                 'XMP-facet:TimeCorrection', 'XMP-facet:CameraDateTimeOriginal'):
        assert gone not in packet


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
    # A library that never had the correction leaves it in the file: it may be the only date there is.
    write_metadata(image, _rating(dict(date_taken=None, date_manually_set=0)), embed_original=embed)
    assert _date_created(exiftool, sidecar) == '2024:12:20 21:03:10'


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


_TAKEN_ELEMENT = '<exif:DateTimeOriginal>{}</exif:DateTimeOriginal>'
# Files that went into a composite, as Photoshop lists them: each with its own date, attribute or element.
_INGREDIENTS = ('<xmpMM:Ingredients><rdf:Bag><rdf:li exif:DateTimeOriginal="2001-02-03T04:05:06"/></rdf:Bag></xmpMM:Ingredients>',
                '<xmpMM:Pantry><rdf:Bag><rdf:li><rdf:Description>' + _TAKEN_ELEMENT.format('2001-02-03T04:05:06') +
                '</rdf:Description></rdf:li></rdf:Bag></xmpMM:Pantry>')


def _composite(tmp_path, *descriptions):
    """A photo with a sidecar of these ``rdf:Description`` elements, each an (attributes, children) pair."""
    from processing.xmp_export import NS_EXIF, NS_RDF
    image = _image(tmp_path, 'composite.jpg')
    body = ''.join(f'<rdf:Description rdf:about="" {attributes}>{children}</rdf:Description>' for attributes, children in descriptions)
    with open(image + '.xmp', 'w', encoding='utf-8') as handle:
        handle.write(f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="{NS_RDF}" xmlns:exif="{NS_EXIF}" '
                     f'xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/">{body}</rdf:RDF></x:xmpmeta>')
    return image


def _xml_written_taken(image, row):
    from processing.xmp_export import write_sidecar
    with open(write_sidecar(image, _rating(row), overwrite=True)['sidecar'], 'rb') as handle:
        return _attrs(handle.read())['DateTimeOriginal']


@pytest.mark.parametrize('ingredient', _INGREDIENTS, ids=['ingredients', 'pantry'])
def test_xml_writer_never_takes_the_date_of_an_ingredient(tmp_path, ingredient):
    assert _xml_written_taken(_composite(tmp_path, ('', ingredient)), UNCORRECTED) is None


@pytest.mark.parametrize('ingredient', _INGREDIENTS, ids=['ingredients', 'pantry'])
@pytest.mark.parametrize('own', [
    [('', '{ingredient}' + _TAKEN_ELEMENT.format('1987-06-01T10:00:00'))],
    [('exif:DateTimeOriginal="1987-06-01T10:00:00"', '{ingredient}')],
    [('', '{ingredient}'), ('exif:DateTimeOriginal="1987-06-01T10:00:00"', '')],
    # An empty attribute or element is no date.
    [('exif:DateTimeOriginal=" "', '{ingredient}' + _TAKEN_ELEMENT.format('') + _TAKEN_ELEMENT.format('1987-06-01T10:00:00'))],
    [('exif:DateTimeOriginal=""', '{ingredient}'), ('exif:DateTimeOriginal="1987-06-01T10:00:00"', '')],
], ids=['element', 'attribute', 'second description', 'beside empty ones', 'after an empty attribute'])
def test_xml_writer_puts_back_the_photos_own_date_beside_an_ingredient(tmp_path, own, ingredient):
    image = _composite(tmp_path, *((attributes, children.format(ingredient=ingredient)) for attributes, children in own))
    assert _xml_written_taken(image, CORRECTED) == '2024-12-20T21:03:10'
    assert _xml_written_taken(image, RESET) == '1987-06-01T10:00:00'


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
    monkeypatch.setattr(xmp_export, '_read_xmp', unreadable)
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
    from processing.xmp_export import XmpRating, build_xmp
    paths = seed(seed_photos_prefix, ['2024:12:20 21:00:10'])
    apply(edition_client, photo_paths=paths, offset_seconds=180)
    with get_db() as conn:
        row = _fetch_file_rating_rows(conn, paths, None)[paths[0]]
    written = _attrs(build_xmp(XmpRating.from_row(row)))
    assert (written['CameraDateTimeOriginal'], written['TimeCorrection']) == ('2024-12-20T21:00:10', '+3m')


# --- The file's own date after an embed ------------------------------------------------

@pytest.mark.parametrize('tags,file_date', [
    (['-EXIF:CreateDate=2024:12:20 21:00:10'], '2024:12:20 21:00:10'),
    ([], None),                                                          # undated: the user's date is not the camera's
    (['-XMP-exif:DateTimeOriginal=2024:12:20 21:00:10', '-EXIF:CreateDate=2026:01:01 09:00:00'], '2024:12:20 21:00:10'),
    (['-XMP-exif:DateTimeOriginal=2024:12:20 21:00:10'], '2024:12:20 21:00:10'),
    (['-XMP-exif:DateTimeOriginal=1987'], '1987'),                       # a number in ExifTool's JSON
    (['-EXIF:DateTimeOriginal=2024:12:20 21:00:10', '-EXIF:CreateDate=2026:01:01 09:00:00'], '2024:12:20 21:00:10'),
])
def test_use_file_date_after_an_embed_is_never_the_correction(edition_client, seed_photos_prefix, tmp_path, exiftool,
                                                              tags, file_date):
    """Every reader of the file's date (batch, single, scan) skips the date Facet embedded; the reset keeps
    the recorded camera time, and the embed after it leaves the file with the date it had."""
    from api.routers.export import _fetch_file_rating_rows
    from exiftool.exiftool_batch import get_exif_batch, get_exif_single
    from processing.scorer import Facet
    from processing.xmp_export import XmpRating, write_metadata
    image = _image(tmp_path, 'embedded.jpg')
    if tags:
        _exiftool_set(exiftool, image, *tags)
    assert get_exif_batch([image])[image]['date_taken'] == file_date
    seed_photos_prefix(str(tmp_path), [dict(path=image, filename='embedded.jpg', date_taken=file_date)])
    apply(edition_client, photo_paths=[image],
          **(dict(offset_seconds=180) if file_date and len(file_date) == 19 else dict(set_date='2024:12:20 21:03:10')))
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
    with get_db() as conn:
        write_metadata(image, XmpRating.from_row(_fetch_file_rating_rows(conn, [image], None)[image]), embed_original=True)
    after = _read(exiftool, image)
    own_xmp = next((tag.split('=')[1] for tag in tags if tag.startswith('-XMP-exif')), None)
    left = after.get('XMP-exif:DateTimeOriginal')
    assert (left and str(left), after.get('ExifIFD:DateTimeOriginal')) == (own_xmp, original)
    assert not [name for name in after if 'Replaced' in name or name == 'XMP-facet:DateState']
    assert get_exif_batch([image])[image]['date_taken'] == file_date
    assert get_exif_single(image)['date_taken'] == file_date
    assert Facet.get_exif_data(None, image)['date_taken'] == file_date


def test_a_correction_read_back_from_exif_is_removed_from_the_xmp_and_named_as_one(edition_client, seed_photos_prefix, tmp_path,
                                                                                  exiftool):
    """An earlier version embedded it in EXIF too, and a scan read it back: the photo is uncorrected and shows it.

    The export takes Facet's own dates out, writes no correction, and keeps the camera time in the file:
    the photo's date is not that time.
    """
    from api.routers.export import _fetch_file_rating_rows
    from processing.xmp_export import XmpRating, write_metadata
    camera, corrected = '2024:12:20 21:00:10', '2024:12:20 21:03:10'
    image = _image(tmp_path, 'back.jpg')
    seed_photos_prefix(str(tmp_path), [dict(path=image, filename='back.jpg', date_taken=camera)])
    apply(edition_client, photo_paths=[image], offset_seconds=180)

    def export():
        with get_db() as conn:
            row = _fetch_file_rating_rows(conn, [image], None)[image]
        write_metadata(image, XmpRating.from_row(row), embed_original=True)
        return row
    export()
    _exiftool_set(exiftool, image, f'-EXIF:DateTimeOriginal={corrected}')
    with get_db() as conn, conn:
        conn.execute('UPDATE photos SET date_manually_set=0 WHERE path=?', (image,))
    row = export()
    assert (row['date_taken_camera'], row['time_correction'], row['past_corrections']) == (camera, '+3m', [corrected])
    after = _read(exiftool, image)
    assert after['ExifIFD:DateTimeOriginal'] == corrected
    assert after['XMP-facet:CameraDateTimeOriginal'] == '2024-12-20T21:00:10'
    assert not {'XMP-exif:DateTimeOriginal', 'XMP-photoshop:DateCreated', 'XMP-facet:DateState', 'XMP-facet:TimeCorrection'} & set(after)


@pytest.mark.parametrize('embed', [False, True], ids=['sidecar', 'embedded'])
def test_a_file_that_lost_its_date_keeps_the_camera_time(edition_client, seed_photos_prefix, tmp_path, exiftool, embed):
    """"Use file date" on a file without a date leaves the photo undated; the record and the exported camera time stay."""
    from api.routers.export import _fetch_file_rating_rows
    from processing.xmp_export import XmpRating, write_metadata
    camera = '2024:12:20 21:00:10'
    image = _image(tmp_path, 'lost.jpg')
    seed_photos_prefix(str(tmp_path), [dict(path=image, filename='lost.jpg', date_taken=camera)])
    apply(edition_client, photo_paths=[image], offset_seconds=180)

    def export():
        with get_db() as conn:
            row = _fetch_file_rating_rows(conn, [image], None)[image]
        return write_metadata(image, XmpRating.from_row(row), embed_original=embed)['sidecar']
    sidecar = export()
    answer = edition_client.delete('/api/photo/capture_date', params={'path': image})
    assert answer.status_code == 200, answer.text
    # An embedded packet carries the camera time, so there the file still has it.
    assert stored([image]) == [((camera if embed else None, 0), camera)]
    export()
    after = _read(exiftool, sidecar)
    assert 'XMP-exif:DateTimeOriginal' not in after and 'XMP-facet:DateState' not in after
    assert after.get('XMP-facet:CameraDateTimeOriginal') == (None if embed else '2024-12-20T21:00:10')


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


UNCORRECTED = dict(RESET, date_taken_camera=None)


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


_HAND_WRITTEN = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                 b'<rdf:Description xmlns:exif="http://ns.adobe.com/exif/1.0/" exif:DateTimeOriginal="1987-06-01T10:00:00"%b/>'
                 b'</rdf:RDF></x:xmpmeta>')


@pytest.mark.parametrize('content', [
    b'<?xml version="1.0" encoding="no-such-codec"?><x/>',
    b'<?xml version="1.0" encoding="shift_jis"?><x/>',
    _HAND_WRITTEN % b' note="Mum & Dad"',
    _HAND_WRITTEN % b' other:note="no such prefix"',
    b'<!DOCTYPE x:xmpmeta>' + _HAND_WRITTEN % b'',
    b'',
], ids=['unknown encoding', 'multi-byte encoding', 'bare ampersand', 'undeclared prefix', 'doctype', 'empty'])
@pytest.mark.parametrize('row', [CORRECTED, {}], ids=['corrected', 'uncorrected'])
@pytest.mark.parametrize('action', ['write', 'confirmed write', 'preview'])
def test_xml_writer_refuses_a_sidecar_it_cannot_parse(tmp_path, monkeypatch, content, row, action):
    """It may hold the only date of a scan: refused, already by the preview, and left as it was."""
    from processing import xmp_export
    monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: False)
    image = _image(tmp_path, 'odd.jpg')
    sidecar = tmp_path / 'odd.jpg.xmp'
    sidecar.write_bytes(content)
    with pytest.raises(xmp_export.MetadataPreconditionError):
        if action == 'write':
            xmp_export.write_sidecar(image, _rating(row), overwrite=True)
        elif action == 'confirmed write':
            xmp_export.write_confirmed_metadata(image, _rating(row), target=str(sidecar), writer='xml',
                                                expected_identity=xmp_export._preview_packet_identity(str(sidecar)))
        else:
            xmp_export.preview_metadata_write(image, _rating(row), overwrite=True)
    assert sidecar.read_bytes() == content
    assert sorted(entry.name for entry in tmp_path.iterdir()) == ['odd.jpg', 'odd.jpg.xmp']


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


# --- Dates that must never become unrecoverable -----------------------------------------

UNKNOWN_FORMS = ['circa 1950', 'False', '0', '15.06.1987', '06/15/1987', '0000:00:00 00:00:00', '1987:06:01 10', '1987:13:01']
EXACT_FORMS = ['1950', '1950:06', '1950:06:01', '1950:06:01 10:00', '1950:06:01 10:00:00', '1950:06:01 10:00:00.25',
               '1950:06:01 10:00:00Z', '1950:06:01 10:00:00.5+05:30', '1950:06:01 10:00Z',
               '2024-12-20T21:03-08:00']  # ISO, as XMP stores it: ExifTool shows 2024:12:20 21:03-08:00


def _put_taken(exe, target, value):
    """Store ``value`` as ``exif:DateTimeOriginal`` the way another program can: ExifTool itself would cut it."""
    import xml.etree.ElementTree as ET
    from processing.xmp_export import NS_EXIF, NS_RDF
    embedded = not target.endswith('.xmp')
    if embedded:
        xml = subprocess.check_output([exe, '-b', '-XMP', target])
        xml = xml or f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="{NS_RDF}"><rdf:Description rdf:about=""/></rdf:RDF></x:xmpmeta>'.encode()
    else:
        with open(target, 'rb') as handle:
            xml = handle.read()
    root = ET.fromstring(xml.strip())
    tag = f'{{{NS_EXIF}}}DateTimeOriginal'
    descriptions = list(root.iter(f'{{{NS_RDF}}}Description'))
    for desc in descriptions:
        desc.attrib.pop(tag, None)
        for node in desc.findall(tag):
            desc.remove(node)
    descriptions[0].set(tag, value)
    packet = target + '.packet' if embedded else target
    with open(packet, 'wb') as handle:
        handle.write(ET.tostring(root, encoding='utf-8'))
    if embedded:
        subprocess.run([exe, '-q', '-overwrite_original', f'-XMP<={packet}', target], check=True)
        os.remove(packet)


def _bytes(path):
    with open(path, 'rb') as handle:
        return handle.read()


@pytest.mark.parametrize('embed', [False, True], ids=['sidecar', 'embedded'])
def test_a_date_exiftool_cannot_write_back_is_never_replaced(tmp_path, exiftool, embed):
    """The corrected export is refused with the value in the message and changes nothing; other exports still work."""
    from processing.xmp_export import MetadataPreconditionError, XmpRating, write_metadata
    for index, value in enumerate(UNKNOWN_FORMS):
        image = _image(tmp_path, f'{index}.jpg')
        sidecar = write_metadata(image, XmpRating(), embed_original=embed)['sidecar']
        target = image if embed else sidecar
        _put_taken(exiftool, target, value)
        assert str(_read(exiftool, target)['XMP-exif:DateTimeOriginal']) == value
        before = _bytes(image), _bytes(sidecar)
        with pytest.raises(MetadataPreconditionError, match=re.escape(f'"{value}"')):
            write_metadata(image, _rating(CORRECTED), embed_original=embed)
        assert (_bytes(image), _bytes(sidecar)) == before
        write_metadata(image, _rating(RESET), embed_original=embed)
        assert str(_read(exiftool, target)['XMP-exif:DateTimeOriginal']) == value


def test_a_reset_that_would_cut_the_kept_date_is_refused(tmp_path, exiftool):
    """The plain-XML writer keeps a date in any form; ExifTool could not put this one back, so the reset waits."""
    from processing.xmp_export import UnrestorableDateError, write_metadata, write_sidecar
    image = _image(tmp_path, 'scan.jpg')
    sidecar = write_sidecar(image, _rating(UNCORRECTED), overwrite=True)['sidecar']
    _put_taken(exiftool, sidecar, 'circa 1950')
    write_sidecar(image, _rating(CORRECTED), overwrite=True)
    assert _read(exiftool, sidecar)['XMP-facet:DateTimeOriginalReplaced'] == 'circa 1950'
    before = _bytes(image), _bytes(sidecar)
    with pytest.raises(UnrestorableDateError, match='"circa 1950"'):
        write_metadata(image, _rating(RESET))
    assert (_bytes(image), _bytes(sidecar)) == before


@pytest.mark.parametrize('embed', [False, True], ids=['sidecar', 'embedded'])
def test_every_accepted_date_form_comes_back_exactly(tmp_path, exiftool, embed):
    from processing.xmp_export import XmpRating, write_metadata
    for index, value in enumerate(EXACT_FORMS):
        image = _image(tmp_path, f'{index}.jpg')
        sidecar = write_metadata(image, XmpRating(), embed_original=embed)['sidecar']
        target = image if embed else sidecar
        _put_taken(exiftool, target, value)
        for row in (CORRECTED, RESET):
            write_metadata(image, _rating(row), embed_original=embed)
        assert str(_read(exiftool, target)['XMP-exif:DateTimeOriginal']) == _shown(value)


@pytest.mark.parametrize('embed', [False, True], ids=['sidecar', 'embedded'])
@pytest.mark.parametrize('file_date', [None, '2024:12:20 21:00:10'], ids=['undated', 'dated'])
def test_a_library_without_the_correction_leaves_it_in_the_file(tmp_path, exiftool, embed, file_date):
    """A rebuilt or second library exports the photo: Facet's dates stay, for an undated scan they are the only ones."""
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'scan.jpg')
    sidecar = write_metadata(image, _rating(CORRECTED), embed_original=embed)['sidecar']
    targets = [sidecar, image] if embed else [sidecar]
    before = [_read(exiftool, target) for target in targets]
    write_metadata(image, _rating(dict(date_taken=file_date, date_manually_set=0)), embed_original=embed)
    assert [_read(exiftool, target) for target in targets] == before
    assert before[0]['XMP-exif:DateTimeOriginal'] == '2024:12:20 21:03:10'


def _other(date, manually_set):
    """The photo in a rebuilt library, which knows only the corrections made in it."""
    return _rating(dict(date_taken=date, date_manually_set=manually_set,
                        past_corrections=[] if manually_set else ['2001:01:01 00:00:00']))


@pytest.mark.parametrize('writer', ['sidecar', 'embedded', 'xml'])
def test_a_correction_from_another_library_comes_back_after_the_reset(tmp_path, exiftool, writer):
    """Library A dates an undated scan 1987, a rebuilt one sets 2001 and resets: 1987 is the only date there is."""
    from processing.xmp_export import write_metadata, write_sidecar
    image = _image(tmp_path, 'scan.jpg')
    target = image if writer == 'embedded' else image + '.xmp'

    def export(rating):
        if writer == 'xml':
            write_sidecar(image, rating, overwrite=True)
        else:
            write_metadata(image, rating, embed_original=writer == 'embedded')
    export(_rating(dict(date_taken='1987:06:01 10:00:00', date_manually_set=1)))
    export(_other('2001:01:01 00:00:00', 1))
    export(_other('2001:01:01 00:00:00', 1))
    packet = _read(exiftool, target)
    assert (packet['XMP-exif:DateTimeOriginal'], _shown(packet['XMP-facet:DateTimeOriginalReplaced'])) == (
        '2001:01:01 00:00:00', '1987:06:01 10:00:00')
    export(_other(None, 0))
    packet = _read(exiftool, target)
    assert packet['XMP-exif:DateTimeOriginal'] == '1987:06:01 10:00:00'
    assert not [name for name in packet if name.startswith('XMP-facet:Date')]


@pytest.mark.parametrize('again,left', [('2024:12:20 21:01:00', None), ('2024:12:20 21:09:00', '2024:12:20 21:01:00')],
                         ids=['same date', 'other date'])
def test_removing_a_correction_that_was_reset_before_the_list_existed(tmp_path, exiftool, again, left):
    """The library has no record of it: set to exactly that date it learns it, any other date only covers it."""
    image = _image(tmp_path, 'old.jpg')
    _exiftool_set(exiftool, image, '-EXIF:DateTimeOriginal=2024:12:20 21:00:10')
    library = _Library(str(tmp_path / 'one.db'), image)
    assert library.export(False) is None
    sidecar = image + '.xmp'
    _exiftool_set(exiftool, sidecar, '-XMP-facet:DateState=set', '-XMP-exif:DateTimeOriginal=2024:12:20 21:01:00')
    assert library.export(False) is None
    assert _read(exiftool, sidecar)['XMP-exif:DateTimeOriginal'] == '2024:12:20 21:01:00'
    library.correct(again)
    assert library.export(False) is None
    library.reset()
    assert library.export(False) is None
    assert _read(exiftool, sidecar).get('XMP-exif:DateTimeOriginal') == left
    library.conn.close()


@pytest.fixture
def scan_beside_a_good_photo(edition_client, seed_photos_prefix, tmp_path, exiftool, monkeypatch):
    """``(good, scan)``: two corrected photos; another program dated the scan "circa 1950"."""
    from api import config
    from processing.xmp_export import XmpRating, write_metadata
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    good, scan = _image(tmp_path, 'good.jpg'), _image(tmp_path, 'scan.jpg')
    for target in (scan, write_metadata(scan, XmpRating())['sidecar']):
        _put_taken(exiftool, target, 'circa 1950')
    seed_photos_prefix(str(tmp_path), [dict(path=path, filename=os.path.basename(path)) for path in (good, scan)])
    apply(edition_client, photo_paths=[good, scan], set_date='1950:06:01 10:00:00')
    return good, scan


@pytest.mark.parametrize('route,status', [('/api/photo/export_xmp', 412), ('/api/photo/embed_metadata', 412),
                                          ('/api/export/preview', 409)])
def test_a_refused_date_is_named_to_the_user(edition_client, scan_beside_a_good_photo, caplog, route, status):
    """The answer names the date and the photo, never its folder; the server log has the full path."""
    good, scan = scan_beside_a_good_photo
    body = {'paths': [good, scan], 'mode': 'sidecars'} if status == 409 else {'path': scan}
    response = edition_client.post(route, json=body)
    assert response.status_code == status, response.text
    answer = response.json()
    assert answer['detail'].startswith('scan.jpg: ') and '"circa 1950"' in answer['detail']
    assert (answer['code'], answer['value'], answer['source_name']) == ('unrestorable_date', 'circa 1950', 'scan.jpg')
    assert os.path.dirname(scan) not in response.text
    assert [record for record in caplog.records if scan in record.getMessage() and 'circa 1950' in record.getMessage()]
    if status == 409:
        assert response.headers['cache-control'] == 'no-store'
        batch = edition_client.post('/api/export/sidecars', json={'paths': [good, scan]}).json()
        assert (batch['written'], batch['errors'], batch['first_error']) == (1, 1, answer['detail'])


@pytest.mark.parametrize('writer', ['exiftool', 'xml'])
@pytest.mark.parametrize('content', [_HAND_WRITTEN % b' note="Mum & Dad"', b'<?xml version="1.0" encoding="no-such-codec"?><x/>'],
                         ids=['bare ampersand', 'unknown encoding'])
def test_a_preview_names_the_photo_whose_sidecar_cannot_be_parsed(edition_client, seed_photos_prefix, tmp_path, exiftool,
                                                                   monkeypatch, caplog, writer, content):
    from api import config
    from processing import xmp_export
    monkeypatch.setattr(xmp_export, 'exiftool_available', lambda: writer == 'exiftool')
    monkeypatch.setitem(config.VIEWER_CONFIG, 'scan_directories', [str(tmp_path)])
    good, scan = _image(tmp_path, 'good.jpg'), _image(tmp_path, 'scan.jpg')
    (tmp_path / 'scan.jpg.xmp').write_bytes(content)
    seed_photos_prefix(str(tmp_path), [dict(path=path, filename=os.path.basename(path)) for path in (good, scan)])
    response = edition_client.post('/api/export/preview', json={'paths': [good, scan], 'mode': 'sidecars', 'overwrite': True})
    assert response.status_code == 409, response.text
    assert response.json() == {'detail': 'scan.jpg: Existing metadata needs repair before exporting',
                               'code': 'metadata_repair', 'source_name': 'scan.jpg'}
    assert response.headers['cache-control'] == 'no-store'
    assert [record for record in caplog.records if scan in record.getMessage()]
    assert (tmp_path / 'scan.jpg.xmp').read_bytes() == content


def test_the_job_receipt_names_the_refused_photo(edition_client, scan_beside_a_good_photo):
    from db import DEFAULT_DB_PATH
    from tests._sidecar_helpers import settle_sidecar_job
    good, scan = scan_beside_a_good_photo
    started = edition_client.post('/api/export/sidecar_jobs', json={'paths': [good, scan]})
    assert started.status_code == 202, started.text
    settle_sidecar_job(DEFAULT_DB_PATH, started.json()['id'], 'test')
    receipt = edition_client.get(f"/api/export/sidecar_jobs/{started.json()['id']}")
    result = receipt.json()
    assert (result['written'], result['errors'], result['first_error_code']) == (1, 1, 'unrestorable_date')
    assert (result['first_error_value'], result['first_error_source_name']) == ('circa 1950', 'scan.jpg')
    assert os.path.dirname(scan) not in receipt.text


@pytest.mark.parametrize('value,shown', [('circa 1950', 'circa 1950'), ('a "quoted"\ndate', 'a "quoted" date'),
                                         ('x' * 5000, 'x' * 59 + '…')], ids=['short', 'quoted', 'long'])
@pytest.mark.parametrize('name', ['scan.jpg', 'a: "b"\n{value}.jpg', 'n' * 251 + '.jpg'], ids=['plain', 'odd', 'longest'])
def test_the_job_receipt_reads_the_refusal_back(tmp_path, value, shown, name):
    from api import sidecar_jobs
    from processing.xmp_export import UnrestorableDateError
    from tests._sidecar_helpers import settle_sidecar_job
    message = sidecar_jobs.unrestorable_date_message(UnrestorableDateError(value), name)
    db = str(tmp_path / 'library.db')
    started = sidecar_jobs.start(db, None, ['photo'], lambda photo: {'written': 0, 'skipped': 0, 'errors': 1, 'first_error': message})
    public = settle_sidecar_job(db, started['id'], None)
    assert (public['first_error'], public['first_error_code']) == (message, 'unrestorable_date')
    assert (public['first_error_value'], public['first_error_source_name']) == (shown, name)
    other = sidecar_jobs._public({'first_error': 'Private failure at /private/x.jpg'}, cancel_requested=False)
    assert (other['first_error_code'], other['first_error_value'], other['first_error_source_name']) == ('write_failed', None, None)


def test_xml_writer_of_a_library_without_the_correction_carries_it_over(tmp_path):
    from processing.xmp_export import _sidecar_held, write_sidecar
    image = _image(tmp_path, 'scan.jpg')
    sidecar = write_sidecar(image, _rating(CORRECTED), overwrite=True)['sidecar']
    before = _sidecar_held(sidecar)[0]
    assert before.taken == before.created == '2024-12-20T21:03:10'
    write_sidecar(image, _rating(dict(date_taken=None, date_manually_set=0)), overwrite=True)
    assert _sidecar_held(sidecar)[0] == before


def test_a_camera_time_this_library_does_not_know_stays(tmp_path, exiftool):
    """Corrected in a library that has no camera time: the one in the file is kept, and the correction follows it."""
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'legacy.jpg')
    sidecar = write_metadata(image, _rating(CORRECTED))['sidecar']
    write_metadata(image, _rating(dict(CORRECTED, date_taken='2024:12:20 21:05:10', date_taken_camera=None)))
    packet = _read(exiftool, sidecar)
    assert (packet['XMP-facet:CameraDateTimeOriginal'], packet['XMP-facet:TimeCorrection']) == ('2024-12-20T21:00:10', '+5m')
    # The reset library has another date than that camera time: nothing else holds it, so it stays.
    write_metadata(image, _rating(dict(RESET, date_taken=None, past_corrections=['2024:12:20 21:05:10'])))
    packet = _read(exiftool, sidecar)
    assert packet['XMP-facet:CameraDateTimeOriginal'] == '2024-12-20T21:00:10'
    assert 'XMP-exif:DateTimeOriginal' not in packet and 'XMP-facet:TimeCorrection' not in packet


@pytest.mark.parametrize('iptc,created', [
    (['-IPTC:DateCreated=1950:06:01'], None),
    (['-IPTC:DateCreated=2024:12:20', '-IPTC:TimeCreated=09:00:00+00:00'], None),
    (['-IPTC:DateCreated=2024:12:20'], '2024:12:20 21:03:10'),
])
def test_no_date_created_beside_a_different_iptc_date(tmp_path, exiftool, iptc, created):
    """MWG readers take photoshop:DateCreated before the IPTC date, so adding one would hide the scan's true date."""
    from processing.xmp_export import write_metadata
    image = _image(tmp_path, 'iptc.jpg')
    _exiftool_set(exiftool, image, *iptc)
    write_metadata(image, _rating(CORRECTED), embed_original=True)
    assert _date_created(exiftool, image) == created
    assert _read(exiftool, image)['XMP-exif:DateTimeOriginal'] == '2024:12:20 21:03:10'


class _Library:
    """A Facet database with one photo, driven the way the API drives it."""

    def __init__(self, path, image):
        from db.schema import init_database
        from exiftool.exiftool_batch import get_exif_batch
        init_database(path)
        self.conn, self.image, self.corrections = sqlite3.connect(path), image, set()
        self.conn.row_factory = sqlite3.Row
        self.conn.execute('INSERT INTO photos(path, filename, date_taken) VALUES (?, ?, ?)',
                          (image, os.path.basename(image), get_exif_batch([image])[image]['date_taken']))

    def correct(self, date):
        from db.camera_dates import record_camera_dates
        row = dict(self.conn.execute('SELECT path, date_taken, date_manually_set FROM photos').fetchone())
        record_camera_dates(self.conn, [row])
        self.corrections.add(date)
        self.conn.execute('UPDATE photos SET date_taken=?, date_manually_set=1', (date,))
        self.conn.commit()

    def reset(self):
        from db.camera_dates import date_after_reset
        from exiftool.exiftool_batch import get_exif_batch
        date = get_exif_batch([self.image])[self.image]['date_taken']
        self.conn.execute('UPDATE photos SET date_taken=?, date_manually_set=0', (date,))
        self.conn.execute('UPDATE photos SET date_taken=?', (date_after_reset(self.conn, self.image, date),))
        self.conn.commit()

    def export(self, embed, *, plain_xml=False):
        """The date the export was refused for, or ``None`` when the file holds all of it; no other failure is accepted."""
        from processing import xmp_export
        with pytest.MonkeyPatch.context() as patch:
            if plain_xml:  # as on a computer without ExifTool
                patch.setattr(xmp_export, 'exiftool_available', lambda: False)
                patch.setattr(xmp_export, 'sidecar_path', lambda image, overwrite: image + '.xmp')
            write, refused = xmp_export.write_metadata, []

            def recorded(*args, **kwargs):
                try:
                    return write(*args, **kwargs)
                except xmp_export.UnrestorableDateError as ex:
                    refused.append(ex.value)
                    raise
            patch.setattr(xmp_export, 'write_metadata', recorded)
            result = xmp_export.export_sidecars(self.conn, embed_original=embed)
            assert (result['written'] + result['unchanged'], result['errors']) == (1 - len(refused), len(refused)), result
            return refused[0] if refused else None


def _shown(date):
    """A date as ExifTool shows it: Facet's own fields hold the ISO form the plain-XML writer copied."""
    return date[:10].replace('-', ':') + date[10:].replace('T', ' ') if date and re.match('[0-9]{4}-', date) else date


SEQUENCE_DATES = ['1950:06:01', '1961:02:03 04:05:06', '1972:01:01 10:00:00.5+05:30', 'circa 1950', '15.06.1987']


@pytest.mark.parametrize('seed_number', range(12))
def test_no_sequence_of_actions_loses_a_date_facet_found_in_the_file(tmp_path, exiftool, seed_number):
    """Correct, export, reset, foreign edit, rebuild and a second library, in random order.

    After every step the file still has, in ``exif:DateTimeOriginal`` or
    ``facet:DateTimeOriginalReplaced``, the date another program put there last; its
    ``photoshop:DateCreated`` and EXIF dates never change; a refused export changes nothing; and a
    correction in the file is only taken out by a library that had it, and one written over it keeps it
    while no older date is kept.
    """
    import random
    rng = random.Random(seed_number)
    image = _image(tmp_path, 'scan.jpg')
    embed = bool(seed_number % 2)
    exif = '2024:12:20 21:00:10' if seed_number % 3 == 0 else None
    if exif:
        _exiftool_set(exiftool, image, f'-EXIF:DateTimeOriginal={exif}')
    created = '1949:05:05' if seed_number % 4 < 2 else None
    libraries = [_Library(str(tmp_path / 'a0.db'), image), _Library(str(tmp_path / 'b0.db'), image)]
    assert libraries[0].export(embed) is None
    targets = [image + '.xmp'] + ([image] if embed else [])
    foreign: dict[str, str] = {}
    if created:
        for target in targets:
            _exiftool_set(exiftool, target, f'-XMP-photoshop:DateCreated={created}')

    def check(trail):
        for target in targets:
            packet = _read(exiftool, target)
            if target in foreign:
                held = [_shown(packet.get(f'XMP-{name}')) for name in ('exif:DateTimeOriginal', 'facet:DateTimeOriginalReplaced')]
                assert foreign[target] in held, (trail, target, packet)
            if created:
                assert packet['XMP-photoshop:DateCreated'] == created, (trail, target)
            if target == image:
                assert packet.get('ExifIFD:DateTimeOriginal') == exif, (trail, target)

    trail = []
    for step in range(12):
        library = rng.choice(libraries)
        name = 'a' if library is libraries[0] else 'b'
        action = rng.choice(['correct', 'correct', 'export', 'export', 'export', 'reset', 'edit', 'rebuild'])
        trail.append(f'{name}:{action}')
        if action == 'correct':
            library.correct(f'2024:12:2{rng.randrange(1, 9)} 08:00:0{rng.randrange(10)}')
        elif action == 'reset':
            library.reset()
        elif action == 'edit':
            target, value = rng.choice(targets), rng.choice(SEQUENCE_DATES)
            _put_taken(exiftool, target, value)
            foreign[target] = value
        elif action == 'rebuild':
            library.conn.close()
            libraries[libraries.index(library)] = _Library(str(tmp_path / f'{name}{step + 1}.db'), image)
        else:
            before = [_bytes(target) for target in targets]
            packets = [_read(exiftool, target) for target in targets]
            corrected = library.conn.execute('SELECT date_manually_set FROM photos').fetchone()[0]
            refused = library.export(embed, plain_xml=not embed and rng.random() < 0.4)
            if refused is not None:
                trail[-1] += ' refused'
                assert refused in UNKNOWN_FORMS and refused in foreign.values(), (trail, refused)
                assert [_bytes(target) for target in targets] == before, trail
            for target, packet in zip(targets, packets):
                taken, written = (packet.get(f'XMP-{name}') for name in ('exif:DateTimeOriginal', 'facet:DateTimeOriginalWritten'))
                if corrected and taken and _shown(taken) not in library.corrections:
                    after = _read(exiftool, target)
                    kept = _shown(after.get('XMP-facet:DateTimeOriginalReplaced') or after['XMP-exif:DateTimeOriginal'])
                    assert kept in (_shown(taken), _shown(packet.get('XMP-facet:DateTimeOriginalReplaced'))), (trail, target)
                if written and not corrected and _shown(written) not in library.corrections:
                    after = _read(exiftool, target)
                    assert {name: _shown(value) for name, value in after.items()} == {
                        name: _shown(value) for name, value in packet.items()}, (trail, target)
        check(trail)
    # At the end a new library corrects, exports and resets: the date it found is back in its own field.
    found = {target: _read(exiftool, target) for target in targets}
    final = _Library(str(tmp_path / 'final.db'), image)
    final.correct('2024:12:29 09:00:00')
    refused = final.export(embed)
    if refused is None:
        final.reset()
        # Refused only for a value the plain-XML writer replaced and ExifTool could not write back.
        refused = final.export(embed)
        if refused is None:
            for target in targets:
                packet = found[target]
                older = foreign.get(target) or packet.get('XMP-facet:DateTimeOriginalReplaced') or packet.get('XMP-exif:DateTimeOriginal')
                assert _read(exiftool, target).get('XMP-exif:DateTimeOriginal') == _shown(older), (trail, target)
    assert refused is None or refused in UNKNOWN_FORMS and refused in foreign.values(), (trail, refused)
    check(trail)
    for library in (*libraries, final):
        library.conn.close()


@pytest.mark.parametrize('embed', [False, True], ids=['sidecar', 'embedded'])
def test_a_refused_date_touches_neither_the_file_nor_a_leftover_temporary_file(tmp_path, exiftool, embed):
    """The refusal comes before the clean-up of what a killed ExifTool left; score stars are planned with it."""
    from processing.xmp_export import UnrestorableDateError, XmpRating, write_metadata
    image = _image(tmp_path, 'scan.jpg')
    sidecar = write_metadata(image, XmpRating())['sidecar']
    target = image if embed else sidecar
    _put_taken(exiftool, target, 'circa 1950')
    files = [image, sidecar, image + '_exiftool_tmp', sidecar + '_exiftool_tmp']
    for leftover in files[2:]:
        with open(leftover, 'wb') as handle:
            handle.write(b'half written')
        os.utime(leftover, (1, 1))
    before = [_bytes(path) for path in files]
    for stars in (False, True):
        rating = _rating(dict(CORRECTED, aggregate=9.9, reviewed_fields=()))
        rating.apply_score_mapping({'score_to_rating': {'enabled': stars}})
        assert rating.stars_from_score is stars
        with pytest.raises(UnrestorableDateError):
            write_metadata(image, rating, embed_original=embed)
        assert [_bytes(path) for path in files] == before
    assert sorted(os.path.basename(path) for path in files) == sorted(os.listdir(tmp_path))
