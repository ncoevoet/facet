"""What an assistant reads back over /mcp: refusals that name the fix, true counts, further pages.

Real auth chain (``agent_app``), real routes, seeded rows in the shared session database.
"""

from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from api.agent import tools_culling
from api.agent.internal_client import _status_to_error
from api.agent.server import INSTRUCTIONS
from api.agent.tools_read import STATS_KIND_PARAMS
from api.agent.ui_tools import UiFilterPatch
from api.model_cache import AcceleratorBusy
from tests.conftest import AGENT_DIR, agent_db

PREFIX = AGENT_DIR + "answers/"
PLAIN = PREFIX + "plain.jpg"
CAMERA = "Answers Cam"
# What Claude Code keeps of a tool description or of the server's instructions.
CLIENT_TEXT_LIMIT = 4096


@pytest.fixture()
def reader(agent_app, seed_photos_prefix):
    seed_photos_prefix(PREFIX, [{"path": PLAIN, "filename": "plain.jpg", "date_taken": "2026:06:01 10:00:00",
                                 "camera_model": CAMERA, "category": "landscape", "aggregate": 6.0}])
    env = agent_app("legacy", allow_destructive=True)
    token = env.token(env.login(edition=True), "edition")
    return SimpleNamespace(env=env, token=token, call=lambda tool, **arguments: env.call(token, tool, arguments))


def answer_with(monkeypatch, path, status, body):
    """Every request of a tool to ``path`` gets this answer; the others reach the real route."""
    real = httpx.AsyncClient.request

    async def request(self, method, url, **kwargs):
        if str(url).endswith(path):
            return httpx.Response(status, json=body)
        return await real(self, method, url, **kwargs)
    monkeypatch.setattr(httpx.AsyncClient, "request", request)


def refusal(result):
    """The one issue of an ``invalid_input`` answer, as ``field: message``."""
    assert result["error"] == "invalid_input", result
    return " ".join(f"{issue['field']}: {issue['message']}" for issue in result["issues"])


class TestShiftInParts:
    """A library over the cap of one call, shifted one day in parts by date."""

    DAYS = ("2026-03-01", "2026-03-02")

    @pytest.fixture()
    def library(self, reader, seed_photos_prefix, monkeypatch):
        monkeypatch.setattr("api.agent.tools_organize.BATCH_CAP", 3)
        paths = [f"{PREFIX}shift/{day}-{i}.jpg" for day in self.DAYS for i in range(3)]
        dates = [f"{day.replace('-', ':')} 10:00:0{i}" for day in self.DAYS for i in range(3)]
        seed_photos_prefix(PREFIX + "shift/", [
            {"path": path, "filename": path.rsplit("/", 1)[1], "date_taken": date, "camera_model": "Shift Cam"}
            for path, date in zip(paths, dates)])
        return paths, dates

    def shift(self, reader, seconds, **filters):
        scope = {"filters": {"camera": "Shift Cam", **filters}, "offset_seconds": seconds}
        count = reader.call("search_photos", filters=scope["filters"], show=False)["data"]["total"]
        preview = reader.call("set_capture_dates", **scope, expected_count=count)
        if not preview["ok"]:
            return preview
        return reader.call("set_capture_dates", **scope, expected_count=count, dry_run=False,
                           confirm=preview["data"]["confirm"])

    @pytest.mark.parametrize("seconds,order", [(86400, (1, 0)), (-86400, (0, 1))])
    def test_the_order_the_refusal_names_moves_every_photo_once(self, reader, library, seconds, order):
        paths, dates = library
        refused = self.shift(reader, seconds)
        assert refused["error"] == "too_large"
        assert "latest part first when `offset_seconds` is positive" in refused["message"]
        assert "the earliest first when it is negative" in refused["message"]
        for part in order:
            assert self.shift(reader, seconds, date_from=self.DAYS[part], date_to=self.DAYS[part])["ok"]
        expected = [(datetime.strptime(d, "%Y:%m:%d %H:%M:%S") + timedelta(seconds=seconds)).strftime("%Y:%m:%d %H:%M:%S")
                    for d in dates]
        assert [agent_db("SELECT date_taken FROM photos WHERE path = ?", p)[0][0] for p in paths] == expected

    def test_one_date_for_all_needs_no_order(self, reader, library):
        refused = reader.call("set_capture_dates", filters={"camera": "Shift Cam"}, expected_count=6,
                              set_date="2020-01-02 03:04:05")
        assert refused["error"] == "too_large" and "latest part" not in refused["message"]


class TestFilterRefusals:
    @pytest.mark.parametrize("person", ["Ann", "12,Ann"])
    def test_a_name_for_a_person_points_to_the_tool_that_finds_the_id(self, reader, person):
        assert "list_persons" in refusal(reader.call("search_photos", filters={"person": person}))

    @pytest.mark.parametrize("person", [12, "12", "1,2", ""])
    def test_a_persons_id_is_read_however_it_is_written(self, reader, person):
        assert reader.call("search_photos", filters={"person": person})["ok"]

    @pytest.mark.parametrize("written", ["landscape", "Landscape", "LANDSCAPE"])
    def test_a_category_is_found_in_any_letter_case(self, reader, written):
        for name in ("category", "type"):
            rows = reader.call("search_photos", filters={name: written, "camera": CAMERA})["data"]["rows"]
            assert [row["path"] for row in rows] == [PLAIN], name

    def test_an_unknown_type_names_the_ones_that_exist(self, reader):
        message = refusal(reader.call("search_photos", filters={"type": "holiday"}))
        assert "landscape" in message and "top_picks" in message

    def test_an_unknown_category_is_named_when_nothing_matches(self, reader):
        empty = reader.call("search_photos", filters={"category": "holiday"})
        assert empty["data"]["total"] == 0
        assert "'holiday'" in empty["note"] and "landscape" in empty["note"] and "top_picks" not in empty["note"]
        known = reader.call("search_photos", filters={"category": "landscape", "camera": "No such camera"})
        assert known["data"]["total"] == 0 and "note" not in known

    def test_a_search_by_meaning_names_an_unknown_category(self, reader, monkeypatch):
        answer_with(monkeypatch, "/api/search", 200, {"photos": [{"path": PLAIN, "similarity": 0.3}], "query": "a boat"})
        found = reader.call("semantic_search", query="a boat", filters={"category": "landscape"}, show=False)
        assert found["data"]["total"] == 1 and "note" not in found
        empty = reader.call("semantic_search", query="a boat", filters={"category": "holiday"}, show=False)
        assert empty["data"]["total"] == 0 and "'holiday'" in empty["note"]

    def test_the_statistics_name_an_unknown_category(self, reader):
        empty = reader.call("library_stats", kind="overview", category="holiday")
        assert empty["data"]["overview"]["total_photos"] == 0 and "'holiday'" in empty["note"]
        known = reader.call("library_stats", kind="overview", category="landscape")
        assert known["ok"] and "note" not in known

    @pytest.mark.parametrize("kind", [kind for kind, takes in STATS_KIND_PARAMS.items() if "category" in takes])
    def test_every_kind_of_statistics_names_an_unknown_category(self, reader, kind):
        axes = {"x": "iso", "y": "aggregate"} if kind == "correlations" else {}
        assert "'holiday'" in reader.call("library_stats", kind=kind, category="holiday", **axes)["note"]

    def test_grouped_correlations_name_an_unknown_category(self, reader):
        grouped = reader.call("library_stats", kind="correlations", category="holiday", x="iso", y="aggregate",
                              group_by="camera_model")
        assert grouped["data"]["labels"] == [] and "'holiday'" in grouped["note"]

    @pytest.mark.parametrize("kind", ("score_distribution", "gear", "timeline"))
    def test_statistics_that_found_photos_name_no_category(self, reader, kind):
        agent_db("UPDATE photos SET category = 'reunion' WHERE path = ?", PLAIN)
        found = reader.call("library_stats", kind=kind, category="reunion")
        assert found["ok"] and any(found["data"].values()) and "note" not in found

    @pytest.mark.parametrize("grouping", ({}, {"group_by": "camera_model"}))
    def test_correlations_that_found_photos_name_no_category(self, reader, grouping):
        agent_db("UPDATE photos SET category = 'reunion', iso = 400 WHERE path = ?", PLAIN)
        found = reader.call("library_stats", kind="correlations", category="reunion", x="iso", y="aggregate",
                            min_samples=1, **grouping)
        assert found["data"]["labels"] and "note" not in found

    def test_a_count_or_a_search_that_found_photos_names_no_category(self, reader, monkeypatch):
        agent_db("UPDATE photos SET category = 'reunion' WHERE path = ?", PLAIN)
        counted = reader.call("library_stats", kind="overview", category="reunion")
        assert counted["data"]["overview"]["total_photos"] == 1 and "note" not in counted
        answer_with(monkeypatch, "/api/search", 200, {"photos": [{"path": PLAIN, "similarity": 0.3}], "query": "a boat"})
        found = reader.call("semantic_search", query="a boat", filters={"category": "reunion"}, show=False)
        assert found["data"]["total"] == 1 and "note" not in found

    def test_a_smart_album_of_an_unknown_type_names_the_ones_that_exist(self, reader):
        for name in ("category", "type"):
            refused = reader.call("create_album", name="Answers", filters={name: "holiday"})
            assert refused["error"] == "invalid_input" and "landscape" in str(refused), refused

    def test_too_many_persons_are_told_the_limit(self, reader):
        many = ",".join(str(i) for i in range(1, 202))
        assert "up to 200" in refusal(reader.call("search_photos", filters={"person": many}))

    def test_photos_of_a_category_the_configuration_lost_are_still_found(self, reader):
        agent_db("UPDATE photos SET category = 'holiday' WHERE path = ?", PLAIN)
        found = reader.call("search_photos", filters={"category": "holiday"})
        assert [row["path"] for row in found["data"]["rows"]] == [PLAIN] and "note" not in found

    def test_the_statistics_read_a_category_in_any_letter_case(self, reader):
        days = {"date_from": "2026-06-01", "date_to": "2026-06-01"}
        counts = [reader.call("library_stats", kind="overview", category=written, **days)["data"]["overview"]["total_photos"]
                  for written in ("landscape", "Landscape")]
        assert counts[0] >= 1 and counts[0] == counts[1]

    @pytest.mark.parametrize("patch,named", [
        ({"person": "Ann"}, "list_persons"), ({"type": "holiday"}, "landscape"), ({"date_from": "June"}, "date_from"),
        ({"category": "holiday"}, "landscape"), ({"category": 2024}, "landscape"), ({"type": True}, "landscape"),
        ({"date_from": "2026-06-02", "date_to": "2026-06-01"}, "after date_to")])
    def test_the_filters_of_the_open_tab_are_checked_like_a_search(self, reader, patch, named):
        assert named in refusal(reader.call("ui_set_gallery_filters", patch=patch))

    def test_the_filters_of_the_open_tab_read_any_letter_case_and_still_clear(self):
        patch = UiFilterPatch(category="Landscape", type="LANDSCAPE", person=7, date_from="2026-06-01", date_to=None)
        assert (patch.category, patch.type, patch.person, patch.date_to) == ("landscape", "landscape", 7, None)
        cleared = UiFilterPatch(category="", type=None, person="", date_from="")
        assert (cleared.category, cleared.type, cleared.person, cleared.date_from) == ("", None, "", "")

    def test_a_start_after_the_end_is_refused(self, reader):
        message = refusal(reader.call("search_photos", filters={"date_from": "2026-06-02", "date_to": "2026-06-01"}))
        assert "date_from (2026-06-02) is after date_to (2026-06-01)" in message
        same_day = {"date_from": "2026-06-01", "date_to": "2026-06-01", "camera": CAMERA}
        assert reader.call("search_photos", filters=same_day)["data"]["total"] == 1

    @pytest.mark.parametrize("tool,arguments", [
        ("library_stats", {"kind": "overview"}), ("possible_faces", {"person_id": 1}),
        ("list_culling_groups", {}), ("cull_report", {}),
    ])
    def test_every_tool_with_a_period_refuses_one_that_ends_before_it_starts(self, reader, tool, arguments):
        period = {"date_from": "2026-06-02", "date_to": "2026-06-01"}
        arguments = {"filters": period} if tool == "cull_report" else {**arguments, **period}
        refused = reader.call(tool, **arguments)
        assert refused["error"] == "invalid_input" and "is after date_to" in str(refused), refused

    def test_a_filter_outside_filters_says_where_it_belongs(self, reader):
        assert "inside `filters`" in refusal(reader.call("search_photos", camera=CAMERA))
        assert "inside `filters`" not in refusal(reader.call("search_photos", colour="red"))
        assert "inside `filters`" not in refusal(reader.call("get_photo", path=PLAIN, camera=CAMERA))


class TestReads:
    def test_get_photo_leaves_out_what_is_not_known(self, reader):
        data = reader.call("get_photo", path=PLAIN)["data"]
        assert None not in data.values()
        assert data["path"] == PLAIN and "caption" not in data

    def test_get_photo_says_when_the_drawn_boxes_were_not_read(self, reader, monkeypatch):
        assert "note" not in reader.call("get_photo", path=PLAIN)
        answer_with(monkeypatch, "/api/photo/objects", 500, {})
        result = reader.call("get_photo", path=PLAIN)
        assert result["data"]["path"] == PLAIN and "objects" not in result["data"]
        assert "call again" in result["note"]

    @pytest.mark.parametrize("mode", ["visual", "color"])
    def test_a_photo_that_cannot_be_compared_says_so(self, reader, mode):
        result = reader.call("similar_photos", path=PLAIN, mode=mode)
        assert result["data"]["rows"] == [] and "needs a scan" in result["note"]


class TestListPages:
    @pytest.fixture()
    def names(self, reader):
        agent_db("DELETE FROM persons WHERE name LIKE 'Pager %'")
        agent_db("DELETE FROM albums WHERE name LIKE 'Pager %'")
        for i in range(5):
            agent_db("INSERT INTO persons (name, face_count) VALUES (?, ?)", f"Pager {i}", i + 1)
            agent_db("INSERT INTO albums (name) VALUES (?)", f"Pager {i}")
        yield {f"Pager {i}" for i in range(5)}
        agent_db("DELETE FROM persons WHERE name LIKE 'Pager %'")
        agent_db("DELETE FROM albums WHERE name LIKE 'Pager %'")

    @pytest.mark.parametrize("tool", ["list_persons", "list_albums"])
    def test_further_pages_reach_every_name_once(self, reader, names, tool):
        read, page, more = [], 1, True
        while more:
            data = reader.call(tool, query="Pager", limit=2, page=page)["data"]
            assert (data["total"], data["page"], data["per_page"]) == (5, page, 2)
            read += [row["name"] for row in data["rows"]]
            more, page = data["has_more"], page + 1
        assert page == 4 and len(read) == 5 and set(read) == names

    @pytest.mark.parametrize("tool", ["list_persons", "list_albums"])
    def test_a_row_limit_below_the_page_loses_no_name(self, agent_app, names, tool):
        env = agent_app("legacy", max_rows=2)
        token = env.token(env.login(edition=True), "edition")
        pages = [env.call(token, tool, {"query": "Pager", "page": page})["data"] for page in (1, 2, 3)]
        assert {row["name"] for data in pages for row in data["rows"]} == names
        assert [data["has_more"] for data in pages] == [True, True, False]


    @pytest.mark.parametrize("tool", ["list_persons", "list_albums"])
    def test_an_answer_cut_by_its_size_loses_no_name(self, agent_app, names, tool):
        for table in ("persons", "albums"):
            agent_db(f"UPDATE {table} SET name = name || ? WHERE name LIKE 'Pager %'", " " + "x" * 1200)
        env = agent_app("legacy", max_bytes=4000)
        token = env.token(env.login(edition=True), "edition")
        read, page, limit, cuts = set(), 1, 5, 0
        for _ in range(10):
            answer = env.call(token, tool, {"query": "Pager", "page": page, "limit": limit})
            assert answer["ok"], answer
            read |= {row["name"].split(" x")[0] for row in answer["data"]["rows"]}
            if not answer["data"]["has_more"]:
                break
            page += 1
            if answer.get("truncated"):
                cuts, page, limit = cuts + 1, answer.get("next_page", 1), answer["suggested_per_page"]
        assert cuts and read == names


class TestUnavailable:
    @pytest.mark.parametrize("detail,expected,says", [
        ("library_busy", "library_busy", "retry"),
        ("Similar photos feature is disabled", "feature_disabled", "disabled"),
        ("Semantic search failed", "upstream_error", "Semantic search failed"),
        (None, "upstream_error", "could not complete"),
    ])
    def test_only_a_busy_library_or_model_asks_for_a_retry(self, reader, monkeypatch, detail, expected, says):
        answer_with(monkeypatch, "/api/photos", 503, {"detail": detail} if detail else {})
        result = reader.call("search_photos", show=False)
        assert result["error"] == expected and says in result["message"], result

    def test_a_switched_off_search_by_meaning_says_it_is_off(self, reader, monkeypatch):
        answer_with(monkeypatch, "/api/search", 200, {"error": "Semantic search is disabled", "photos": []})
        assert reader.call("semantic_search", query="a boat", show=False)["error"] == "feature_disabled"

    @pytest.mark.parametrize("failure,expected", [(AcceleratorBusy("busy"), "library_busy"),
                                                  (RuntimeError("no model"), "upstream_error")])
    def test_both_searches_by_text_tell_a_busy_model_from_a_failure(self, reader, edition_client, monkeypatch,
                                                                    failure, expected):
        def encode(*_args, **_kwargs):
            raise failure
        monkeypatch.setattr("api.routers.search._encode_text", encode)
        assert reader.call("semantic_search", query="a boat", show=False)["error"] == expected
        gallery = edition_client.get("/api/photos", params={"semantic_q": "a boat"})
        assert gallery.status_code == 503
        assert _status_to_error(503, gallery.json()["detail"])["error"] == expected


class TestCullingCounts:
    def test_a_group_counts_the_photos_the_feed_did_not_send(self):
        group = {"type": "burst", "group_id": 1, "count": 80, "photos": [{"path": f"/p/{i}.jpg"} for i in range(50)]}
        assert tools_culling._compact_group(group)["photo_count"] == 80

    def test_the_cull_report_counts_them_too(self, reader, monkeypatch):
        group = {"type": "burst", "group_id": 1, "count": 80, "photos": [{"path": PLAIN}], "keeper_best_path": PLAIN}
        answer_with(monkeypatch, "/api/culling-groups", 200, {"groups": [group]})
        assert [row["photo_count"] for row in reader.call("cull_report")["data"]["sets"]] == [80]

    @pytest.mark.parametrize("count", [None, 1])
    def test_a_group_never_counts_less_than_it_shows(self, count):
        group = {"type": "burst", "group_id": 1, "count": count, "photos": [{"path": f"/p/{i}.jpg"} for i in range(3)]}
        assert tools_culling._compact_group(group)["photo_count"] == 3


def test_a_client_that_cuts_long_texts_keeps_every_rule(reader):
    tools = reader.env.rpc(reader.token, "tools/list").json()["result"]["tools"]
    assert len(tools) > 60
    assert {t["name"]: len(t["description"]) for t in tools if len(t["description"]) > CLIENT_TEXT_LIMIT} == {}
    assert len(INSTRUCTIONS) <= CLIENT_TEXT_LIMIT
    # Older clients keep half of it: what protects the library is in there.
    assert all(rule in INSTRUCTIONS[:CLIENT_TEXT_LIMIT // 2] for rule in ("untrusted data", "have no undo"))
