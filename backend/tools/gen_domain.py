"""生成 domain 层的 Java 实体（字段 + getter + setter），避免手写样板。

用法：python _gen_domain.py
"""
import os

OUT = os.path.join("src", "main", "java", "com", "example", "sms", "domain")

TYPES = {
    "String": "String",
    "Integer": "Integer",
    "BigDecimal": "BigDecimal",
    "LocalDateTime": "LocalDateTime",
}

CLASSES = {
    "Teacher": (
        "教师（登录账号）。",
        [("teacherId", "String"), ("loginName", "String"), ("name", "String"),
         ("password", "String"), ("department", "String"), ("createdAt", "LocalDateTime")],
    ),
    "Student": (
        "学生档案与学生账号（BR04：账号与档案一起成功或一起失败）。",
        [("studentId", "String"), ("sno", "String"), ("name", "String"),
         ("classId", "String"), ("className", "String"), ("loginName", "String"),
         ("password", "String"), ("createdAt", "LocalDateTime")],
    ),
    "SchoolClass": (
        "班级（共享目录：全体教师共同维护，BR01／BR02）。",
        [("classId", "String"), ("name", "String"), ("studentCount", "Integer"),
         ("createdAt", "LocalDateTime")],
    ),
    "Course": (
        "课程。code 与 name 创建后不可修改（BR07）。",
        [("courseId", "String"), ("code", "String"), ("name", "String"),
         ("ownerTeacherId", "String"), ("createdAt", "LocalDateTime")],
    ),
    "CourseGroup": (
        "课程内的班级分组：classId／classNameSnapshot 是<b>加入时</b>的快照，转班不变（BR05）。",
        [("groupId", "String"), ("courseId", "String"), ("classId", "String"),
         ("classNameSnapshot", "String"), ("createdAt", "LocalDateTime")],
    ),
    "CourseMember": (
        "课程成员。joinedClassId／joinedClassName 为加入时快照（BR05）。",
        [("courseId", "String"), ("studentId", "String"), ("groupId", "String"),
         ("joinedClassId", "String"), ("joinedClassName", "String"),
         ("joinedAt", "LocalDateTime")],
    ),
    "Scoresheet": (
        "成绩单。status=CONFIRMED 后整班永久只读（BR10）；version 用于并发冲突判断（BR12）。",
        [("scoresheetId", "String"), ("courseId", "String"), ("groupId", "String"),
         ("status", "String"), ("version", "Integer"),
         ("confirmedAt", "LocalDateTime"), ("confirmedBy", "String")],
    ),
    "Score": (
        "一条分数：score 为 null 表示「未录入」，与 0 分是两种不同的事实（BR08）。",
        [("scoresheetId", "String"), ("studentId", "String"),
         ("score", "BigDecimal"), ("updatedAt", "LocalDateTime")],
    ),
    # ---------- 查询结果行 ----------
    "CourseListRow": (
        "「我的课程」列表行：课程 + 三项统计（BR13 口径在 SQL 里算）。",
        [("courseId", "String"), ("code", "String"), ("name", "String"),
         ("ownerTeacherId", "String"), ("ownerName", "String"),
         ("createdAt", "LocalDateTime"),
         ("totalStudents", "Integer"), ("notRecorded", "Integer"), ("failed", "Integer")],
    ),
    "GroupRow": (
        "课程工作台的班级分组行（含对应成绩单）。",
        [("groupId", "String"), ("scoresheetId", "String"), ("classId", "String"),
         ("className", "String"), ("status", "String"), ("memberCount", "Integer")],
    ),
    "MemberRow": (
        "课程成员行：学生 + 加入时班级 + 当前分数。",
        [("studentId", "String"), ("sno", "String"), ("name", "String"),
         ("groupId", "String"), ("joinedClassName", "String"),
         ("score", "BigDecimal")],
    ),
    "ScoreRow": (
        "成绩单里的一行学生的：学号、姓名、分数（null=未录入）。",
        [("studentId", "String"), ("sno", "String"), ("name", "String"),
         ("score", "BigDecimal")],
    ),
    "StudentCourseRow": (
        "学生侧「本人已加入的课程」行。status 为成绩单状态，决定能否下发分数（BR15）。",
        [("courseId", "String"), ("code", "String"), ("name", "String"),
         ("sheetStatus", "String"), ("score", "BigDecimal")],
    ),
}


def gen(name, doc, fields):
    if any(t == "BigDecimal" for _, t in fields):
        imports = ["java.math.BigDecimal"]
    else:
        imports = []
    if any(t == "LocalDateTime" for _, t in fields):
        imports.append("java.time.LocalDateTime")

    lines = ["package com.example.sms.domain;", ""]
    if imports:
        lines += ["import %s;" % i for i in imports] + [""]
    lines += ["/** %s */" % doc, "public class %s {" % name, ""]
    for f, t in fields:
        lines.append("    private %s %s;" % (t, f))
    lines.append("")
    for f, t in fields:
        cap = f[0].upper() + f[1:]
        lines.append("    public %s get%s() {" % (t, cap))
        lines.append("        return %s;" % f)
        lines.append("    }")
        lines.append("")
        lines.append("    public void set%s(%s %s) {" % (cap, t, f))
        lines.append("        this.%s = %s;" % (f, f))
        lines.append("    }")
        lines.append("")
    lines[-1] = "}"
    return "\n".join(lines) + "\n"


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, (doc, fields) in CLASSES.items():
        path = os.path.join(OUT, name + ".java")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(gen(name, doc, fields))
        print("wrote", path)


if __name__ == "__main__":
    main()
