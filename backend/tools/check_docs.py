"""文档一致性检查：只查"含义唯一、错了就是硬伤"的地方。

为什么不用"全局扫数字"：
    第一版我写的是"把文档里所有 `N 个接口` / `N 张表` 都对一遍"，结果误报一大片——
    增量二报告里"2 个接口"说的是它自己那个增量，增量一里"7 张截图"说的是它自己那 7 张，
    "JUnit 5" 还会被 `JUnit\\d+` 吃掉当成"5 个用例"。
    因此这里采用四类定点检查：

    1. 总览表：根 README 工程概览、后端 README §一 里那些"就是总数"的行
    2. 测试分类表：每个类的定义数、行数、合计与源码一致
    3. 项目 Markdown 中的本地行内链接与图片
    4. 部署契约：双 schema、V1–V15、审计 fixture、种子与测试入口的静态一致性

用法（在 backend/ 下）：
    python tools/check_docs.py
    python tools/check_docs.py --extra 某文档.md

退出码：全部一致 0，有问题 1。
"""
import argparse
import ast
import hashlib
from pathlib import Path
import os
import re
import sys
from urllib.parse import unquote

TOOLS = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(TOOLS)
PROJECT = os.path.dirname(BACKEND)

ROOT_README = os.path.join(PROJECT, "README.md")
BK_README = os.path.join(BACKEND, "README.md")
REPORTS_DIR = os.path.join(PROJECT, "02-交付报告")
REPORT1 = os.path.join(REPORTS_DIR, "实验报告-增量1-成绩录入与确认.md")
REPORT2 = os.path.join(REPORTS_DIR, "实验报告-增量2-学生成绩查询.md")
FINAL_DEMO = os.path.join(REPORTS_DIR, "期末演示.md")
LAYOUT_REVIEW = os.path.join(REPORTS_DIR, "鲁棒性复核", "README.md")
DELIVERY_INDEX = os.path.join(REPORTS_DIR, "课程资料与交付索引.md")
CAMPUS_REVIEW = os.path.join(REPORTS_DIR, "三端教务验收", "README.md")
RUBRIC_REVIEW = os.path.join(REPORTS_DIR, "五维验收", "README.md")
WORKFLOW_REVIEW = os.path.join(REPORTS_DIR, "五维进阶", "README.md")


# ---------------- 代码侧真实数字 ----------------
def walk_java(root):
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith(".java"):
                yield os.path.join(dirpath, f)


def display_path(path):
    """Test documents can be in a temporary folder on another Windows drive."""
    try:
        return os.path.relpath(path, PROJECT)
    except ValueError:
        return os.path.abspath(path)


def count_in(path, pattern):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return sum(len(re.findall(pattern, line)) for line in fh)


def test_counts():
    tests = Path(BACKEND) / "src/test/java"
    return {path.stem: count for path in tests.rglob("*.java")
            if (count := count_in(path, r"@(?:Test|ParameterizedTest)\b"))}


def truth(counts):
    main = os.path.join(BACKEND, "src", "main", "java")
    static = os.path.join(BACKEND, "src", "main", "resources", "static")
    assets = [name for _, _, files in os.walk(static) for name in files]
    endpoints = sum(count_in(p, r"@(Get|Post|Put|Patch|Delete)Mapping")
                    for p in walk_java(main) if p.endswith("Controller.java"))
    return {
        "接口": endpoints,
        "数据表": count_in(os.path.join(BACKEND, "src", "main", "resources", "db", "h2",
                                        "schema.sql"), r"CREATE TABLE"),
        "Java 类": sum(1 for _ in walk_java(main)),
        "CSS": sum(name.endswith(".css") for name in assets),
        "JS": sum(name.endswith(".js") for name in assets),
        "Mapper": len([f for f in os.listdir(os.path.join(BACKEND, "src", "main",
                                                          "resources", "mapper"))
                       if f.endswith(".xml")]),
        "用例": sum(counts.values()),
    }


# ---------------- 检查 1：总览表 ----------------
def check_summary_table(path, facts, problems):
    """总览表里形如 `| 接口 | 22 个端点全部实现… |` 的行，取其首个数字与真实值比对。"""
    if not os.path.exists(path):
        return
    labels = {"接口": "接口", "数据表": "数据表", "Java 类": "Java 类", "Mapper": "Mapper"}
    rel = display_path(path)
    with open(path, encoding="utf-8", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            m = re.match(r"\|\s*([^|]{1,12}?)\s*\|\s*(.*)$", line.strip())
            if not m:
                continue
            label, rest = m.group(1), m.group(2)
            if label == "前端代码":
                for kind in ("CSS", "JS"):
                    match = re.search(rf"(\d+)\s*个\s*{kind}\b", rest)
                    count = int(match[1]) if match else 0
                    if not match or count != facts[kind]:
                        problems.append((rel, lineno, kind, count, facts[kind], line.strip()))
                continue
            key = labels.get(label)
            if not key:
                continue
            num = re.search(r"(\d+)", rest)
            if not num:
                continue
            got = int(num.group(1))
            if got != facts[key]:
                problems.append((rel, lineno, f"{label}", got, facts[key], line.strip()[:52]))


# 根 README 的测试行是当前源码数量，不能把上次执行通过数当作当前定义数。
def check_current_test_count(path, facts, problems):
    if not os.path.isfile(path):
        return  # check_links reports missing required documents.
    rel = display_path(path)
    with open(path, encoding="utf-8") as source:
        for lineno, line in enumerate(source, 1):
            if not re.match(r"\|\s*测试\s*\|", line):
                continue
            match = re.search(r"\*\*(\d+)\*\* 个 JUnit", line)
            if not match:
                problems.append((rel, lineno, "JUnit 数量", 0, facts["用例"], "缺少当前用例定义数"))
            elif int(match[1]) != facts["用例"]:
                problems.append((rel, lineno, "JUnit 数量", int(match[1]), facts["用例"], line.strip()))
            return
    problems.append((rel, 1, "测试总览", 0, 1, "缺少当前测试总览行"))


# ---------------- 检查 2：测试分类表 ----------------
def check_test_table(path, facts, problems, counts):
    """`**86 个用例，0 失败**，分 7 个测试类` + 一张每行一个测试类的表，三者必须自洽。"""
    if not os.path.exists(path):
        return
    rel = display_path(path)
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.readlines()

    stated_total = stated_classes = total_line = None
    for i, line in enumerate(lines, 1):
        m = re.search(r"\*\*(\d+) 个用例[^*]*\*\*.{0,12}分\s*(\d+)\s*个测试类", line)
        if m:
            stated_total, stated_classes, total_line = int(m.group(1)), int(m.group(2)), i
            break
    if stated_total is None:
        problems.append((rel, 1, "测试分类表", 0, 1, "缺少用例总数或测试类数声明"))
        return

    rows = []
    for i, line in enumerate(lines[total_line:], total_line + 1):
        m = re.match(r"\|\s*`(\w+Test)`\s*\|\s*(\d+)\s*\|", line.strip())
        if m:
            rows.append((m.group(1), int(m.group(2)), i))
        elif line.strip().startswith("|") is False and rows:
            break

    if not rows:
        problems.append((rel, total_line, "测试分类表", 0, stated_classes, "没解析到表格行"))
        return

    if len(rows) != stated_classes:
        problems.append((rel, total_line, "测试类行数", len(rows), stated_classes,
                         "表的行数与声明的类数不符（可能重复或遗漏）"))
    s = sum(n for _, n, _ in rows)
    if s != stated_total:
        problems.append((rel, total_line, "用例数之和", s, stated_total, "各行相加与声明总数不符"))
    if stated_total != facts["用例"]:
        problems.append((rel, total_line, "用例总数", stated_total, facts["用例"],
                         "声明的总数与代码里 @Test 数量不符"))
    # 重复类名
    names = [n for n, _, _ in rows]
    for name, count, line in rows:
        if counts.get(name) != count:
            problems.append((rel, line, "测试类用例数", count, counts.get(name, 0), name))
    for name in sorted(counts.keys() - set(names)):
        problems.append((rel, total_line, "遗漏测试类", 0, counts[name], name))
    dupes = {n for n in names if names.count(n) > 1}
    for d in dupes:
        line = next(lineno for name, _, lineno in rows if name == d)
        problems.append((rel, line, "重复行", 0, 1, f"{d} 在表里出现了多次"))


# ---------------- 检查 3：本地文档链接与图片 ----------------
def project_documents():
    root = Path(PROJECT)
    # Include the established entry points even when accidentally deleted.
    docs = {Path(path) for path in (ROOT_README, BK_README, REPORT1, REPORT2, FINAL_DEMO,
                                    LAYOUT_REVIEW, DELIVERY_INDEX, CAMPUS_REVIEW, RUBRIC_REVIEW,
                                    WORKFLOW_REVIEW)}
    docs.update(root.glob("*.md"))
    for folder in ("01-需求与设计", "02-交付报告", "03-分析与审计", "04-规划与待定",
                   "docs", "deploy", "backend/tools", ".github"):
        docs.update((root / folder).rglob("*.md"))
    return docs


# The project uses <...> around destinations containing spaces or parentheses.
INLINE_LINK = re.compile(r"(!?)\[[^\]]*\]\(\s*(?:<([^>]+)>|([^\s)]+))(?:\s+\"[^\"]*\")?\s*\)")


def check_links(path, problems):
    path = Path(path)
    rel = str(path.relative_to(PROJECT) if path.is_relative_to(PROJECT) else path)
    if not path.is_file():
        problems.append((rel, 1, "缺少文档", 0, 1, rel))
        return 0
    n = 0
    fence = None
    with path.open(encoding="utf-8-sig") as fh:
        for lineno, line in enumerate(fh, 1):
            marker = re.match(r"^\s*(`{3,}|~{3,})", line)
            if fence:
                if line.strip().startswith(fence):
                    fence = None
                continue
            if marker:
                fence = marker[1]
                continue
            for image, quoted, plain in INLINE_LINK.findall(re.sub(r"`[^`]*`", "", line)):
                url = quoted or plain
                if url.startswith(("#", "//")) or re.match(r"^[a-zA-Z][\w+.-]*:", url):
                    continue
                target = unquote(re.split(r"[?#]", url, maxsplit=1)[0])
                dest = path.parent / target
                n += 1
                if not (dest.is_file() if image else dest.exists()):
                    problems.append((rel, lineno, "缺图" if image else "缺少链接目标", 0, 1, target))
    return n



# ---------------- 检查 4：迁移、schema 与部署契约 ----------------
V1_SHA256 = "74b1d47f11acbf1a45bd80fb5bc39c8b13de7cfa184dc0fc5452bf106590eebc"


def sql_normalized(text):
    text = re.sub(r"--[^\n]*", "", text)
    text = re.sub(r"\s+ENGINE=InnoDB\s+DEFAULT CHARSET=utf8mb4", "", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip().lower()


def table_definitions(text):
    return {m[1]: sql_normalized(m[0]) for m in re.finditer(
        r"CREATE TABLE IF NOT EXISTS (\w+)\s*\(.*?\)\s*(?:ENGINE=[^;]+)?;", text, re.S | re.I)}


def expected_h2_table(table, mysql_ddl):
    """Translate only course-title columns from code points to UTF-16."""
    field = {"course": "name", "grade_audit_event": "course_name",
             "result_required": "course_name", "academic_request": "submitted_name"}.get(table)
    if not field:
        return mysql_ddl
    nullable = "null" if table == "academic_request" else "not null"
    old = f" {field} varchar(100) {nullable},"
    if mysql_ddl.count(old) != 1:
        raise ValueError(f"{table}.{field} 须保留 MySQL utf8mb4 的 100 字符上限")
    return mysql_ddl.replace(old, f" {field} varchar(200) {nullable},")


def approval_day_expression(migration):
    # sql_normalized lowercases quoted JSON paths. Keep these comparisons case-sensitive.
    ddl = re.sub(r'(?m)^\s*--[^\n]*', '', migration)
    match = re.fullmatch(
        r'CREATE INDEX idx_approval_day ON academic_request \(\(\s*'
        r'(CAST\(CASE [^;]+ END AS CHAR\(11\) CHARACTER SET utf8mb4\))\s*\)\);',
        ' '.join(ddl.split()))
    if not match:
        raise ValueError('V14 仅允许创建审批日期函数索引 idx_approval_day')
    return match[1]


def approval_table_without_index(mysql, migration, java):
    expression = approval_day_expression(migration)
    index = f'INDEX idx_approval_day (( {expression} )),'
    script = ' '.join(re.sub(r'--[^\n]*', '', mysql).split())
    table = re.search(r'CREATE TABLE IF NOT EXISTS academic_request \([^;]+;', script)
    if not table or script.count('idx_approval_day') != 1 or index not in table[0]:
        raise ValueError('教学库的审批日期索引与 V14 不一致')
    key = re.search(r'\bString APPROVAL_DAY_KEY\s*=\s*"""([^;]+)""";', java)
    if (not key or ' '.join(key[1].split()) != expression.replace('proposed_slot', 'r.proposed_slot')
            or not re.search(r'"AND "\s*\+\s*APPROVAL_DAY_KEY\s*\+\s*" IN \("', java)):
        raise ValueError('审批查询使用的日期表达式与 V14 不一致')
    # Keep every other field, constraint and index for the V8 and H2 comparisons.
    return sql_normalized(table[0].replace(index, '', 1))


def column_definitions(text):
    # Table columns are single lines; inline PRIMARY KEY belongs to the column contract.
    columns = {}
    for line in text.splitlines()[1:]:
        match = re.match(r"\s*(\w+)\s+((?:VAR)?CHAR\(|DATETIME|BIGINT|INT\b|DECIMAL\()", line, re.I)
        if match:
            columns[match[1]] = sql_normalized(line.split('--')[0].rstrip().rstrip(','))
    return columns


def check_deployment_contracts(problems):
    root = Path(PROJECT)

    def read(path):
        p = root / path
        if not p.is_file():
            problems.append((path, 1, '缺少文件', 0, 1, '部署契约依赖的文件不存在'))
            return ''
        return p.read_text(encoding='utf-8-sig')

    def require(condition, path, message):
        if not condition:
            problems.append((path, 1, '部署契约', 0, 1, message))

    static = 'backend/src/main/resources/static'
    entry = static + '/index.html'
    for url in re.findall(r'''(?:src|href)\s*=\s*["']([^"']+)["']''', read(entry), re.I):
        if url.startswith(('#', '//')) or re.match(r'^[a-zA-Z][\w+.-]*:', url):
            continue
        local = re.split('[?#]', url, maxsplit=1)[0].lstrip('/')
        require((root / static / local).is_file(), entry, f'页面引用了缺失的静态文件 {local}')

    mysql_path = 'backend/sql/01-schema.sql'
    h2_path = 'backend/src/main/resources/db/h2/schema.sql'
    v1_path = 'backend/src/main/resources/db/migration/V1__original_schema.sql'
    v2_path = 'backend/src/main/resources/db/migration/V2__enterprise_auth_and_grade_audit.sql'
    mysql, h2, v1, v2 = (read(path) for path in (mysql_path, h2_path, v1_path, v2_path))
    mysql_tables, h2_tables, v1_tables, v2_tables = map(table_definitions, (mysql, h2, v1, v2))
    v3_path = 'backend/src/main/resources/db/migration/V3__campus.sql'
    v3 = read(v3_path)
    v5_path = 'backend/src/main/resources/db/migration/V5__offerings.sql'
    v6_path = 'backend/src/main/resources/db/migration/V6__account.sql'
    v7_path = 'backend/src/main/resources/db/migration/V7__schedule.sql'
    v3_tables = table_definitions(v3)
    v6_tables = table_definitions(read(v6_path))
    v7_tables = table_definitions(read(v7_path))
    v8_path = 'backend/src/main/resources/db/migration/V8__academic.sql'
    v8_tables = table_definitions(read(v8_path))
    v9_path = 'backend/src/main/resources/db/migration/V9__roster_events.sql'
    v9_tables = table_definitions(read(v9_path))
    v11_path = 'backend/src/main/resources/db/migration/V11__lesson_reflections.sql'
    v11_tables = table_definitions(read(v11_path))
    require(set(v11_tables) == {'lesson_followup', 'lesson_reflection', 'learning_signal'},
            v11_path, '回访、学习记录或更新标记表缺失')
    v10_path = 'backend/src/main/resources/db/migration/V10__lesson_pages.sql'
    v10_tables = table_definitions(read(v10_path))
    require(set(v10_tables) == {'lesson_page', 'lesson_study', 'lesson_work'} and
            'idx_lesson_course' in v10_tables['lesson_page'] and 'idx_lesson_inbox' in v10_tables['lesson_work'],
            v10_path, '课次学习、进度或作业表及索引缺失')
    require(set(v9_tables) == {'roster_event'} and
            all(index in v9_tables['roster_event'] for index in
                ('idx_roster_scope', 'idx_roster_request', 'idx_roster_time')), v9_path, '选课记录表或索引缺失')
    require(set(v8_tables) == {'academic_policy','academic_request','academic_lottery','academic_entry'},v8_path,'学业申请表缺失')
    require(len(v3_tables) == 20, v3_path, 'V3 须包含 20 张教务表')
    require(set(v6_tables) == {'auth_attempt','account_recovery'}, v6_path, '限流和恢复码表缺失')
    require(set(v7_tables) == {'campus_leave_archive'}, v7_path, '缺少请假归档')
    upgrade5 = sql_normalized(read(v5_path))
    additions = re.findall(r'add column ([^,]+)', upgrade5)
    require(len(additions) == 4 and 'drop index term_id' in upgrade5, v5_path, 'V5 需放开平行班，增加日期和版本')
    index = re.search(r'add (index [^(]+\([^)]+\))', upgrade5)
    checks = re.findall(r'add (constraint [^(]+\([^)]+\))', upgrade5)
    require(bool(index) and len(checks) == 2, v5_path, 'V5 需保留学期索引与日期约束')
    if index:
        v3_tables['campus_offering'] = v3_tables['campus_offering'].replace(
            'unique (term_id,subject_code)', ', '.join([*additions,index[1],*checks]))
    v12_path = 'backend/src/main/resources/db/migration/V12__schedule_log_details.sql'
    log_before = 'details varchar(500) not null'
    log_after = 'details varchar(4096) not null'
    require(sql_normalized(read(v12_path)) == f'alter table campus_log modify column {log_after};',
            v12_path, 'V12 只允许将教务日志详情扩至 4096 字符')
    original_log = v3_tables.get('campus_log', '')
    require(original_log.count(log_before) == 1, v3_path, 'V3 原始日志字段不能改写')
    v3_tables['campus_log'] = original_log.replace(log_before, log_after)
    v13_path = 'backend/src/main/resources/db/migration/V13__schedule_log_refs.sql'
    v13 = read(v13_path)
    v13_tables = table_definitions(v13)
    refs = v13_tables.get('schedule_log_ref', '')
    require(set(v13_tables) == {'schedule_log_ref'} and all(field in refs for field in (
        'event_id varchar(32) not null', 'ref_kind char(1) not null', 'ref_id varchar(32) not null',
        'primary key (ref_kind,ref_id,event_id)', 'index idx_schedule_log_event (event_id)',
        'foreign key (event_id) references campus_log(event_id) on delete cascade',
        "check (ascii(ref_kind) in (ascii('s'),ascii('a')))")),
        v13_path, 'V13 只新增排课日志引用表，需保留两类引用、联合主键、事件索引和级联外键')
    statements = [s.strip() for s in sql_normalized(v13).split(';') if s.strip()]
    require(len(statements) == 2 and statements[0] + ';' == refs
            and statements[1].startswith('insert into schedule_log_ref (event_id,ref_kind,ref_id) ')
            and 'from campus_log' in statements[1], v13_path, 'V13 仅建表并从教务日志回填引用')
    v14_path = 'backend/src/main/resources/db/migration/V14__approval_day_index.sql'
    query_path = 'backend/src/main/java/com/example/sms/schedule/ApprovalArchive.java'
    try:
        mysql_tables['academic_request'] = approval_table_without_index(mysql, read(v14_path), read(query_path))
    except ValueError as error:
        require(False, v14_path, str(error))
    v15_path = 'backend/src/main/resources/db/migration/V15__submitted_course.sql'
    require(sql_normalized(read(v15_path)) == (
        'alter table academic_request add column submitted_name varchar(100) null, '
        'add column submitted_code varchar(20) null;'), v15_path, 'V15 仅新增两个可空的申请时课程字段')
    previous = v8_tables.get('academic_request', '')
    v8_tables['academic_request'] = previous.replace('decided_at datetime null,',
        'decided_at datetime null, submitted_name varchar(100) null, submitted_code varchar(20) null,')
    added = {k: ddl for k, ddl in mysql_tables.items() if k not in v1_tables and k not in v2_tables}
    require(added == {**v3_tables, **v6_tables, **v7_tables, **v8_tables, **v9_tables,
                      **v10_tables, **v11_tables, **v13_tables}, v15_path, 'V3 至 V15 升级后的表必须与完整 schema 一致')
    v4_path = 'backend/src/main/resources/db/migration/V4__course_cover.sql'
    cover_ddl = sql_normalized(read(v4_path))
    fields = ('cover_key varchar(64) null', 'cover_revision int not null default 0')
    require(cover_ddl == ' '.join(f'alter table course add column {field};' for field in fields)
            and all(field in mysql_tables['course'] for field in fields), v4_path,
            'V4 只新增封面和并发版本字段，两份完整 schema 应同步')
    upgrade = sql_normalized(v3)
    require(upgrade.startswith("alter table auth_session drop check ck_auth_session_role; "
                               "alter table auth_session add constraint ck_auth_session_role "
                               "check (role in ('teacher', 'student', 'admin'));"), v3_path, 'V3 必须支持教务员会话')
    statements = [s.strip() for s in upgrade.split(';') if s.strip()]
    require(len(statements) == 23 and all(s.startswith(('create table if not exists ', 'insert into campus_mutex '))
                                         for s in statements[2:]), v3_path, 'V3 除角色升级外仅允许新表与互斥行')
    try:
        expected_h2 = {k: expected_h2_table(k, ddl) for k, ddl in mysql_tables.items()}
    except ValueError as error:
        require(False, mysql_path, str(error))
        expected_h2 = {}
    require(expected_h2 == h2_tables and len(mysql_tables) == 47, h2_path,
            'MySQL/H2 须逐表一致，四处课程名按 100 码点对应 200 个 UTF-16 单元检查')
    require(hashlib.sha256(v1.encode('utf-8')).hexdigest() == V1_SHA256, v1_path,
            'V1 必须与 git 16c5c41:backend/sql/01-schema.sql 一致（按 LF 校验）')
    require(len(v1_tables) == 10 and set(v2_tables) == {'auth_session', 'grade_audit_event'}, v2_path,
            'V1 为原始十表，V2 只新增会话与审计表')
    for text, path in ((v1, v1_path), (v2, v2_path)):
        statements = re.sub(r'--[^\n]*', '', text)
        require(not re.search(r'\b(?:DROP|TRUNCATE|DELETE)\b', statements, re.I), path,
                '迁移不可删除既有表或业务数据')
        inserts = re.findall(r'INSERT\s+INTO\s+(\w+)', statements, re.I)
        require(all(table.lower() == 'id_seq' for table in inserts), path,
                '迁移不得包含教学种子，V2 仅允许初始化发号器元数据')
    fragment = read('backend/sql/fragments/grade-audit.sql')
    canonical = table_definitions(fragment).get('grade_audit_event')
    for tables, path in ((mysql_tables, mysql_path), (h2_tables, h2_path), (v2_tables, v2_path)):
        audit = expected_h2.get('grade_audit_event') if path == h2_path else canonical
        require(tables.get('grade_audit_event') == audit and bool(audit), path,
                '完整审计 DDL 必须与 canonical fragment 一致')
        session = tables.get('auth_session', '')
        if path == v2_path:
            session = session.replace("role in ('teacher', 'student')", "role in ('teacher', 'student', 'admin')")
        require(session == mysql_tables.get('auth_session'), path, 'V2 经 V3 升级后的会话 DDL 必须与完整 schema 一致')
    fixture_path = 'backend/src/test/resources/audit/grade-audit-schema.sql'
    if (root / fixture_path).is_file():
        fixture = (root / fixture_path).read_text(encoding='utf-8-sig')
        require(column_definitions(fixture) == column_definitions(fragment.split('CREATE TABLE', 1)[-1]),
                fixture_path, '历史审计 fixture 的字段必须与主 schema 一致；主 schema 负责完整约束/索引')
        # The auxiliary fixture may be retained for history, but tests must use the real schema.
        for test in (root / 'backend/src/test/java').rglob('*.java'):
            require('classpath:audit/grade-audit-schema.sql' not in test.read_text(encoding='utf-8'),
                    str(test.relative_to(root)), '审计测试不能靠辅助 fixture 掩盖主 schema 缺表')
    for tables, path in ((mysql_tables, mysql_path), (h2_tables, h2_path)):
        for table in ('teacher', 'student', 'campus_admin'):
            require('password varchar(255)' in tables.get(table, ''), path, '账号 hash 列宽必须为 255')
    require(bool(re.search(r'ALTER TABLE teacher MODIFY COLUMN password VARCHAR\(255\) NOT NULL', v2, re.I))
            and bool(re.search(r'ALTER TABLE student MODIFY COLUMN password VARCHAR\(255\) NULL', v2, re.I)),
            v2_path, '旧库跳过 V1 后仍须由 V2 显式扩大口令列')
    for name, table, columns in re.findall(r'CREATE INDEX (\w+) ON (\w+) \(([^)]+)\)',
                                         read('backend/sql/03-indexes-mysql.sql')):
        require(f'CREATE INDEX {name} ON {table} ({columns})' in v2, v2_path,
                'V2 必须保留业务索引 ' + name)
    seeds = []
    for seed_path in ('backend/sql/02-data.sql', 'backend/src/test/resources/verification/teaching-fixture.sql'):
        seed = read(seed_path)
        seeds.append(sql_normalized(seed))
        for table in ('teacher', 'student', 'campus_admin'):
            statements = re.findall(rf'INSERT INTO {table}\b.*?;', seed, re.S | re.I)
            require(bool(statements) and all('$argon2id$v=19$m=19456,t=2,p=1$' in sql for sql in statements),
                    seed_path, '演示账号也必须保存 Argon2id 摘要')
    require(seeds[0] == seeds[1], 'backend/src/test/resources/verification/teaching-fixture.sql', 'MySQL/H2 种子必须一致')
    prod_path = 'backend/src/main/resources/application-prod.yml'
    prod = read(prod_path)
    for name in ('URL', 'USERNAME', 'PASSWORD'):
        require('${SPRING_DATASOURCE_' + name + '}' in prod, prod_path, '数据源秘密/地址不能有硬编码默认值')
    for setting in ('baseline-on-migrate: false', 'clean-disabled: true', 'validate-on-migrate: true',
                    'fail-on-missing-locations: true', 'demo-mode: false', 'self-registration-enabled: false',
                    'mode: never', 'show-details: never'):
        require(setting in prod, prod_path, '生产必须保留 ' + setting)
    runner_path = 'backend/tools/run_all_tests.py'
    runner = read(runner_path)
    require('enterprise_ui_test.py' in runner and 'SMS_TEST_JAR' in runner, runner_path,
            '总运行器必须使用本次新构件运行企业 UI 测试')
    mysql_verify = read('backend/tools/verify_mysql.py')
    require('127.0.0.1::3306' in mysql_verify and "['docker', 'rm', '-fv', cid]" in mysql_verify,
            'backend/tools/verify_mysql.py', 'MySQL 验证必须随机绑定回环，仅按本次 ID 清理')
    require('DROP DATABASE' not in mysql_verify and 'migrations-only' in mysql_verify,
            'backend/tools/verify_mysql.py', 'MySQL 验证分场景创建独立库，不复位已有数据库')
    for path in (runner_path, 'backend/tools/verify_mysql.py', 'backend/tools/verify_compose.py',
                 'deploy/database_admin.py'):
        try:
            ast.parse(read(path), filename=path)
        except SyntaxError:
            require(False, path, 'Python 语法不合法')
    read('deploy/DatabaseAdmin.java')
    manual_path = '02-交付报告/企业部署运行手册.md'
    manual = read(manual_path)
    for command in (' baseline --confirm-database', ' migrate --confirm-database',
                    ' passwords --dry-run', ' passwords --execute --confirm-database', ' init-teacher', ' init-admin'):
        require(command in manual, manual_path, '手册缺少实际管理命令 ' + command.strip())
    require('FOLIO_INITIAL_TEACHER_PASSWORD' in manual and '隐藏输入' in manual, manual_path,
            '首位教师引导须说明安全口令输入方式')
    require(f'{len(mysql_tables)} 张应用表' in manual and '12 张业务表' not in manual, manual_path,
            f'表数口径应为 {len(mysql_tables)} 张应用表，Flyway history 另计')
    require(all(Path(v).name in manual for v in (v8_path, v9_path, v10_path, v11_path, v12_path, v13_path, v14_path, v15_path))
            and 'V1 至 V15' in manual, manual_path, '手册须列出 V8 至 V15 迁移和新库版本范围')
    for obsolete in ('backend/tools/migrate_passwords.py', '父任务负责', '未在 Linux CI 直接调用'):
        require(obsolete not in manual, manual_path, '手册仍引用过期占位 ' + obsolete)

    dockerfile = read('backend/Dockerfile')
    require('COPY src/main ./src/main' in dockerfile and 'USER 10001:10001' in dockerfile,
            'backend/Dockerfile', 'Docker 必须打包迁移资源并以非 root 用户运行')
    workflow = read('.github/workflows/verify.yml')
    for script in ('run_all_tests', 'verify_routes', 'verify_touch', 'verify_mysql', 'verify_upgrade', 'verify_compose', 'verify_member_race'):
        require(f'python tools/{script}.py' in workflow,
                '.github/workflows/verify.yml', f'CI 缺少 {script}.py 验证')
    require('python tools/verify_mysql.py --campus-ui-only' in workflow,
            '.github/workflows/verify.yml', 'CI 缺少三端 MySQL 浏览器验收')
    print('  已检查首页静态文件、V1 来源、双 schema、V2 至 V15、审计 fixture、种子、生产配置与部署入口')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", action="append", default=[], help="额外检查本地链接与图片的 Markdown 文件")
    ap.add_argument("--contracts-only", action="store_true", help="仅检查迁移/schema/部署静态契约")
    args = ap.parse_args()

    counts = test_counts()
    facts = truth(counts)
    print("=== 代码里的真实数字 ===")
    for k, v in facts.items():
        print(f"  {k:>6}: {v}")

    problems = []

    print("\n=== 1) 总览表 ===")
    for doc in (() if args.contracts_only else (ROOT_README, BK_README)):
        check_summary_table(doc, facts, problems)
    if not args.contracts_only:
        check_current_test_count(ROOT_README, facts, problems)
    print("  已选择仅部署契约，略过文档计数" if args.contracts_only else "  已检查根 README 与后端 README")

    print("\n=== 2) 测试分类表（行数/求和/重复行）===")
    if not args.contracts_only:
        check_test_table(BK_README, facts, problems, counts)
    print("  已选择仅部署契约，略过分类表" if args.contracts_only else ("  已检查" if not problems else "  发现问题，见下"))

    print("\n=== 3) 本地链接与图片 ===")
    docs = set() if args.contracts_only else project_documents()
    docs.update(Path(extra).resolve() for extra in args.extra)
    checked = sum(check_links(doc, problems) for doc in sorted(docs))
    print(f"  {len(docs)} 份文档，{checked} 处本地引用")

    print("\n=== 4) 迁移与部署契约 ===")
    check_deployment_contracts(problems)

    print("\n" + "=" * 60)
    if not problems:
        print("  全部一致 ✔")
        return 0
    print(f"  发现 {len(problems)} 个问题：\n")
    print(f"  {'文件':<32}{'行':>5}  {'项':<12}{'写的':>5}{'应为':>6}   片段")
    for rel, lineno, label, got, want, snippet in problems:
        print(f"  {rel:<32}{lineno:>5}  {label:<12}{got:>5}{want:>6}   {snippet[:30]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
