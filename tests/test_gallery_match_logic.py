"""Real SQL evidence for the gallery's user-facing Match logic explanation."""

import sqlite3

import pytest

from api.routers.gallery import _build_gallery_where
from db.fts import invalidate_fts_cache, rebuild_fts
from db.schema import init_database
from db.tags import iter_tag_pairs


@pytest.fixture()
def library(tmp_path, monkeypatch):
    # These process caches describe one viewer database. Each test owns a
    # different temporary library, so do not carry a previous library's state.
    monkeypatch.setattr("api.db_helpers._photo_tags_available", None)
    monkeypatch.setattr("api.config._photo_tags_available", None)
    monkeypatch.setattr("api.config._photo_tags_checked_at", 0)
    monkeypatch.setattr("db.fts._fts_available", None)
    path = str(tmp_path / "match.db")
    init_database(path)
    conn = sqlite3.connect(path)
    try:
        yield conn
    finally:
        conn.close()


def _photo(conn, path, **fields):
    values = {"path": path, "filename": path.rsplit("/", 1)[-1], **fields}
    conn.execute(
        f"INSERT INTO photos ({', '.join(values)}) VALUES ({', '.join('?' for _ in values)})",
        list(values.values()),
    )


def _matching(conn, include_manual=True, page="", **filters):
    where, params = _build_gallery_where(filters, conn=conn, include_manual=include_manual)
    return [row[0] for row in conn.execute(
        "SELECT photos.path FROM photos WHERE " + (" AND ".join(where) or "1=1") + f" ORDER BY photos.path {page}",
        params,
    )]


def test_people_require_all_selected_ids_and_combine_with_other_fields(library):
    conn = library
    conn.executemany("INSERT INTO persons (id, name) VALUES (?, ?)", [(1, "Alice"), (2, "Bob")])
    for path, camera, people in [
        ("/both.jpg", "Alpha", [1, 2]),
        ("/one.jpg", "Alpha", [1]),
        ("/other-camera.jpg", "Beta", [1, 2]),
    ]:
        _photo(conn, path, camera_model=camera)
        for index, person in enumerate(people):
            conn.execute("INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES (?, ?, ?, ?)", (path, index, person, b"\x00" * 4))
    assert _matching(conn, person="1,2", camera="Alpha") == ["/both.jpg"]
    assert _matching(conn, person="1", camera="Alpha") == ["/both.jpg", "/one.jpg"]


def test_single_tag_punctuation_is_data_while_explicit_any_and_exclusion_groups_differ(library):
    conn = library
    for path in ["/literal.jpg", "/ai.jpg", "/manual.jpg"]:
        _photo(conn, path)
    conn.execute("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES ('/literal.jpg', 'coast, ridge', 'user')")
    conn.execute("INSERT INTO photo_tags (photo_path, tag) VALUES ('/ai.jpg', 'coast')")
    conn.execute("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES ('/manual.jpg', 'ridge', 'user')")
    assert _matching(conn, tag="coast, ridge") == ["/literal.jpg"]
    assert _matching(conn, require_tags="coast,ridge") == ["/ai.jpg", "/manual.jpg"]
    assert _matching(conn, require_tags="coast,ridge", exclude_tags="ridge") == ["/ai.jpg"]


@pytest.mark.parametrize("filters", [
    {"person": "1"}, {"person": "1,2"}, {"person": "1,2", "person_match": "any"}, {"manual_faces_need_review": "1"},
], ids=["one person", "all of two", "any of two", "drawn faces to review"])
def test_the_second_page_goes_on_where_the_first_ended(library, filters):
    library.executemany("INSERT INTO persons (id, name) VALUES (?, ?)", [(1, "Alice"), (2, "Bob")])
    for number in range(6):
        _photo(library, f"/{number}.jpg")
        library.executemany(
            "INSERT INTO faces (photo_path, face_index, person_id, embedding, is_manual, manual_review_required) "
            "VALUES (?, ?, ?, ?, 1, 1)",
            [(f"/{number}.jpg", index, person, b"\x00" * 4) for index, person in enumerate([1, 1, 2, 2])])
    assert _matching(library, page="LIMIT 2 OFFSET 2", **filters) == ["/2.jpg", "/3.jpg"]


def test_a_shared_photo_with_two_of_the_tags_is_listed_once(library):
    for path, tags in [("/both.jpg", ["coast", "ridge"]), ("/one.jpg", ["ridge"]), ("/none.jpg", [])]:
        _photo(library, path)
        library.executemany("INSERT INTO photo_tags (photo_path, tag) VALUES (?, ?)", [(path, tag) for tag in tags])
    assert _matching(library, include_manual=False, require_tags="coast,ridge") == ["/both.jpg", "/one.jpg"]


@pytest.mark.parametrize("indexed", [0, 1, 2], ids=["empty", "partial", "complete"])
def test_tag_filters_during_migration(library: sqlite3.Connection, indexed: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("api.routers.gallery.get_art_tags_from_config", lambda: ["painting", "mural"])
    for i, (path, tags) in enumerate([("/a.jpg", "coast"), ("/b.jpg", "ridge,\u3000coast , ,mural")]):
        _photo(library, path, tags=tags)
        if i < indexed:
            library.executemany("INSERT INTO photo_tags (photo_path, tag) VALUES (?, ?)", iter_tag_pairs(path, tags))
    _photo(library, "/manual.jpg")
    library.execute("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES ('/manual.jpg', 'mural', 'user')")

    assert _matching(library, tag="coast") == ["/a.jpg", "/b.jpg"]
    assert _matching(library, require_tags="ridge,mural") == ["/b.jpg", "/manual.jpg"]
    assert _matching(library, exclude_tags="forest,mural") == ["/a.jpg"]
    assert _matching(library, exclude_art="1") == ["/a.jpg", "/manual.jpg"]
    assert _matching(library, include_manual=False, tag="mural") == ["/b.jpg"]
    assert _matching(library, include_manual=False, require_tags="ridge,mural") == ["/b.jpg"]
    assert _matching(library, include_manual=False, exclude_tags="mural") == ["/a.jpg", "/manual.jpg"]


def test_partial_tag_index_uses_exact_tokens_only_for_unindexed_photos(library: sqlite3.Connection) -> None:
    _photo(library, "/indexed.jpg", tags="coast, 50%_")
    library.execute("INSERT INTO photo_tags (photo_path, tag) VALUES ('/indexed.jpg', 'ridge')")
    _photo(library, "/legacy.jpg", tags="coast,\u00a050%_\t")
    _photo(library, "/other.jpg", tags="coastline, 500")
    assert _matching(library, tag="coast") == ["/legacy.jpg"]
    assert _matching(library, require_tags="50%_,forest") == ["/legacy.jpg"]
    assert _matching(library, exclude_tags="coast,50%_") == ["/indexed.jpg", "/other.jpg"]
    assert _matching(library, tag_groups='{"all":["coast","50%_"]}') == ["/legacy.jpg"]
    assert _matching(library, tag="ridge") == ["/indexed.jpg"]


def test_partial_index_keeps_long_tag_lists_within_sqlite_bind_limit(library: sqlite3.Connection) -> None:
    _photo(library, "/indexed.jpg")
    library.execute("INSERT INTO photo_tags (photo_path, tag) VALUES ('/indexed.jpg', 'ridge')")
    _photo(library, "/legacy.jpg", tags="coast")
    tags = ",".join([f"tag{i}" for i in range(400)] + ["coast"])
    for key, expected in [("require_tags", "/legacy.jpg"), ("exclude_tags", "/indexed.jpg")]:
        where, params = _build_gallery_where({key: tags}, conn=library)
        assert len(params) <= 999
        assert library.execute("SELECT path FROM photos WHERE " + " AND ".join(where), params).fetchall() == [(expected,)]


def test_text_search_field_alternatives_with_and_without_index(library):
    conn = library
    for path, fields in [
        ("/sunset.jpg", {}),
        ("/caption.jpg", {"caption": "A sunset coastline"}),
        ("/tag.jpg", {}),
        ("/person.jpg", {}),
        ("/absent.jpg", {"caption": "A mountain"}),
    ]:
        _photo(conn, path, **fields)
    conn.execute("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES ('/tag.jpg', 'sunsetmarket', 'user')")
    conn.execute("INSERT INTO persons (id, name) VALUES (1, 'Sunset Alice')")
    conn.execute("INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES ('/person.jpg', 0, 1, ?)", (b"\x00" * 4,))
    conn.commit()
    rebuild_fts(conn.execute("PRAGMA database_list").fetchone()[2])
    expected = ["/caption.jpg", "/person.jpg", "/sunset.jpg", "/tag.jpg"]
    assert _matching(conn, search="sunset") == expected
    conn.execute("DROP TABLE photos_fts")
    invalidate_fts_cache()
    assert _matching(conn, search="sunset") == expected


def test_type_defaults_are_not_independent_groups_when_working_values_override(monkeypatch):
    from api.routers.gallery import _prepare_gallery_params

    monkeypatch.setattr("api.routers.gallery.TYPE_FILTERS", {"portrait": {"min_face_count": "2"}})
    monkeypatch.setattr("api.routers.gallery.VIEWER_CONFIG", {
        "defaults": {"sort": "aggregate", "sort_direction": "DESC"},
        "pagination": {"default_per_page": 64},
    })
    _, defaults = _prepare_gallery_params({"type": "portrait"})
    _, working = _prepare_gallery_params({"type": "portrait", "min_face_count": "0"})
    assert defaults["min_face_count"] == "2"
    assert working["min_face_count"] == "0"


def test_any_person_is_one_group_and_still_requires_other_metadata(library):
    conn = library
    conn.executemany("INSERT INTO persons (id, name) VALUES (?, ?)", [(1, "Alice"), (2, "Bob")])
    for path, camera, people in [
        ("/alice.jpg", "Alpha", [1]), ("/bob.jpg", "Alpha", [2]),
        ("/both.jpg", "Alpha", [1, 2]), ("/foreign.jpg", "Beta", [2]),
        ("/none.jpg", "Alpha", []),
    ]:
        _photo(conn, path, camera_model=camera, date_taken='2025:06:01 10:00:00')
        for index, person in enumerate(people):
            conn.execute("INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES (?, ?, ?, ?)",
                         (path, index, person, b"\x00" * 4))
    for path, date, rejected in [('/old.jpg', '2024:06:01 10:00:00', 0), ('/rejected.jpg', '2025:06:01 10:00:00', 1)]:
        _photo(conn, path, camera_model='Alpha', date_taken=date, is_rejected=rejected)
        conn.execute('INSERT INTO faces (photo_path, face_index, person_id, embedding) VALUES (?, 0, 1, ?)', (path, b'\x00' * 4))
    criteria = {'camera': 'Alpha', 'date_from': '2025-01-01', 'date_to': '2025-12-31', 'hide_rejected': '1'}
    assert _matching(conn, person="1,2", person_match="any", **criteria) == ["/alice.jpg", "/bob.jpg", "/both.jpg"]
    assert _matching(conn, person="1,2", person_match="all", **criteria) == ["/both.jpg"]
    assert _matching(conn, person="1,2", person_match="invalid", **criteria) == []


def test_literal_tag_groups_do_not_split_comma_names_or_execute_operators(library):
    import json
    conn = library
    for path, tags in [('/literal.jpg', 'coast, ridge'), ('/tokens.jpg', 'coast, ridge'), ('/unicode.jpg', '夜景')]:
        _photo(conn, path, tags=tags)
    conn.execute("INSERT INTO photo_tags(photo_path,tag) VALUES ('/literal.jpg', 'coast, ridge')")
    conn.executemany("INSERT INTO photo_tags(photo_path,tag) VALUES ('/tokens.jpg', ?)", [('coast',), ('ridge',)])
    conn.execute("INSERT INTO photo_manual_tags(photo_path,tag,source) VALUES ('/unicode.jpg', '夜景', 'user')")
    assert _matching(conn, tag_groups=json.dumps({'any': ['coast, ridge', '夜景']})) == ['/literal.jpg', '/unicode.jpg']
    assert _matching(conn, tag_groups=json.dumps({'all': ['coast', 'ridge']})) == ['/tokens.jpg']
    assert _matching(conn, tag_groups=json.dumps({'any': ['coast', '夜景'], 'none': ['ridge']})) == ['/unicode.jpg']
    assert _matching(conn, tag_groups='{"any": true}') == []
