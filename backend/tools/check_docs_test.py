"""Regression tests for the repository's documentation gate."""
from pathlib import Path

import pytest

import check_docs


def test_h2_course_title_mapping_is_limited_to_three_columns():
    for table, field in (("course", "name"), ("grade_audit_event", "course_name"),
                         ("result_required", "course_name")):
        ddl = f" {field} varchar(100) not null, class_name varchar(100) not null,"
        expected = f" {field} varchar(200) not null, class_name varchar(100) not null,"
        assert check_docs.expected_h2_table(table, ddl) == expected
        assert check_docs.expected_h2_table("school_class", ddl) == ddl
        with pytest.raises(ValueError):
            check_docs.expected_h2_table(table, expected)


def test_local_links_and_images_resolve_from_document(tmp_path):
    folder = tmp_path / "资料"
    folder.mkdir()
    (folder / "一 (2).png").touch()
    doc = tmp_path / "README.md"
    doc.write_text(
        "[目录](资料/) ![底图](<资料/一 (2).png>) [编码](资料/一%20%282%29.png?v=1#part)\n"
        "[外链](https://example.org) [页内](#demo) `[示例](skip.md)`\n"
        "```md\n![示例](skip.png)\n```\n"
        "[报告](missing.md#part) ![图片](no.png)\n",
        encoding="utf-8",
    )
    problems = []
    assert check_docs.check_links(doc, problems) == 5
    assert [(line, kind, path) for _, line, kind, _, _, path in problems] == [
        (6, "缺少链接目标", "missing.md"),
        (6, "缺图", "no.png"),
    ]


def test_missing_document_is_an_error(tmp_path):
    problems = []
    check_docs.check_links(tmp_path / "gone.md", problems)
    assert problems[0][2] == "缺少文档"


def test_cross_drive_diagnostics_preserve_the_original_file(tmp_path, monkeypatch):
    doc = tmp_path / "README.md"
    doc.write_text("# 测试\n", encoding="utf-8")

    def different_drive(path, start):
        raise ValueError("different drives")

    monkeypatch.setattr(check_docs.os.path, "relpath", different_drive)
    problems = []
    check_docs.check_test_table(doc, {"用例": 1}, problems, {"OneTest": 1})
    assert problems[0][0] == str(doc.absolute())
    assert problems[0][2] == "测试分类表"


def test_missing_test_table_fails_closed(tmp_path):
    doc = tmp_path / "README.md"
    doc.write_text("# 测试\n", encoding="utf-8")
    problems = []
    check_docs.check_test_table(doc, {"用例": 1}, problems, {"OneTest": 1})
    assert problems[0][2] == "测试分类表"


def test_equal_totals_do_not_hide_swapped_counts(tmp_path):
    doc = tmp_path / "README.md"
    doc.write_text(
        "**3 个用例定义**，分 2 个测试类。\n"
        "| `OneTest` | 2 | x |\n| `TwoTest` | 1 | y |\n",
        encoding="utf-8",
    )
    problems = []
    check_docs.check_test_table(doc, {"用例": 3}, problems, {"OneTest": 1, "TwoTest": 2})
    assert [(p[3], p[4]) for p in problems] == [(2, 1), (1, 2)]


def test_approval_day_index_is_the_only_mysql_table_difference():
    backend = Path(check_docs.BACKEND)
    migrations = backend / "src/main/resources/db/migration"
    mysql = (backend / "sql/01-schema.sql").read_text("utf8")
    ddl = (migrations / "V14__approval_day_index.sql").read_text("utf8")
    java = (backend / "src/main/java/com/example/sms/schedule/ApprovalArchive.java").read_text("utf8")
    expected = check_docs.table_definitions((migrations / "V8__academic.sql").read_text("utf8"))
    expected["academic_request"] = expected["academic_request"].replace("decided_at datetime null,",
        "decided_at datetime null, submitted_name varchar(100) null, submitted_code varchar(20) null,")
    stripped = check_docs.approval_table_without_index
    assert stripped(mysql, ddl, java) == expected["academic_request"]
    # Case in JSON paths is significant even on a case-insensitive server.
    for schema, migration, query in (
        (mysql.replace("idx_approval_day", "other"), ddl, java),
        (mysql.replace("$.firstDate", "$.firstdate"), ddl, java),
        (mysql, ddl.replace("'D'", "'d'"), java),
        (mysql, ddl + "\nSELECT 1;", java),
        (mysql, ddl, java.replace("$.firstDate", "$.firstdate")),
        (mysql, ddl, java.replace("APPROVAL_DAY_KEY", "other")),
    ):
        with pytest.raises(ValueError):
            stripped(schema, migration, query)
    changed = mysql.replace("INDEX idx_approval_day", "INDEX extra (actor_id), INDEX idx_approval_day")
    assert stripped(changed, ddl, java) != expected["academic_request"]
