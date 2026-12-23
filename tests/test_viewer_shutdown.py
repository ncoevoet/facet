"""How viewer.main starts uvicorn: which processes serve, and how long a shutdown may take.

uvicorn waits for every in-flight request before a worker exits, and its default
is to wait forever, so one request that never finished hung a --reload after a
source edit, a Ctrl+C or a container stop, with new requests queueing unanswered.
"""

import sys

import pytest

import viewer
from api import BIND_HOST_ENV, CONFIGURE_LOGGING_ENV


@pytest.fixture()
def start(monkeypatch):
    """Run ``viewer.main`` with these arguments; returns what it passed to uvicorn."""
    import uvicorn

    # main() writes both; setting them here restores them afterwards.
    monkeypatch.setenv(CONFIGURE_LOGGING_ENV, "")
    monkeypatch.setenv(BIND_HOST_ENV, "")

    def run(*argv):
        seen = {}
        monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: seen.update(kw))
        monkeypatch.setattr(sys, "argv", ["viewer.py", *argv])
        viewer.main()
        return seen

    return run


@pytest.mark.parametrize("argv", [[], ["--production"]], ids=["normal", "production"])
def test_the_normal_start_watches_no_files(start, argv):
    """The watcher goes through every .py file under the install folder for as long as the viewer runs."""
    seen = start(*argv, "--workers", "3")
    assert (seen["reload"], seen["reload_dirs"], seen["workers"]) == (False, None, 3)


def test_reload_watches_the_folder_of_the_viewer(start):
    seen = start("--reload")
    assert (seen["reload"], seen["reload_dirs"]) == (True, [viewer._script_dir])


def test_reload_with_several_workers_is_refused(start, capsys):
    with pytest.raises(SystemExit) as refused:
        start("--reload", "--workers", "2")
    assert refused.value.code == 2
    assert "leave out --workers" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [[], ["--reload"]], ids=["normal", "reload"])
def test_viewer_bounds_the_graceful_shutdown(start, argv):
    seen = start(*argv)

    assert seen["timeout_graceful_shutdown"] == viewer.GRACEFUL_SHUTDOWN_SECONDS
    assert 0 < viewer.GRACEFUL_SHUTDOWN_SECONDS <= 10
