"""The session fixtures of ``tests/conftest.py``: tools built once per process, the database folder removed."""
import os
import shutil
import subprocess
import sys

import pytest
from mcp.server.mcpserver.tools.base import Tool
from pydantic import create_model

from api import create_app
from tests._sharding import SHARD_ENV
from tests.conftest import link_folder, remove_test_directory


def _tool(app, name):
    return app.state.mcp_server._tool_manager.get_tool(name)


def test_apps_share_the_built_arguments_of_a_tool_but_each_keeps_its_own_function():
    first, second = _tool(create_app(), "search_photos"), _tool(create_app(), "search_photos")
    assert first.fn_metadata is second.fn_metadata
    assert first.fn is not second.fn
    assert first.parameters == second.parameters


def test_a_change_to_the_schema_of_one_tool_does_not_reach_the_next():
    def probe(a: int = 1):
        return a

    first, second = (Tool.from_function(probe, name="probe") for _ in range(2))
    first.parameters["properties"]["a"]["default"] = 9
    assert second.parameters["properties"]["a"]["default"] == 1
    assert Tool.from_function(probe, name="probe").parameters["properties"]["a"]["default"] == 1


def test_a_tool_with_another_signature_is_built_again():
    def make(default, kind):
        def fn(a: int = default, b: kind = None):
            return a
        return fn

    one, other = create_model("Kind", x=(int, ...)), create_model("Kind", y=(int, ...))
    base = Tool.from_function(make(1, one), name="probe")
    new_default = Tool.from_function(make(2, one), name="probe")
    new_class = Tool.from_function(make(1, other), name="probe")
    assert new_default.parameters["properties"]["a"]["default"] == 2
    assert list(base.parameters["$defs"]["Kind"]["properties"]) == ["x"]
    assert list(new_class.parameters["$defs"]["Kind"]["properties"]) == ["y"]


def test_a_patch_active_during_the_first_app_does_not_stay_in_the_routers(tmp_path):
    script = ("from unittest import mock\n"
              "import tests.conftest\n"
              "import api.auth\n"
              "real = api.auth.is_multi_user_enabled\n"
              "with mock.patch('api.auth.is_multi_user_enabled'):\n"
              "    api.create_app()\n"
              "from api.routers import stacks\n"
              "assert stacks.is_multi_user_enabled is real\n")
    # Plain Python never removes the database folder of the conftest: keep it inside this test's own.
    env = os.environ | {"TMP": str(tmp_path), "TEMP": str(tmp_path), "TMPDIR": str(tmp_path)}
    run = subprocess.run([sys.executable, "-c", script], cwd=os.path.dirname(os.path.dirname(__file__)),
                         env=env, capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, run.stdout + run.stderr


def test_fails_on_request():
    assert not os.environ.get("FACET_TEST_FAIL_ON_PURPOSE")


def test_a_failed_run_leaves_no_database_folder(tmp_path):
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    env = {key: value for key, value in os.environ.items()
           if key not in (SHARD_ENV, "PYTEST_XDIST_WORKER", "PYTEST_ADDOPTS")}
    env |= {"TMP": str(temporary), "TEMP": str(temporary), "TMPDIR": str(temporary),
            "FACET_TEST_FAIL_ON_PURPOSE": "1"}
    run = subprocess.run(
        [sys.executable, "-m", "pytest", f"{__file__}::test_fails_on_request", "-p", "no:cacheprovider",
         f"--basetemp={tmp_path / 'basetemp'}"], env=env, cwd=os.path.dirname(os.path.dirname(__file__)),
        capture_output=True, text=True, timeout=300)
    assert run.returncode == 1, run.stdout + run.stderr
    assert list(temporary.glob("intraswitch_facet_*")) == []


def test_removal_retries_once_and_stays_inside_its_folder(tmp_path, monkeypatch):
    outside, folder = tmp_path / "outside", tmp_path / "folder"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    link_folder(folder / "link", outside)
    real, calls = shutil.rmtree, []

    def held_once(path):
        calls.append(path)
        if len(calls) == 1:
            raise PermissionError("held")
        real(path)

    monkeypatch.setattr(shutil, "rmtree", held_once)
    remove_test_directory(str(folder))
    assert calls == [str(folder), str(folder)]
    assert not folder.exists()
    assert (outside / "keep.txt").read_text() == "keep"


def test_a_folder_that_stays_held_is_left_with_a_warning(tmp_path, monkeypatch):
    def held(path):
        raise PermissionError("held")

    monkeypatch.setattr(shutil, "rmtree", held)
    with pytest.warns(UserWarning, match="Could not remove the test database folder"):
        remove_test_directory(str(tmp_path))
