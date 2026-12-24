r"""Split the suite into N disjoint slices for parallel CI jobs.

CI runs one job per slice with ``FACET_TEST_SHARD=<index>/<total>`` (1-based).
Slices are whole files, so module- and class-scoped fixtures still run once
per file, and files are dealt slowest-first onto the lightest slice so the
jobs finish close together. A job does not collect the files of the other slices:
importing the whole suite takes about a minute on a runner. So no file may count
on what another test file did at import; ``tests/conftest.py`` is the place for
that. The assignment depends only on the test files, so all jobs, and all xdist
workers of one job, compute the same slices.

Every job prints the seconds of its test files. This makes ``SLOW_FILES`` from a green run on master::

    gh run view <run id> --log | grep -oE "[0-9]+ s in test_\w+\.py" |
      awk '{s[$4] += $1 / 2} END {for (f in s) if (s[f] >= 60) printf "    \"%s\": %d,\n", f, s[f]}' | sort -t: -k2,2nr
"""

import re
from collections import Counter
from pathlib import Path

SHARD_ENV = "FACET_TEST_SHARD"

# Test files that take a minute or more on a GitHub runner: the seconds of all their tests, mean of Linux
# and Windows. A slow file without an entry only makes the slices less even; an entry without a file is ignored.
SLOW_FILES = {
    "test_album_null_sort.py": 290,
    "test_agent_mcp_endpoint.py": 190,
    "test_route_coverage.py": 180,
    "test_agent_culling.py": 170,
    "test_open_install_refusal.py": 170,
    "test_agent_write.py": 140,
    "test_model_candidates_ab.py": 140,
    "test_batch_photo_writes.py": 120,
    "test_edited_photos.py": 120,
    "test_thumbnail_move.py": 120,
    "test_xmp_keyword_ownership.py": 120,
    "test_culling_feed_cursor.py": 110,
    "test_library_upgrade.py": 110,
    "test_page_query.py": 110,
    "test_perf_compare.py": 110,
    "test_agent_bridge.py": 100,
    "test_viewer_db_export.py": 90,
    "test_agent_inpage.py": 80,
    "test_agent_target.py": 80,
    "test_burst_culling.py": 80,
    "test_capture_dates.py": 80,
    "test_cli_write_safety.py": 80,
    "test_cull.py": 80,
    "test_licensing_gate.py": 80,
    "test_logical_asset_api.py": 80,
    "test_model_manager.py": 80,
    "test_orphan_burst_frame.py": 80,
    "test_place_search.py": 80,
    "test_agent_show.py": 70,
    "test_gallery.py": 70,
    "test_gallery_indexes.py": 70,
    "test_moment_discovery.py": 70,
    "test_panorama_detection.py": 70,
    "test_search_mix.py": 70,
    "test_visual_similarity.py": 70,
    "test_xmp_import.py": 70,
    "test_agent_visibility.py": 60,
    "test_ai_edits.py": 60,
    "test_api_contract.py": 60,
    "test_auth.py": 60,
    "test_blocked_hdbscan.py": 60,
}

# The seconds of all other files divided by the test functions in their text.
SECONDS_PER_TEST = 0.66

_TEST_FUNCTION = re.compile(r"^\s*(?:async\s+)?def\s+test_", re.MULTILINE)


def parse_shard(value):
    """Return ``(index, total)`` from ``"<index>/<total>"``, 1-based."""
    index, _, total = value.partition("/")
    index, total = int(index), int(total)
    if not 1 <= index <= total:
        raise ValueError(f"{SHARD_ENV}={value!r}: expected <index>/<total> with 1 <= index <= total")
    return index, total


def count_tests(folder=Path(__file__).parent):
    """Return the number of test functions in the text of every test file."""
    return {path.name: len(_TEST_FUNCTION.findall(path.read_text(encoding="utf-8")))
            for path in folder.glob("test_*.py")}


def files_for_shard(counts, index, total, slow_files=SLOW_FILES):
    """Return the set of test files slice ``index`` of ``total`` runs."""
    seconds = {name: slow_files.get(name, count * SECONDS_PER_TEST) for name, count in counts.items()}
    loads = [0] * total
    owned = [set() for _ in range(total)]
    for name, cost in sorted(seconds.items(), key=lambda item: (-item[1], item[0])):
        lightest = loads.index(min(loads))
        loads[lightest] += cost
        owned[lightest].add(name)
    return owned[index - 1]


def files_of_other_shards(value):
    """Return the test files that ``FACET_TEST_SHARD=value`` leaves to the other jobs, none without a value."""
    if not value:
        return set()
    counts = count_tests()
    return set(counts) - files_for_shard(counts, *parse_shard(value))


def file_seconds(reports):
    """Return one line per test file with the seconds its tests took, the slowest first."""
    seconds = Counter()
    for report in reports:
        if hasattr(report, "duration"):
            seconds[report.nodeid.split("::", 1)[0].rsplit("/", 1)[-1]] += report.duration
    return [f"{value:.0f} s in {name}" for name, value in seconds.most_common()]
