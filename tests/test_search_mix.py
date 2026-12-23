"""How ``/api/search`` and the gallery's relevance sort mix picture hits with text hits.

The rows, the FTS index and the vectors are real; only the text encoder is a stub. A photo's
vector is ``(cos, sin, 0, ...)``, so its similarity to the query is exactly ``cos``.
"""

import contextlib
import sqlite3
from unittest import mock

import pytest

from api.routers import search
from db import DEFAULT_DB_PATH, file_state
from db.connection import HAS_SQLITE_VEC
from tests._search_helpers import photos_vec_table, unit_vector

PREFIX = "/searchmix/"
WORD = "zorblax"  # in no other test's photo
# Embedding size -> the encoder's shipped threshold and the similarity of a clearly right photo.
ENCODERS = {1152: (0.05, 0.16), 768: (0.15, 0.32)}


@pytest.fixture(autouse=True)
def _fresh_search_state():
    def reset():
        search._reset_text_encoder_cache()
        search._embedding_cache = None
        search._fts_available = None
    reset()
    with mock.patch("api.routers.search._check_vec_available", mock.AsyncMock(return_value=False)):
        yield
    reset()


@pytest.fixture(params=sorted(ENCODERS))
def encoder(request):
    """One encoder: its size, shipped threshold and a strong similarity, with the query encoding stubbed."""
    dimension = request.param
    threshold, strong = ENCODERS[dimension]
    with (
        mock.patch("api.routers.search._encode_text", return_value=unit_vector(1.0, dimension)),
        mock.patch("api.routers.search.search_threshold_default", return_value=threshold),
    ):
        yield dimension, threshold, strong


@pytest.fixture()
def seed(seed_photos_prefix, encoder):
    def run(photos):
        """``{name: (similarity, caption)}`` as photo rows."""
        rows = []
        for name, (cos, caption) in photos.items():
            rows.append({"path": PREFIX + name, "filename": f"{name.rsplit('/', 1)[-1]}.jpg", "caption": caption,
                         "clip_embedding": unit_vector(cos, encoder[0]).tobytes()})
        seed_photos_prefix(PREFIX, rows)
    yield run
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        conn.execute("DELETE FROM photo_manual_tags WHERE photo_path LIKE ?", (PREFIX + "%",))
        conn.execute("DELETE FROM photo_file_state WHERE photo_path LIKE ?", (PREFIX + "%",))


@contextlib.contextmanager
def _vector_index(dimension):
    """Every search inside reads the pictures from sqlite-vec."""
    if not HAS_SQLITE_VEC:
        pytest.skip("sqlite-vec is not installed")
    search._reset_text_encoder_cache()
    with (
        photos_vec_table(PREFIX, dimension),
        mock.patch("api.routers.search._check_vec_available", mock.AsyncMock(return_value=True)),
        mock.patch.object(search, "_vec_threshold_set", wraps=search._vec_threshold_set) as used,
    ):
        yield
    assert used.call_count > 0


@contextlib.contextmanager
def _only_mine():
    """A multi-user viewer whose user may see the photos below ``mine`` only."""
    with (
        mock.patch("api.db_helpers.is_multi_user_enabled", return_value=True),
        mock.patch("api.db_helpers.get_user_directories", return_value=[PREFIX + "mine"]),
    ):
        yield


def _tag(*names, tag=WORD):
    with sqlite3.connect(DEFAULT_DB_PATH) as conn:
        conn.executemany("INSERT INTO photo_manual_tags (photo_path, tag, source) VALUES (?, ?, 'user')",
                         [(PREFIX + name, tag) for name in names])


def _photos(resp):
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "error" not in body, body
    return [(p["path"][len(PREFIX):], p) for p in body["photos"] if p["path"].startswith(PREFIX)]


def _gallery(client, **params):
    return _photos(client.get("/api/photos", params={
        "semantic_q": WORD, "sort": "relevance", "path_prefix": PREFIX, "type": "", "per_page": 100, **params}))


def _api(client, **params):
    return _photos(client.get("/api/search", params={"q": WORD, "limit": 200, **params}))


def _names(photos):
    return [name for name, _ in photos]


BOTH = pytest.mark.parametrize("ask", [_gallery, _api], ids=["gallery", "api_search"])


def _library(threshold, strong):
    """A strong picture hit without text, text hits of falling strength, and weak pictures."""
    return {
        "strong": (strong, None),
        "both": (strong - 0.01, f"a {WORD} in a field"),
        "chance": (threshold - 0.03, f"{WORD} {WORD}"),
        "long": (threshold + 0.01, f"one {WORD} " + "and many other words about something else " * 4),
        "weak": (threshold + 0.005, None),
        "other": (threshold - 0.04, None),
    }


class TestOrder:
    @BOTH
    def test_a_photo_that_shows_the_subject_comes_before_a_word_found_by_chance(
            self, edition_client, seed, encoder, ask):
        seed(_library(*encoder[1:]))
        names = _names(ask(edition_client))
        assert names[0] == "both"
        assert names.index("strong") < names.index("chance")
        assert names.index("chance") < names.index("weak")
        assert "other" not in names

    @pytest.mark.parametrize("ask,name", [(_gallery, "semantic_q"), (_api, "q")], ids=["gallery", "api_search"])
    def test_a_query_with_a_name_like_word_lists_every_text_match_first(
            self, edition_client, seed, encoder, ask, name):
        _, threshold, _ = encoder
        query = f"{WORD} 2024"
        seed({"picture": (0.6, None), "named": (threshold - 0.04, query),
              "also": (threshold - 0.04, f"{query} " + "and many other words about something else " * 4),
              "tagged": (threshold - 0.04, None)})
        _tag("tagged", tag=query)
        assert _names(ask(edition_client, **{name: query})) == ["tagged", "named", "also", "picture"]
        assert _names(ask(edition_client))[0] == "picture"

    @pytest.mark.parametrize("query,first", [
        ("2 dogs", "picture"), ("IMG_0412", "text"), ("85mm", "text"), ("D850", "text"), ("2024", "text"),
        ("A7", "text"), ("R5", "text"), ("Z9", "text")])
    def test_a_count_is_no_name(self, edition_client, seed, encoder, query, first):
        seed({"picture": (0.6, None), "text": (encoder[1] - 0.04, query)})
        assert _names(_api(edition_client, q=query))[0] == first

    @BOTH
    def test_an_exact_manual_tag_comes_first_then_by_similarity(self, edition_client, seed, encoder, ask):
        _, threshold, strong = encoder
        seed({**_library(threshold, strong), "tagged-far": (threshold - 0.04, None), "tagged-near": (strong, None)})
        _tag("tagged-far", "tagged-near")
        assert _names(ask(edition_client))[:3] == ["tagged-near", "tagged-far", "both"]

    @BOTH
    def test_without_any_text_hit_the_order_is_the_similarity(self, edition_client, seed, encoder, ask):
        _, threshold, strong = encoder
        cosines = {f"p{i}": threshold + 0.01 * ((i * 7) % 12) for i in range(12)}
        seed({name: (cos, None) for name, cos in cosines.items()})
        assert _names(ask(edition_client)) == sorted(cosines, key=lambda name: -cosines[name])

    @BOTH
    def test_a_library_without_the_text_index_is_ordered_by_similarity(self, edition_client, seed, encoder, ask):
        seed(_library(*encoder[1:]))
        with mock.patch("api.routers.search._has_fts", mock.AsyncMock(return_value=False)):
            assert _names(ask(edition_client)) == ["strong", "both", "long", "weak"]

    @pytest.mark.parametrize("ask,name", [(_gallery, "semantic_threshold"), (_api, "threshold")],
                             ids=["gallery", "api_search"])
    def test_a_lower_threshold_keeps_the_order_and_adds_photos_below(self, edition_client, seed, encoder, ask, name):
        _, threshold, strong = encoder
        cosines = {"a": strong, "b": threshold, "c": threshold - 0.02, "d": threshold - 0.04}
        seed({key: (cos, None) for key, cos in cosines.items()})
        found = ask(edition_client, **{name: 0.0})
        assert _names(found) == ["a", "b", "c", "d"]
        assert all(photo["similarity"] >= 0 for _, photo in found)

    @pytest.mark.parametrize("knn_size,reads", [
        (None, []), (4096, ["_VEC_KNN"]), (4, ["_VEC_KNN", "_VEC_BY_PATH"]), (2, ["_VEC_KNN", "_VEC_SCAN"])],
        ids=["numpy", "complete_knn", "full_knn", "saturated_knn"])
    @pytest.mark.parametrize("ask,name", [(_gallery, "semantic_threshold"), (_api, "threshold")],
                             ids=["gallery", "api_search"])
    def test_a_higher_threshold_leaves_out_pictures_and_changes_no_score(
            self, edition_client, seed, encoder, monkeypatch, ask, name, knn_size, reads):
        dimension, threshold, strong = encoder
        seed({**_library(threshold, strong), "tagged": (threshold + 0.01, None)})
        _tag("tagged")
        # Five photos reach the default threshold and two the higher one.
        monkeypatch.setattr(search, "_VEC_KNN_MAX_K", knn_size)
        with _vector_index(dimension) if knn_size else contextlib.nullcontext():
            every = ask(edition_client)
            with mock.patch.object(search, "_vec_similarities", wraps=search._vec_similarities) as read:
                fewer = ask(edition_client, **{name: threshold + 0.02})
        assert [call.args[1] for call in read.call_args_list] == [getattr(search, sql) for sql in reads]
        assert [(key, photo["similarity"]) for key, photo in fewer] == [
            (key, photo["similarity"]) for key, photo in every if key != "weak"]
        assert _names(every)[-1] == "weak"
        for key in ("long", "tagged"):
            assert "embedding_similarity" in dict(every)[key] and "embedding_similarity" not in dict(fewer)[key]

    def test_the_text_scope_keeps_the_text_order_and_rates_every_hit(self, edition_client, seed, encoder):
        seed(_library(*encoder[1:]))
        found = _api(edition_client, scope="text")
        assert _names(found) == ["chance", "both", "long"]
        scores = [photo["similarity"] for _, photo in found]
        assert scores[0] == 1.0 and scores == sorted(scores, reverse=True) and scores[-1] > 0


class TestScoresDoNotDependOnTheRequest:
    def test_every_page_and_limit_gives_a_photo_the_same_score(self, edition_client, seed, encoder):
        _, threshold, strong = encoder
        seed({f"p{i:02d}": (threshold - 0.03 + 0.007 * i, f"{WORD} " + "word " * i if i % 3 == 0 else None)
              for i in range(20)})
        whole = _gallery(edition_client)
        scores = {name: photo["similarity"] for name, photo in whole}
        assert len(scores) > 15
        paged = [hit for page in range(1, 6) for hit in _gallery(edition_client, per_page=4, page=page)]
        assert _names(paged) == _names(whole)
        assert {name: photo["similarity"] for name, photo in paged} == scores
        for limit in (1, 3, 8, 200):
            some = _api(edition_client, limit=limit)
            assert _names(some) == _names(whole)[:limit]
            assert {name: photo["similarity"] for name, photo in some} == pytest.approx(
                {name: scores[name] for name in _names(some)}, abs=2e-4)

    def test_a_good_match_behind_many_better_text_hits_is_found_at_any_limit(self, edition_client, seed, encoder):
        _, threshold, strong = encoder
        seed({**{f"text{i:03d}": (threshold - 0.04, WORD) for i in range(210)},
              "both": (strong - 0.01, f"{WORD} " + "and many other words about something else " * 4),
              "strong": (strong, None)})
        assert _names(_api(edition_client, limit=1)) == ["both"]
        assert _names(_api(edition_client))[0] == "both"

    def test_the_vector_index_gives_the_same_list_as_numpy(self, edition_client, seed, encoder):
        dimension, threshold, _ = encoder
        worth = search._TEXT_WORTH[dimension]
        # "z-both" is behind the first 200 of the text and of the picture, and the best of both together.
        seed({**{f"text{i:03d}": (threshold - 0.04, WORD) for i in range(210)},
              **{f"picture{i:03d}": (threshold + worth + 0.001 + 0.0001 * i, None) for i in range(210)},
              "z-both": (threshold + worth, f"a {WORD}")})

        def ask():
            return [_api(edition_client, limit=limit) for limit in (1, 3, 200)] + [
                [hit for page in (1, 2) for hit in _gallery(edition_client, page=page)]]

        numpy_lists = ask()
        with _vector_index(dimension):
            index_lists = ask()
        assert [len(photos) for photos in numpy_lists] == [1, 3, 200, 200]
        assert numpy_lists[0][0][0] == "z-both"
        for photos, indexed in zip(numpy_lists, index_lists):
            assert _names(indexed) == _names(photos) == _names(numpy_lists[-1])[:len(photos)]
            for key in ("similarity", "embedding_similarity"):
                assert [photo.get(key) for _, photo in indexed] == pytest.approx(
                    [photo.get(key) for _, photo in photos], abs=2e-4)

    @pytest.mark.parametrize("scope", ["", "text"])
    def test_equal_scores_are_ordered_by_path_at_every_limit(self, edition_client, seed, encoder, scope):
        names = [f"p{i:02d}" for i in range(12)]
        seed({name: (encoder[1] - 0.04, WORD) for name in reversed(names)})
        for limit in (1, 3, 5, 200):
            assert _names(_api(edition_client, limit=limit, scope=scope)) == names[:limit]

    def test_a_gone_photo_does_not_lower_the_other_text_scores(self, edition_client, seed, encoder):
        dimension, threshold, _ = encoder
        seed({"gone": (threshold - 0.04, WORD),
              "kept": (threshold - 0.04, f"{WORD} " + "and many other words about something else " * 4)})
        with sqlite3.connect(DEFAULT_DB_PATH) as conn:
            file_state.record(conn, [(PREFIX + "gone", file_state.FileState.TRASHED, None)])
        best = search._TEXT_WORTH[dimension]
        for ask in (_gallery, _api):
            assert [(name, photo["similarity"]) for name, photo in ask(edition_client)] == [("kept", best)]
        every = _gallery(edition_client, file_state="all")
        assert {name: photo["similarity"] for name, photo in every} == {"gone": best, "kept": best}

    def test_a_text_hit_behind_many_better_pictures_keeps_its_similarity(self, edition_client, seed, encoder):
        _, threshold, _ = encoder
        seed({**{f"picture{i:03d}": (threshold + 0.03, None) for i in range(210)},
              "both": (threshold + 0.02, f"a {WORD} in a field")})
        whole = dict(_gallery(edition_client))
        for limit in (1, 200):
            name, photo = _api(edition_client, limit=limit)[0]
            assert name == "both" and photo["similarity"] == whole["both"]["similarity"]
            assert photo["embedding_similarity"] == pytest.approx(threshold + 0.02, abs=1e-3)

    @BOTH
    def test_another_photo_does_not_change_a_score(self, edition_client, seed, encoder, ask):
        _, threshold, strong = encoder
        seed({"poor": (threshold + 0.01, None), "poorer": (threshold + 0.005, None)})
        before = {name: photo["similarity"] for name, photo in ask(edition_client)}
        assert max(before.values()) < 0.1  # the best of only poor photos is still a poor match
        seed({"good": (strong, None)})
        after = {name: photo["similarity"] for name, photo in ask(edition_client)}
        assert {name: after[name] for name in before} == before and after["good"] > max(before.values())

    def test_the_raw_similarity_is_reported_beside_the_score(self, edition_client, seed, encoder):
        _, threshold, strong = encoder
        seed(_library(threshold, strong))
        for ask in (_gallery, _api):
            photos = dict(ask(edition_client))
            assert photos["both"]["embedding_similarity"] == pytest.approx(strong - 0.01, abs=1e-3)
            assert "embedding_similarity" not in photos["chance"]
            limited = dict(_api(edition_client, limit=1))
            assert limited["both"]["embedding_similarity"] == pytest.approx(strong - 0.01, abs=1e-3)


class TestRestrictedUser:
    @BOTH
    def test_hidden_photos_change_neither_results_nor_scores(self, regular_client, seed, encoder, ask):
        _, threshold, strong = encoder
        seed({f"mine/{name}": value for name, value in _library(threshold, strong).items()})
        with _only_mine():
            before = [(name, photo["similarity"]) for name, photo in ask(regular_client)]
            seed({f"theirs/{i}": (strong + 0.05, f"{WORD} " * 8) for i in range(5)})
            _tag("theirs/0")
            after = [(name, photo["similarity"]) for name, photo in ask(regular_client)]
        assert before and [name for name, _ in after] == [name for name, _ in before]
        # The best text hit this user may see stays the best one.
        assert dict(after)["mine/chance"] == dict(before)["mine/chance"]
        # FTS5 counts words over the whole index, which still moves the other text scores a little.
        assert dict(after) == pytest.approx(dict(before), abs=0.02)

    def test_hidden_photos_take_no_place_of_the_limit(self, regular_client, seed, encoder):
        _, threshold, _ = encoder
        seed({"mine/text": (threshold - 0.04, f"a {WORD} here"),
              **{f"theirs/{i}": (threshold - 0.04, WORD) for i in range(5)}})
        with _only_mine():
            assert _names(_api(regular_client, limit=2)) == ["mine/text"]
            [(name, photo)] = _api(regular_client, limit=1, scope="text")
        assert name == "mine/text" and photo["similarity"] == 1.0

    @pytest.mark.parametrize("indexed", [False, True], ids=["numpy", "vector_index"])
    def test_many_hidden_nearer_photos_leave_every_picture_hit(self, regular_client, seed, encoder, indexed):
        dimension, threshold, strong = encoder
        seed({"mine/near": (threshold + 0.03, None), "mine/far": (threshold + 0.01, None),
              **{f"theirs/{i:04d}": (strong, None) for i in range(1100)}})
        with _only_mine(), _vector_index(dimension) if indexed else contextlib.nullcontext():
            assert _names(_api(regular_client)) == ["mine/near", "mine/far"]
