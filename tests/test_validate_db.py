"""Tests for DatabaseValidator structural integrity check (validation/database_validator.py)."""

import os
import shlex
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

import facet
import validate_db

from db.schema import init_database
from models.composition_patterns import COMPOSITION_PATTERNS
from validation.database_validator import DatabaseValidator


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FakeConn:
    """Minimal connection stub: PRAGMA quick_check returns the seeded rows."""

    def __init__(self, rows):
        self._rows = rows

    def execute(self, sql):
        return _FakeCursor(self._rows)


class TestDatabaseIntegrity:
    def test_ok_real_db_has_no_issues(self, tmp_path):
        db = tmp_path / "t.db"
        conn = sqlite3.connect(str(db))
        conn.execute("CREATE TABLE x (a)")
        conn.execute("INSERT INTO x VALUES (1)")
        conn.commit()

        validator = DatabaseValidator(str(db))
        validator._check_database_integrity(conn)
        conn.close()

        result = validator.results[-1]
        assert result.check_name == "database_integrity"
        assert not result.has_issues

    def test_corruption_surfaces_as_unfixable(self):
        validator = DatabaseValidator(":memory:")
        validator._check_database_integrity(
            _FakeConn([("*** in database main ***",), ("row 5 missing from index ix",)])
        )

        result = validator.results[-1]
        assert result.has_issues
        assert result.count == 2
        # Corruption is not repairable by an UPDATE -> must stay non-fixable.
        assert result.fixable is False
        assert result.informational is False

    def test_ok_single_row_no_issue(self):
        validator = DatabaseValidator(":memory:")
        validator._check_database_integrity(_FakeConn([("ok",)]))
        assert not validator.results[-1].has_issues


class TestOrphanedPersonsReportOnly:
    """An empty person is a legitimate assignment target (created empty on
    purpose, filled by the review flow), so the check reports but never
    deletes -- the old auto-fix wiped a person being populated."""

    def _seed(self, tmp_path, persons, faces):
        db = tmp_path / "t.db"
        init_database(str(db))
        conn = sqlite3.connect(str(db))
        for pid, name in persons:
            conn.execute("INSERT INTO persons (id, name) VALUES (?, ?)", (pid, name))
        for fid, pid, path in faces:
            conn.execute(
                "INSERT INTO faces (id, person_id, photo_path, face_index, embedding) "
                "VALUES (?, ?, ?, ?, zeroblob(128))",
                (fid, pid, path, fid))
        conn.commit()
        return db, conn

    def test_reports_empty_persons_without_deleting(self, tmp_path):
        # Person 1 "Dad" is empty (created for the review flow to fill);
        # person 2 has a face. Only the faceless one is reported -- and
        # neither is ever deleted, because the check is report-only now.
        db, conn = self._seed(tmp_path, [(1, "Dad"), (2, "ghost")], [(10, 2, '/p/a.jpg')])
        validator = DatabaseValidator(str(db))
        validator._check_referential_integrity(conn)
        conn.close()

        result = next(r for r in validator.results if r.check_name == "orphaned_persons")
        assert result.has_issues
        assert {i['record']['person_id'] for i in result.issues} == {1}
        # Report-only: auto-fix has nothing to execute, so "Dad" survives.
        assert result.fixable is False
        assert not getattr(result, 'fix_query', '')
        conn = sqlite3.connect(str(db))
        assert {r[0] for r in conn.execute("SELECT id FROM persons")} == {1, 2}
        conn.close()


class TestDataTypeCorruption:
    """TEXT (not just BLOB) corruption in numeric columns must be flagged.

    Every other check in the validator gates on TYPEOF IN ('real', 'integer')
    before looking at the value, so an error message or empty string written
    into a score/raw-metric column (SQLite's dynamic typing allows this)
    silently sails through as if the column were NULL unless the corruption
    check itself catches it.
    """

    def _seed(self, tmp_path, aesthetic_value, face_sharpness_value=None):
        db = tmp_path / "t.db"
        init_database(str(db))
        conn = sqlite3.connect(str(db))
        conn.execute(
            "INSERT INTO photos (path, filename, aesthetic, face_sharpness) VALUES (?, ?, ?, ?)",
            ("/p/a.jpg", "a.jpg", aesthetic_value, face_sharpness_value),
        )
        conn.commit()
        return db, conn

    def test_text_in_score_column_flagged(self, tmp_path):
        db, conn = self._seed(tmp_path, "ERROR")
        validator = DatabaseValidator(str(db))
        validator._check_data_type_corruption(conn)
        conn.close()

        result = next(r for r in validator.results if r.check_name == "text_in_numeric_columns")
        assert result.has_issues
        assert result.count == 1

    def test_empty_string_in_score_column_flagged(self, tmp_path):
        db, conn = self._seed(tmp_path, "")
        validator = DatabaseValidator(str(db))
        validator._check_data_type_corruption(conn)
        conn.close()

        result = next(r for r in validator.results if r.check_name == "text_in_numeric_columns")
        assert result.has_issues

    def test_text_in_raw_metric_column_flagged(self, tmp_path):
        db, conn = self._seed(tmp_path, 5.0, face_sharpness_value="nan")
        validator = DatabaseValidator(str(db))
        validator._check_data_type_corruption(conn)
        conn.close()

        result = next(r for r in validator.results if r.check_name == "text_in_numeric_columns")
        assert result.has_issues
        assert any(i['record']['column'] == 'face_sharpness' for i in result.issues)

    def test_numeric_value_not_flagged(self, tmp_path):
        db, conn = self._seed(tmp_path, 7.5)
        validator = DatabaseValidator(str(db))
        validator._check_data_type_corruption(conn)
        conn.close()

        result = next(r for r in validator.results if r.check_name == "text_in_numeric_columns")
        assert not result.has_issues


class TestForeignKeyViolations:
    """The generic foreign-key check the viewer export refuses on."""

    @staticmethod
    def _seed_orphans(db):
        init_database(str(db))
        conn = sqlite3.connect(str(db))
        conn.execute("PRAGMA foreign_keys = OFF")
        for index in range(2):
            conn.execute(
                "INSERT INTO faces (photo_path, face_index, embedding, is_manual, manual_review_required) "
                "VALUES ('/gone.jpg', ?, x'00', 0, 0)", (index,)
            )
        conn.execute("INSERT INTO keyword_nodes (id, parent_id, name, name_key) VALUES ('n1', 'missing', 'A', 'a')")
        conn.commit()
        return conn

    def test_orphans_are_reported_per_row_and_never_deleted(self, tmp_path):
        conn = self._seed_orphans(tmp_path / "t.db")
        validator = DatabaseValidator(str(tmp_path / "t.db"))
        validator._check_referential_integrity(conn)
        result = next(r for r in validator.results if r.check_name == "foreign_key_violations")
        assert not result.fixable
        assert result.count == 3
        assert sorted((i['record']['table'], i['record']['parent']) for i in result.issues) == [
            ('faces', 'photos'), ('faces', 'photos'), ('keyword_nodes', 'keyword_nodes')]
        assert all(i['record']['rowid'] is not None for i in result.issues)
        assert conn.execute("SELECT COUNT(*) FROM faces").fetchone() == (2,)


def test_every_pattern_of_the_model_is_valid_and_others_are_reported(tmp_path):
    db = str(tmp_path / 'patterns.db')
    init_database(db)
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO photos (path, filename, composition_pattern) VALUES (?, 'x', ?)",
                         [(f'/{name}.jpg', name) for name in [*COMPOSITION_PATTERNS, 'golden_ratio']])
        validator = DatabaseValidator(db)
        validator._check_composition_pattern(conn)
    found = next(r for r in validator.results if r.check_name == 'composition_pattern_invalid')
    assert [issue['record']['pattern'] for issue in found.issues] == ['golden_ratio']


def test_viewer_export_names_the_tables_and_the_databases_to_inspect(tmp_path):
    from db.maintenance import _check_viewer_foreign_keys

    conn = TestForeignKeyViolations._seed_orphans(tmp_path / "t.db")
    with pytest.raises(sqlite3.IntegrityError) as exc:
        _check_viewer_foreign_keys(conn, (str(tmp_path / 'photo_scores.db'), str(tmp_path / 'viewer.db')))
    message = str(exc.value)
    assert 'faces, keyword_nodes' in message
    # Absolute paths in the platform's own form: D:\\... on Windows, /... elsewhere.
    for name in ('photo_scores.db', 'viewer.db'):
        path = shlex.quote(os.path.abspath(tmp_path / name))
        assert f'validate_db.py --report-only --db {path}' in message


# ---------------------------------------------------------------------------
# main()'s exit-status contract (B151): cron and wrappers read the code, so a
# nightly validation must not come back green while its report lists issues.
# ---------------------------------------------------------------------------


def _result(has_issues=True, fixable=True, informational=False):
    return SimpleNamespace(has_issues=has_issues, fixable=fixable, informational=informational,
                           fix_query="UPDATE photos SET star_rating = NULL WHERE path = 'x'",
                           fix_function=None, description="desc", count=1)


class _FakeFixConn:
    def __init__(self, fail):
        self._fail = fail

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        pass

    def cursor(self):
        outer = self

        class _Cursor:
            rowcount = 3

            def execute(self, sql):
                if outer._fail:
                    raise RuntimeError("locked")

        return _Cursor()


def _run_validate(monkeypatch, tmp_path, argv, results, fix_fails=False, answer='n',
                  interactive_ok=True, recheck_results=None):
    """Drive validate_db.main() with scripted pre-lock and post-repair checks."""
    db = tmp_path / "v.db"
    db.write_text("")
    monkeypatch.setattr(sys, "argv", ["validate_db.py", "--db", str(db), *argv])
    locked_results = results if recheck_results is None else recheck_results
    # The fake successful fixes clear fixable findings; unfixable ones remain.
    check_rounds = iter([results, locked_results,
                         [r for r in locked_results if not r.fixable]])
    validator = SimpleNamespace(
        run_all_checks=lambda: next(check_rounds),
        generate_report=lambda: "report",
        interactive_fix=lambda result, conn: interactive_ok,
    )
    monkeypatch.setattr(validate_db, "DatabaseValidator", lambda _db: validator)
    monkeypatch.setattr(validate_db, "get_connection", lambda _db, **kw: _FakeFixConn(fix_fails))
    monkeypatch.setattr(facet, "hold_library_lock_or_exit",
                        lambda *_a, **_k: SimpleNamespace(release=lambda: None))
    monkeypatch.setattr("builtins.input", lambda *a: answer)
    # main() returns the code; the __main__ wrapper turns it into sys.exit.
    return validate_db.main()


def test_validate_db_report_only_with_issues_exits_three(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, ["--report-only"],
                         [_result(fixable=False)]) == 3


def test_validate_db_report_only_clean_exits_zero(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, ["--report-only"], []) == 0


def test_validate_db_failed_auto_fix_exits_two(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, ["--auto-fix"],
                         [_result(fixable=True)], fix_fails=True) == 2


def test_validate_db_successful_auto_fix_exits_zero(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, ["--auto-fix"],
                         [_result(fixable=True)]) == 0


def test_validate_db_declined_interactive_fix_exits_three(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, [], [_result(fixable=True)]) == 3


def test_validate_db_unfixable_issues_exits_three(monkeypatch, tmp_path):
    # No fixable issues at all: the UNFIXABLE listing must not read as green.
    assert _run_validate(monkeypatch, tmp_path, ["--report-only"],
                         [_result(has_issues=True, fixable=False)]) == 3


def test_validate_db_interactive_fix_applied_exits_zero(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, [], [_result(fixable=True)], answer='y') == 0


def test_validate_db_interactive_fix_skipped_or_failed_exits_three(monkeypatch, tmp_path):
    # interactive_fix returns False for [s] Skip and for a fix that raised: the
    # issue still stands, so the run must not read as clean.
    assert _run_validate(monkeypatch, tmp_path, [], [_result(fixable=True)], answer='y',
                         interactive_ok=False) == 3


def test_validate_db_auto_fix_with_unfixable_left_exits_three(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, ["--auto-fix"],
                         [_result(fixable=True), _result(fixable=False)]) == 3


def test_validate_db_informational_findings_alone_exit_zero(monkeypatch, tmp_path):
    assert _run_validate(monkeypatch, tmp_path, ["--report-only"],
                         [_result(fixable=False, informational=True)]) == 0


def test_validate_db_runtime_database_error_exits_one(tmp_path):
    db = tmp_path / "corrupt.db"
    db.write_bytes(b"this is not a SQLite database")
    result = subprocess.run(
        [sys.executable, validate_db.__file__, "--db", str(db), "--report-only"],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 1
    assert "sqlite3.DatabaseError" in result.stderr


@pytest.mark.parametrize("remaining, expected", [([], 0), ([_result(fixable=False)], 3)])
def test_validate_db_recheck_without_fixable_issues(monkeypatch, tmp_path, remaining, expected):
    assert _run_validate(monkeypatch, tmp_path, ["--auto-fix"], [_result()],
                         recheck_results=remaining) == expected
