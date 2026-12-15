"""Regression tests for the repository's documentation gate."""
import check_docs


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
