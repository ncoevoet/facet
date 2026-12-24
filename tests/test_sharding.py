"""The CI slices cover every test file exactly once and take about the same time."""

from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests import _sharding
from tests._sharding import count_tests, file_seconds, files_for_shard, files_of_other_shards, parse_shard

COUNTS = {"test_big.py": 9, "test_mid.py": 5} | {f"test_small_{n}.py": 1 for n in range(7)}


def _slices(total, counts=COUNTS, slow_files=None):
    return [files_for_shard(counts, index, total, slow_files or {}) for index in range(1, total + 1)]


@pytest.mark.parametrize("total", [1, 2, 4, 5])
def test_slices_are_disjoint_and_complete(total):
    slices = _slices(total)
    assert set().union(*slices) == set(COUNTS)
    assert sum(len(s) for s in slices) == len(COUNTS)


def test_each_real_test_file_is_left_to_the_other_jobs_by_all_jobs_but_one():
    files = sorted(path.name for path in Path(__file__).parent.rglob("test_*.py"))
    left_out = Counter(name for index in range(1, 6) for name in files_of_other_shards(f"{index}/5"))
    assert sorted(left_out.elements()) == sorted(files * 4)


def test_without_a_shard_no_file_is_left_out():
    assert files_of_other_shards(None) == files_of_other_shards("") == set()


def test_slices_are_balanced_by_test_count():
    assert sorted(sum(COUNTS[name] for name in files) for files in _slices(3)) == [6, 6, 9]


def test_a_slow_file_fills_a_slice_of_its_own():
    # As long as all other tests together, whatever its number of tests says.
    slow = {"test_small_3.py": 20 * _sharding.SECONDS_PER_TEST}
    assert {"test_small_3.py"} in _slices(2, slow_files=slow)
    assert {"test_small_3.py"} not in _slices(2)


def test_an_entry_without_a_file_changes_nothing():
    assert _slices(4, slow_files={"test_gone.py": 900}) == _slices(4)


def test_a_test_file_without_tests_is_still_dealt():
    assert "test_new.py" in set().union(*_slices(4, COUNTS | {"test_new.py": 0}))


def test_assignment_ignores_the_order_of_the_files():
    assert _slices(3) == _slices(3, dict(reversed(COUNTS.items())))


def test_every_kind_of_test_function_is_counted(tmp_path):
    (tmp_path / "test_kinds.py").write_text(
        "def test_a(): pass\nasync def test_b(): pass\nclass TestX:\n    def test_c(self): pass\n"
        "    def helper(self): pass\n", encoding="utf-8")
    (tmp_path / "helpers.py").write_text("def test_like(): pass\n", encoding="utf-8")
    assert count_tests(tmp_path) == {"test_kinds.py": 3}


def test_the_seconds_of_a_file_are_the_sum_of_its_phases():
    reports = [SimpleNamespace(nodeid=nodeid, duration=seconds) for nodeid, seconds in
               [("tests/test_a.py::test_1", 1.0), ("tests/test_b.py::test_1", 9.0), ("tests/test_a.py::test_1", 2.0)]]
    assert file_seconds([*reports, SimpleNamespace(nodeid="")]) == ["9 s in test_b.py", "3 s in test_a.py"]


@pytest.mark.parametrize("value", ["0/4", "5/4", "4", "a/b"])
def test_malformed_shard_is_refused(value):
    with pytest.raises(ValueError):
        parse_shard(value)
