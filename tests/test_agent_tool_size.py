"""What ``tools/list`` costs a model: every byte of it is sent with each conversation.

[REAL] the served list of a real ``agent_app``, so a bound here is what a client pays.
"""

import pytest
from pydantic import ValidationError

from api.agent.limits import encoded_size
from api.agent.tools_common import FILTER_STRING_MAX_LENGTH, MCP_FILTER_KEYS, UNTRUSTED_NOTE, slim_schema
from api.agent.tools_read import SearchFilters
from api.agent.ui_tools import UiFilterPatch

# Bytes of compact JSON. The largest tools are the ones that take the whole filter object.
LIST_MAX = 230_000
TOOL_MAX = 12_000


@pytest.fixture()
def listed(agent_app):
    env = agent_app("legacy", allow_destructive=True)
    return env.rpc(env.token(env.login(edition=True), "edition"), "tools/list").json()["result"]["tools"]


def schema_nodes(node, names=False):
    """Every schema object below ``node``; ``names`` marks a mapping whose keys are names, not keywords."""
    if isinstance(node, dict):
        if not names:
            yield node
        for key, value in node.items():
            yield from schema_nodes(value, not names and key in ("properties", "$defs"))
    elif isinstance(node, list):
        for item in node:
            yield from schema_nodes(item)


def test_the_whole_list_and_every_tool_stay_small(listed):
    sizes = {tool["name"]: encoded_size(tool) for tool in listed}
    assert len(sizes) > 75
    assert {name: n for name, n in sizes.items() if n > TOOL_MAX} == {}
    assert sum(sizes.values()) < LIST_MAX


def test_every_tool_says_that_library_text_is_untrusted(listed):
    assert [tool["name"] for tool in listed if not tool["description"].endswith(UNTRUSTED_NOTE)] == []


def test_no_tool_carries_a_generated_title_or_a_null_default(listed):
    for tool in listed:
        for node in schema_nodes(tool["inputSchema"]):
            assert not isinstance(node.get("title"), str), tool["name"]
            assert "default" not in node or node["default"] is not None, tool["name"]


def test_every_reference_resolves_inside_its_own_tool(listed):
    seen = 0
    for tool in listed:
        defs = tool["inputSchema"].get("$defs", {})
        for node in schema_nodes(tool["inputSchema"]):
            if "$ref" in node:
                seen += 1
                assert node["$ref"].removeprefix("#/$defs/") in defs, (tool["name"], node["$ref"])
    assert seen > 100


def test_every_numeric_id_is_bounded(listed):
    """An id SQLite cannot take must be the caller's error, not the server's.

    Not covered: a ``ui_`` tool's id goes to the tab.
    """
    ids = [(tool["name"], name, "maximum" in node) for tool in listed if not tool["name"].startswith("ui_")
           for owner in schema_nodes(tool["inputSchema"]) for name, schema in owner.get("properties", {}).items()
           if name.endswith(("_id", "_ids")) for node in schema_nodes(schema) if node.get("type") == "integer"]
    assert {("confirm_culling_groups", "group_id", True), ("search_photos", "album_id", True)} <= set(ids), "nested"
    assert len(ids) > 12 and [where for *where, bounded in ids if not bounded] == []


def test_an_argument_named_title_keeps_its_schema():
    schema = {"title": "Args", "type": "object",
              "properties": {"title": {"title": "Title", "type": "string", "default": None}},
              "$defs": {"title": {"title": "X", "type": "integer", "default": 3}}}
    assert slim_schema(schema) == {"type": "object", "properties": {"title": {"type": "string"}},
                                   "$defs": {"title": {"type": "integer", "default": 3}}}


@pytest.mark.parametrize("model", (SearchFilters, UiFilterPatch))
def test_a_plain_filter_key_takes_what_it_always_took(model):
    schema = model.model_json_schema()
    assert schema["properties"]["camera"]["$ref"] == "#/$defs/FilterValue"
    kinds = {branch["type"] for branch in schema["$defs"]["FilterValue"]["anyOf"]}
    assert kinds == {"string", "integer", "number", "boolean", "null"}
    for value in ("x", "x" * FILTER_STRING_MAX_LENGTH, 3, 3.5, True, None):
        kept = model(camera=value).camera
        assert kept == value and type(kept) is type(value)
    for value in ("x" * (FILTER_STRING_MAX_LENGTH + 1), float("nan"), float("inf"), [1], {"a": 1}):
        with pytest.raises(ValidationError):
            model(camera=value)


def test_every_filter_key_is_still_declared():
    assert set(SearchFilters.model_fields) == set(MCP_FILTER_KEYS)
