"""Explicit hierarchy transport, separate from literal flat keyword names."""

import hashlib
import json
import sqlite3
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from db.keyword_hierarchy import (
    HierarchyError, create_keyword_hierarchy_schema, load_hierarchy_map,
    remove_assignment,
)
from processing.xmp_export import (
    NS_DC, NS_FACET, NS_LR, NS_RDF, XmpRating, build_xmp, exiftool_available, write_metadata,
)
from processing.xmp_import import import_sidecars
from tests._keyword_helpers import assign_path, load_vocabulary, photo_hierarchies


def values(root, namespace, field):
    return [node.text for node in root.findall(f'.//{{{namespace}}}{field}/{{{NS_RDF}}}Bag/{{{NS_RDF}}}li')]


def state(root, field):
    desc = root.find(f'.//{{{NS_RDF}}}Description')
    return json.loads(desc.get(f'{{{NS_FACET}}}{field}'))


def test_explicit_paths_keep_commas_slashes_and_generated_provenance_separate():
    rating = XmpRating.from_row({'tags': ['literal|flat', 'literal/slash'],
        'hierarchy_paths': ['Places|City, Coast', 'Animals|Wild/Cat'],
        'category': 'portrait', 'person_names': ['Alice']})
    root = ET.fromstring(build_xmp(rating))
    assert values(root, NS_LR, 'hierarchicalSubject') == [
        'Category|portrait', 'People|Alice', 'Places|City, Coast', 'Animals|Wild/Cat']
    assert values(root, NS_DC, 'subject') == [
        'literal|flat', 'literal/slash', 'Alice', 'Places|City, Coast', 'Animals|Wild/Cat']
    marker = state(root, 'HierarchyState')
    assert marker['ai'] == ['Category|portrait', 'People|Alice']
    assert marker['manual'] == ['Places|City, Coast', 'Animals|Wild/Cat']
    assert state(root, 'KeywordState')['manual'] == marker['manual']
    for invalid in ['Animals|Cat', ['Animals||Cat'], [1], ['a'] * 51]:
        with pytest.raises(HierarchyError):
            XmpRating.from_row({'hierarchy_paths': invalid})


def test_bulk_loader_is_scoped_bounded_and_read_only():
    with sqlite3.connect(':memory:') as conn:
        conn.execute('CREATE TABLE photos(path TEXT PRIMARY KEY)')
        before = list(conn.iterdump())
        assert load_hierarchy_map(conn, ['visible']) == {}
        assert list(conn.iterdump()) == before
        create_keyword_hierarchy_schema(conn)
        conn.executemany('INSERT INTO photos VALUES(?)', [('visible',), ('hidden',)])
        leaf, _ = assign_path(conn, 'visible', ['Visible', 'Cat'], source='xmp', imported_path='VISIBLE|cat')
        hidden, _ = assign_path(conn, 'hidden', ['Private', 'Cat'])
        # Invalid unrelated private ancestry must not even enter this read.
        conn.execute("UPDATE keyword_nodes SET name_key='broken' WHERE id=?", (hidden,))
        before = list(conn.iterdump())
        result = load_hierarchy_map(conn, ['visible', 'visible'])
        assert result == {'visible': [{'node_id': leaf, 'segments': ['Visible', 'Cat'],
            'source': 'xmp', 'exported_path': 'VISIBLE|cat'}]}
        assert load_hierarchy_map(conn, []) == {}
        with pytest.raises(HierarchyError, match='budget'):
            load_hierarchy_map(conn, ['visible'], max_bytes=1)
        assert list(conn.iterdump()) == before


def test_import_roundtrip_uses_only_explicit_paths_and_respects_removed_assignments(tmp_path):
    from db.schema import init_database
    image = tmp_path / 'photo.jpg'
    image.write_bytes(b'original fixture bytes')
    sidecar = Path(str(image) + '.xmp')
    sidecar.write_text(build_xmp(XmpRating(tags=['literal|flat', 'literal/slash'],
        hierarchy_paths=['Animals|Domestic|Cat', 'Animals|Wild|Cat'],
        category='portrait', person_names=['Alice'])), encoding='utf-8')
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('INSERT INTO photos(path,tags) VALUES(?,?)', (str(image), 'machine'))
        conn.commit()
        before = list(conn.iterdump())
        planned = import_sidecars(conn, fields=['keywords'], dry_run=True)
        assert planned['hierarchy_updated'] == 2
        assert list(conn.iterdump()) == before
        result = import_sidecars(conn, fields=['keywords'])
        assert result['hierarchy_updated'] == 2
        assigned = photo_hierarchies(conn, str(image))
        assert [item['exported_path'] for item in assigned] == ['Animals|Domestic|Cat', 'Animals|Wild|Cat']
        tags = {row[0] for row in conn.execute('SELECT tag FROM photo_manual_tags')}
        assert tags == {'literal|flat', 'literal/slash', 'alice'}
        assert conn.execute('SELECT tags FROM photos').fetchone()[0] == 'machine'
        assert import_sidecars(conn, fields=['keywords'])['hierarchy_updated'] == 0
        remove_assignment(conn, str(image), assigned[0]['node_id'])
        conn.commit()
        before = list(conn.iterdump())
        assert import_sidecars(conn, fields=['keywords'])['hierarchy_updated'] == 0
        assert list(conn.iterdump()) == before
        assert image.read_bytes() == b'original fixture bytes'


def test_legacy_facet_packet_without_hierarchy_state_skips_generated_category_and_people(tmp_path):
    """Facet <= 1.28 wrote Category|/People| paths with a KeywordState but no HierarchyState."""
    from db.schema import init_database
    legacy, foreign = tmp_path / 'legacy.jpg', tmp_path / 'foreign.jpg'
    root = ET.fromstring(build_xmp(XmpRating(hierarchy_paths=['Places|Coast'],
                                             category='portrait', person_names=['Alice'])))
    root.find(f'.//{{{NS_RDF}}}Description').attrib.pop(f'{{{NS_FACET}}}HierarchyState')
    Path(str(legacy) + '.xmp').write_bytes(ET.tostring(root))
    root.find(f'.//{{{NS_RDF}}}Description').attrib.pop(f'{{{NS_FACET}}}KeywordState')
    Path(str(foreign) + '.xmp').write_bytes(ET.tostring(root))
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        for image in (legacy, foreign):
            image.write_bytes(b'fixture')
            conn.execute('INSERT INTO photos(path,category) VALUES(?,?)', (str(image), 'portrait'))
        conn.commit()
        preview = import_sidecars(conn, fields=['keywords'], dry_run=True)
        by_path = {entry['path']: entry['diagnostics'] for entry in preview['entries']}
        # The legacy rule cannot tell a typed path from a generated one, so each one it sets aside is reported.
        assert [d for d in by_path[str(legacy)] if d['reason'] == 'legacy_generated_path'] == [
            {'field': 'hierarchy', 'value': 'Category|portrait', 'reason': 'legacy_generated_path'},
            {'field': 'hierarchy', 'value': 'People|Alice', 'reason': 'legacy_generated_path'}]
        assert not [d for d in by_path.get(str(foreign), []) if d['reason'] == 'legacy_generated_path']
        import_sidecars(conn, fields=['keywords'])
        assert [item['exported_path'] for item in photo_hierarchies(conn, str(legacy))] == ['Places|Coast']
        # Another editor's packet carries no Facet marker: its Category| path is the user's.
        assert [item['exported_path'] for item in photo_hierarchies(conn, str(foreign))] == [
            'Category|portrait', 'People|Alice', 'Places|Coast']


def test_released_schema_dry_run_plans_hierarchy_without_migration(tmp_path):
    image = tmp_path / 'old.jpg'
    image.write_bytes(b'original')
    Path(str(image) + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=['Places|Coast'])), encoding='utf-8')
    db = tmp_path / 'old.db'
    with sqlite3.connect(db) as conn:
        schema = Path(__file__).parent / 'fixtures' / 'photo_stacks_v1_23_1_schema.sql'
        conn.executescript(schema.read_text(encoding='utf-8'))
        conn.execute('INSERT INTO photos(path) VALUES(?)', (str(image),))
        conn.commit()
        tables_before = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    before = db.read_bytes()
    with sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True) as conn:
        conn.row_factory = sqlite3.Row
        result = import_sidecars(conn, fields=['keywords'], dry_run=True)
        assert result['hierarchy_updated'] == 1
        assert result['entries'][0]['changes']['hierarchy']['assigned'] == ['Places|Coast']
        assert [row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")] == [row[0] for row in tables_before]
    assert db.read_bytes() == before


def test_released_schema_write_import_refuses_hierarchy_without_migrating(tmp_path):
    # The write path's guard reads the import's one schema snapshot: a plan
    # that carries hierarchy on a schema without the hierarchy tables must
    # refuse rather than create them behind the operator's back.
    image = tmp_path / 'old.jpg'
    image.write_bytes(b'original')
    Path(str(image) + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=['Places|Coast'])), encoding='utf-8')
    db = tmp_path / 'old.db'
    with sqlite3.connect(db) as conn:
        schema = Path(__file__).parent / 'fixtures' / 'photo_stacks_v1_23_1_schema.sql'
        conn.executescript(schema.read_text(encoding='utf-8'))
        conn.execute('INSERT INTO photos(path) VALUES(?)', (str(image),))
        conn.commit()
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        with pytest.raises(HierarchyError, match='Initialize the database schema'):
            import_sidecars(conn, fields=['keywords'], dry_run=False)
        assert conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='photo_keyword_nodes'").fetchone() is None


def test_import_cap_and_user_authority_refuse_without_creating_speculative_nodes():
    from db.keyword_hierarchy import plan_path_import
    with sqlite3.connect(':memory:') as conn:
        conn.execute('CREATE TABLE photos(path TEXT PRIMARY KEY)')
        conn.execute("INSERT INTO photos VALUES('photo')")
        create_keyword_hierarchy_schema(conn)
        assign_path(conn, 'photo', ['Owned', 'Cat'])
        before = list(conn.iterdump())
        plan, diagnostics = plan_path_import(conn, 'photo', ['owned|CAT'], load_vocabulary(conn, 'photo'))
        assert plan == [] and diagnostics[0]['reason'] == 'local_hierarchy_edit'
        plan, diagnostics = plan_path_import(conn, 'photo', [f'New|Tag{i}' for i in range(50)],
                                             load_vocabulary(conn, 'photo'))
        assert plan == [] and diagnostics[-1]['reason'] == 'hierarchy_cap'
        assert list(conn.iterdump()) == before


def test_generated_path_formatting_changes_do_not_mint_manual_classifications(tmp_path):
    from db.schema import init_database
    image = tmp_path / 'photo.jpg'
    image.write_bytes(b'original')
    root = ET.fromstring(build_xmp(XmpRating(person_names=['Alice'], hierarchy_paths=['Places|Coast'])))
    for node in root.findall(f'.//{{{NS_LR}}}hierarchicalSubject/{{{NS_RDF}}}Bag/{{{NS_RDF}}}li'):
        node.text = ' People  | ALICE ' if node.text == 'People|Alice' else ' Places | Coast '
    ET.ElementTree(root).write(str(image) + '.xmp', encoding='utf-8')
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('INSERT INTO photos(path) VALUES(?)', (str(image),))
        conn.commit()
        result = import_sidecars(conn, fields=['keywords'])
        assert result['hierarchy_updated'] == 1
        assert [item['exported_path'] for item in photo_hierarchies(conn, str(image))] == [' Places | Coast ']
        # The normalized explicit LR counterpart also identifies its flat compatibility duplicate.
        assert {row[0] for row in conn.execute('SELECT tag FROM photo_manual_tags')} == {'alice'}


@pytest.mark.parametrize(('paths', 'cap', 'expected'), [(['One', 'Two'], 1, 1), (['Shared|One', 'Shared|Two'], 3, 2)])
def test_multi_photo_preview_reserves_vocabulary_budget_and_deduplicates_shared_ancestors(tmp_path, monkeypatch, paths, cap, expected):
    from db.schema import init_database
    monkeypatch.setattr('db.keyword_hierarchy.MAX_NODES', cap)
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        for index, path in enumerate(paths):
            image = tmp_path / f'{index}.jpg'
            image.write_bytes(b'original')
            Path(str(image) + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=[path])), encoding='utf-8')
            conn.execute('INSERT INTO photos(path) VALUES(?)', (str(image),))
        conn.commit()
        before = list(conn.iterdump())
        preview = import_sidecars(conn, fields=['keywords'], dry_run=True)
        assert list(conn.iterdump()) == before
        applied = import_sidecars(conn, fields=['keywords'])
        assert preview['hierarchy_updated'] == applied['hierarchy_updated'] == expected
        assert [entry['changes'] for entry in preview['entries']] == [entry['changes'] for entry in applied['entries']]
        assert conn.execute('SELECT COUNT(*) FROM keyword_nodes').fetchone()[0] == cap


def test_import_replans_after_a_concurrent_branch_deletion(tmp_path, monkeypatch):
    from db import keyword_hierarchy
    from db.schema import init_database

    image = str(tmp_path / 'photo.jpg')
    Path(image + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=['Places', 'Other'])), encoding='utf-8')
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn, sqlite3.connect(db, timeout=0) as viewer:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('INSERT INTO photos(path) VALUES(?)', (image,))
        node, _ = assign_path(conn, image, ['Places'])
        conn.commit()
        graph = keyword_hierarchy._graph

        def delete_before_ancestry_read(connection, node_ids):
            monkeypatch.setattr(keyword_hierarchy, '_graph', graph)
            keyword_hierarchy.delete_branch(viewer, node, writable_paths={image})
            viewer.commit()
            return graph(connection, node_ids)

        monkeypatch.setattr(keyword_hierarchy, '_graph', delete_before_ancestry_read)
        result = import_sidecars(conn, fields=['keywords'])
        assert result['hierarchy_updated'] == 1
        assert result['entries'][0]['diagnostics'][0]['reason'] == 'local_hierarchy_edit'
        assert [r[0] for r in conn.execute('SELECT name FROM keyword_nodes')] == ['Other']


def test_import_counts_the_vocabulary_once_and_reserves_only_accepted_paths(tmp_path, monkeypatch):
    from db.schema import init_database

    monkeypatch.setattr('db.keyword_hierarchy.MAX_NODES', 5)
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("INSERT INTO keyword_nodes VALUES ('existing', NULL, 'Existing', 'existing')")
        for i, paths in enumerate([['Places|Coast'], ['PLACES|Hills'], ['Too|Many'], ['Last']]):
            image = tmp_path / f'{i}.jpg'
            Path(str(image) + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=paths)), encoding='utf-8')
            conn.execute('INSERT INTO photos(path) VALUES (?)', (str(image),))
        conn.commit()
        for preview in (True, False):
            sql = []
            conn.set_trace_callback(sql.append)
            result = import_sidecars(conn, fields=['keywords'], dry_run=preview)
            conn.set_trace_callback(None)
            assert result['hierarchy_updated'] == 3
            assert result['entries'][2]['diagnostics'][-1]['reason'] == 'hierarchy_cap'
            assert sum('count(*) from keyword_nodes' in q.lower() for q in sql) == 1
            for table in ('photo_keyword_nodes', 'keyword_assignment_deletions'):
                assert sum(q.startswith('SELECT') and f'from {table}' in q.lower() for q in sql) == 1
            if not preview:
                assert not any(q.lstrip().upper().startswith('SELECT') for q in sql[sql.index('BEGIN IMMEDIATE'):])
            assert conn.execute('SELECT COUNT(*) FROM keyword_nodes').fetchone()[0] == (1 if preview else 5)
        assert {row[0] for row in conn.execute('SELECT name FROM keyword_nodes')} == {
            'Existing', 'Places', 'Coast', 'Hills', 'Last'}
        assert import_sidecars(conn, fields=['keywords'])['updated'] == 0


@pytest.mark.parametrize('table', ['keyword_nodes', 'photo_keyword_nodes'])
def test_import_rolls_back_if_a_planned_hierarchy_insert_is_ignored(tmp_path, table):
    from db.schema import init_database

    image = str(tmp_path / 'photo.jpg')
    Path(image + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=['Places|Lake'])), encoding='utf-8')
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=OFF')
        conn.execute('INSERT INTO photos(path) VALUES(?)', (image,))
        conn.execute(f'CREATE TRIGGER refuse BEFORE INSERT ON {table} BEGIN SELECT RAISE(IGNORE); END')
        conn.commit()
        with pytest.raises(HierarchyError, match='incomplete'):
            import_sidecars(conn, fields=['keywords'])
        assert not conn.in_transaction
        assert conn.execute('SELECT COUNT(*) FROM keyword_nodes').fetchone()[0] == 0
        assert conn.execute('SELECT COUNT(*) FROM photo_keyword_nodes').fetchone()[0] == 0
        conn.execute('DROP TRIGGER refuse')
        assert import_sidecars(conn, fields=['keywords'])['hierarchy_updated'] == 1


def test_shared_prefix_length_uses_the_first_accepted_spelling_in_preview_and_apply(tmp_path):
    from db.schema import init_database

    db = tmp_path / 'catalog.db'
    init_database(str(db))
    # Both fit as written. The second exceeds the limit with the existing casefold-equivalent root.
    shared = ['a' * 64] * 14
    paths = ['|'.join(['SS' * 32, *shared]), '|'.join(['ß' * 32, *shared, 'b' * 64])]
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        for i, path in enumerate(paths):
            image = str(tmp_path / f'{i}.jpg')
            Path(image + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=[path])), encoding='utf-8')
            conn.execute('INSERT INTO photos(path) VALUES(?)', (image,))
        conn.commit()
        for preview in (True, False):
            result = import_sidecars(conn, fields=['keywords'], dry_run=preview)
            assert result['hierarchy_updated'] == 1
            assert result['entries'][1]['diagnostics'][-1]['reason'] == 'invalid_hierarchy'
        assert conn.execute('SELECT COUNT(*) FROM keyword_nodes').fetchone()[0] == 15
        assert import_sidecars(conn, fields=['keywords'])['updated'] == 0


@pytest.mark.skipif(not exiftool_available(), reason='requires ExifTool')
def test_real_exiftool_reconciles_only_owned_hierarchy_and_preserves_foreign_packet(tmp_path):
    from PIL import Image
    image = tmp_path / 'photo.jpg'
    Image.new('RGB', (20, 20), 'blue').save(image)
    original = hashlib.sha256(image.read_bytes()).hexdigest()
    sidecar = Path(str(image) + '.xmp')
    sidecar.write_text('''<x:xmpmeta xmlns:x="adobe:ns:meta/"
      xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
      xmlns:lr="http://ns.adobe.com/lightroom/1.0/" xmlns:dt="http://darktable.sf.net/">
      <rdf:RDF><rdf:Description dt:history_end="7"><lr:hierarchicalSubject><rdf:Bag>
      <rdf:li>Animals|Domestic|Cat</rdf:li><rdf:li>Foreign|001</rdf:li><rdf:li>Foreign|TRUE</rdf:li>
      </rdf:Bag></lr:hierarchicalSubject></rdf:Description></rdf:RDF></x:xmpmeta>''', encoding='utf-8')
    rating = XmpRating(hierarchy_paths=['Animals|Domestic|Cat', 'Places|City, Coast'],
                       category='portrait', person_names=['Alice'])
    for _ in range(2):
        write_metadata(str(image), rating)
    root = ET.parse(sidecar).getroot()
    assert values(root, NS_LR, 'hierarchicalSubject') == [
        'Animals|Domestic|Cat', 'Foreign|001', 'Foreign|TRUE',
        'Category|portrait', 'People|Alice', 'Places|City, Coast']
    from db.schema import init_database
    db = tmp_path / 'roundtrip.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('INSERT INTO photos(path) VALUES(?)', (str(image),))
        conn.commit()
        assert import_sidecars(conn, fields=['keywords'])['hierarchy_updated'] == 4
        assert {item['exported_path'] for item in photo_hierarchies(conn, str(image))} == {
            'Animals|Domestic|Cat', 'Foreign|001', 'Foreign|TRUE', 'Places|City, Coast'}
    # Default additive export retains removed assignments until explicit reconcile.
    write_metadata(str(image), XmpRating())
    assert 'Places|City, Coast' in values(ET.parse(sidecar).getroot(), NS_LR, 'hierarchicalSubject')
    write_metadata(str(image), XmpRating(), reconcile_keywords=True)
    root = ET.parse(sidecar).getroot()
    assert values(root, NS_LR, 'hierarchicalSubject') == ['Animals|Domestic|Cat', 'Foreign|001', 'Foreign|TRUE']
    # A later edit/export must still reconcile against both ownership markers.
    write_metadata(str(image), rating)
    assert values(ET.parse(sidecar).getroot(), NS_LR, 'hierarchicalSubject') == [
        'Animals|Domestic|Cat', 'Foreign|001', 'Foreign|TRUE',
        'Category|portrait', 'People|Alice', 'Places|City, Coast']
    write_metadata(str(image), XmpRating(), reconcile_keywords=True)
    root = ET.parse(sidecar).getroot()
    assert values(root, NS_LR, 'hierarchicalSubject') == ['Animals|Domestic|Cat', 'Foreign|001', 'Foreign|TRUE']
    history = '{http://darktable.sf.net/}history_end'
    assert any(node.get(history) == '7' or (node.tag == history and node.text == '7') for node in root.iter())
    assert hashlib.sha256(image.read_bytes()).hexdigest() == original
    before = sidecar.read_bytes()
    broken = ET.parse(sidecar)
    marker = f'{{{NS_FACET}}}HierarchyState'
    for node in broken.iter():
        if marker in node.attrib:
            node.set(marker, '{invalid')
        if node.tag == marker:
            node.text = '{invalid'
    broken.write(sidecar, encoding='utf-8')
    malformed = sidecar.read_bytes()
    with pytest.raises(RuntimeError, match='ownership'):
        write_metadata(str(image), rating)
    assert sidecar.read_bytes() == malformed and malformed != before
    assert hashlib.sha256(image.read_bytes()).hexdigest() == original


def test_hierarchy_schema_probe_runs_once_per_import(tmp_path):
    # Two hierarchised photos used to re-query sqlite_master inside the write
    # transaction twice (50k photos = 50k probes, stretching the import's lock).
    from db.schema import init_database
    from processing import xmp_import

    paths = []
    for name in ('one.jpg', 'two.jpg'):
        image = tmp_path / name
        image.write_bytes(b'fixture bytes')
        Path(str(image) + '.xmp').write_text(build_xmp(XmpRating(
            hierarchy_paths=['Places|City'], category='portrait')), encoding='utf-8')
        paths.append(str(image))
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as real:
        real.row_factory = sqlite3.Row
        real.executemany('INSERT INTO photos(path) VALUES(?)', [(p,) for p in paths])
        real.commit()

        class _CountingConn:
            def __init__(self, inner):
                self._inner = inner
                self.master_probes = 0

            def execute(self, sql, *args):
                if 'sqlite_master' in sql:
                    self.master_probes += 1
                return self._inner.execute(sql, *args)

            def __getattr__(self, name):
                return getattr(self._inner, name)

        conn = _CountingConn(real)
        result = xmp_import.import_sidecars(conn, fields=['keywords'])
        assert result['hierarchy_updated'] == 2
        # Two hierarchised photos, ONE probe.
        assert conn.master_probes == 1


@pytest.mark.parametrize('max_nodes,refused', [(50_000, False), (2, True)])
def test_hierarchy_prefixes_and_cap_are_shared_across_photo_batches(tmp_path, monkeypatch, max_nodes, refused):
    from db.schema import init_database

    monkeypatch.setattr('db.keyword_hierarchy.MAX_NODES', max_nodes)
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        # One more than a batch, so the last photo is planned with a new batch loaded.
        for i in range(501):
            image = tmp_path / f'{i:03}.jpg'
            keyword = 'Places|A' if i < 500 else 'Places|B'
            Path(str(image) + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=[keyword])), encoding='utf-8')
            conn.execute('INSERT INTO photos(path) VALUES (?)', (str(image),))
        conn.commit()
        for preview in (True, False):
            result = import_sidecars(conn, fields=['keywords'], dry_run=preview)
            assert result['hierarchy_updated'] == (500 if refused else 501)
            assert [d['reason'] for d in result['entries'][-1]['diagnostics']] == (['hierarchy_cap'] if refused else [])
        assert sorted(row[0] for row in conn.execute('SELECT name FROM keyword_nodes')) == (
            ['A', 'Places'] if refused else ['A', 'B', 'Places'])
        assert conn.execute('SELECT COUNT(*) FROM photo_keyword_nodes').fetchone()[0] == (500 if refused else 501)


def test_import_refuses_an_inconsistent_keyword_identity(tmp_path):
    from db.schema import init_database

    image = str(tmp_path / 'photo.jpg')
    Path(image + '.xmp').write_text(build_xmp(XmpRating(hierarchy_paths=['Places'])), encoding='utf-8')
    db = tmp_path / 'catalog.db'
    init_database(str(db))
    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute('INSERT INTO photos(path) VALUES(?)', (image,))
        conn.execute("INSERT INTO keyword_nodes VALUES('x', NULL, 'Other', 'places')")
        conn.commit()
        with pytest.raises(HierarchyError, match='inconsistent'):
            import_sidecars(conn, fields=['keywords'])
        assert not conn.in_transaction
        assert conn.execute('SELECT COUNT(*) FROM photo_keyword_nodes').fetchone()[0] == 0
