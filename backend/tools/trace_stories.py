"""Cross-reference the original teaching stories against a fresh Maven build."""
import argparse
import hashlib
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

# Group and method names refer to the tests under src/test/java.
CASES = """S01a 两个课堂入口、登录和拒绝无效凭据 AuthApi classroomEntryForwardsOnlyTheShell teacherLogin studentLogin badCredentials blankLoginName
S01b 教师导航和访问限制 AuthApi teacherNavigation studentCannotCallTeacherApi
S02 一次加载归属与全部课程 CoreTeaching combinedStudentReadKeepsProfileAndPublicationRules
S03 共享目录与搜索 DirectoryApi sharedAcrossTeachers searchNoMatch searchBySnoPrefix searchByNameFragment
S04 创建班级 DirectoryApi createClass duplicateClassName blankClassName
S05 班级改名 DirectoryApi renameClass renameMissingClass
S06 删除班级 DirectoryApi deleteClassInUse deleteEmptyClass
S07 创建学生与重复学号 DirectoryApi createStudentAccount snoConflict
S08 登录名后缀 DirectoryApi loginNameGetsSuffixWhenBaseTaken
S09 删除学生 DirectoryApi deleteStudentInCourse deleteStudentWithoutCourse
S10 教师课程范围与搜索 CourseApi listsOnlyOwnCourses searchByCode searchNoMatch
S11 建课及唯一代码 CourseApi createCourse duplicateCodeRejected invalidCodeFormatRejected blankNameRejected
S12 课程删除与归属 CourseApi deleteEmptyCourse deleteWithMembersRejected cannotDeleteOthersCourse
S13 成员按加入时班级分组 WorkspaceApi membersGroupedByJoinedClass othersCourseForbidden
S14 加入预览及重复保护 WorkspaceApi bulkPreview bulkExecute addExistingMember
S15 移除及草稿保护 WorkspaceApi removeMemberWithDraftScore removeMemberFromLockedSheet removeMemberWithoutScore
S16 整班暂存与非法、缺行、旧版拦截 CoreTeaching wholeClassWritesRejectPartialInvalidAndStalePayloadsWithoutChangingOtherRows
S17 清空恢复未录入 WorkspaceApi clearingBecomesNull nullIsNotZero onlyExplicitNullCanClearAnExistingScore
S18 冲突不写入 WorkspaceApi staleVersionRejected rejectedWriteDoesNotPersist
S19 公布前核对全班和版本 WorkspaceApi confirmWithMissingScoresRejected confirmLocksSheet publishingChecksTheRevisionReviewedByTheTeacher
S20 锁定和重复确认 WorkspaceApi confirmLocksSheet confirmTwiceIsRejected
S21 本人全部课程 StudentSelfApi listsAllJoinedCourses filterNoMatch
S22 统计边界 CourseApi statsFollowBr13 zeroStatsAreRealZeros
S23 挂起，验证基础模式锁定课程 CoreTeaching teacherCannotRenameEvenAnEmptyCourseAndOwnershipStillApplies officeCannotRenameOrPartiallyApplyCapacityButMayEditCapacityAlone
S24 当前班级和未分班 StudentSelfApi currentIdentity unassignedStudent
S25 零分、未通过、未公布保密 StudentSelfApi zeroScoreIsRealScore failingScore unpublishedNeverLeaksDraft filterUnpublished
S26 转班保留历史分组和成绩 DirectoryOperations transferChangesOnlyCurrentClassAndPreservesHistoricalMembershipAndGrades staleTransferIs409SameClass400AndMissingStudentOrClass404"""


def verify_build(build):
    jar, = build.glob("*.jar")
    classes = build / "classes"
    with zipfile.ZipFile(jar) as package:
        entries = {n for n in package.namelist() if n.startswith("BOOT-INF/classes/") and not n.endswith("/")}
        current = {"BOOT-INF/classes/" + p.relative_to(classes).as_posix(): p
                   for p in classes.rglob("*") if p.is_file()}
        if not current or set(current) != entries:
            raise ValueError("构建目录与运行包的文件集合不同")
        for name, path in current.items():
            if package.read(name) != path.read_bytes():
                raise ValueError(f"构建产物不一致 {name}")
    return hashlib.sha256(jar.read_bytes()).hexdigest(), len(current)


def trace(build):
    digest, count = verify_build(build)
    passed = set()
    reports = sorted((build / "surefire-reports").glob("TEST-*.xml"))
    for path in reports:
        suite = ET.parse(path).getroot()
        cases = suite.findall("testcase")
        if len(cases) != int(suite.get("tests")) or any(int(suite.get(k, 0)) for k in ("failures", "errors", "skipped")):
            raise ValueError(f"测试未全部成功或记录数量不一致 {path.name}")
        for case in cases:
            if any(case.find(k) is not None for k in ("failure", "error", "skipped")):
                raise ValueError(f"存在未通过的明细 {path.name}")
            passed.add((case.get("classname").split(".")[-1], case.get("name")))
    lines = ["# 用户故事与接口测试回查", "", f"运行包 SHA-256 为 `{digest}`。",
             f"包内 {count} 个应用文件与 classes 逐字节一致。核对了 {len(reports)} 份 Surefire 报告。",
             "各行列出已通过的代表性测试。仅证明列出的断言。页面、人工体验和教师认定需另查。",
             "", "| 故事 | 核查行为 | 测试类 | 已通过的方法 |", "|---|---|---|---|"]
    for line in CASES.splitlines():
        story, scope, group, *methods = line.split()
        group += "Test"
        missing = [m for m in methods if (group, m) not in passed]
        if missing:
            raise ValueError(f"{story} 缺少通过记录 {group} {missing}")
        names = "、".join(f"`{m}`" for m in methods)
        lines.append(f"| {story} | {scope} | `{group}` | {names} |")
    lines += ["", "附件三 S20 重复，按一项保留。S23 是挂起项，核对禁止修改的边界。S26 来自附件二与 BR05。",
              "S01a 的地址、返回和权限切换另查 folio_ui_test.py 的 test_classroom_entry_uses_server_path_and_survives_reload。",
              "S01b、S02、S16、S18 的页面另查 campus_ui_test.py 的 test_core_teaching_first_screen_and_immutable_identity。",
              "基础教学模式使用 --app.core-teaching=true。扩展模式保留进度看板、按行保存与其他学生服务。"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    report = trace(options.build.resolve(strict=True))
    with options.output.open("x", encoding="utf-8", newline="\n") as target:
        target.write(report)
    print(f"{len(CASES.splitlines())} 个故事编号已核对")
