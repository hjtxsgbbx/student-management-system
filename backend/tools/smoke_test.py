"""冒烟测试：验证主要端点与关键业务规则（BR01—BR15）。

用法：先启动应用（使用 tools/demo.py 启动的独立教学实例），再 `python tools/smoke_test.py`
"""
import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("SMS_BASE_URL", "http://127.0.0.1:8080").rstrip("/")

passed = 0
failed = 0


def call(method, path, token=None, body=None):
    url = BASE + path
    data = None
    headers = {"Content-Type": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return e.code, raw


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  PASS  " + name)
    else:
        failed += 1
        print("  FAIL  " + name + ("  -> " + str(detail) if detail else ""))


print("== 认证 ==")
st, body = call("POST", "/api/auth/login", body={"loginName": "teacher01", "password": "123456"})
check("E1-1 教师登录 200", st == 200, st)
check("E1-1 返回 role=TEACHER", body and body["user"]["role"] == "TEACHER", body)
check("E1-1 redirectTo=/teacher/dashboard",
      body and body["redirectTo"] == "/teacher/dashboard", body)
tt = body["token"] if body else None

st2, _ = call("POST", "/api/auth/login", body={"loginName": "teacher01", "password": "bad"})
check("E1-1 错误口令 401 BAD_CREDENTIALS", st2 == 401, st2)

st3, _ = call("GET", "/api/me")
check("E1-2 无 token 401 UNAUTHORIZED", st3 == 401, st3)

print("== 外壳 / 看板 ==")
st, me = call("GET", "/api/me", tt)
check("E2-1 /api/me 200", st == 200, st)
check("E2-1 教师两条导航", me and len(me["navigation"]) == 2, me and me.get("navigation"))
check("E2-1 导航顺序：课程后目录",
      me and [n["key"] for n in me["navigation"]] == ["courses", "directory"],
      me and [n["key"] for n in me["navigation"]])

print("== P3 我的课程 ==")
st, courses = call("GET", "/api/teacher/courses", tt)
check("E3-1 200 且只列本人课程", st == 200 and len(courses["items"]) == 4, st)
c1 = next((c for c in courses["items"] if c["courseId"] == "crs_01"), None)
check("BR13 crs_01 统计 = 8/2/3",
      c1 and c1["stats"] == {"totalStudents": 8, "notRecorded": 2, "failed": 3},
      c1 and c1["stats"])
c4 = next((c for c in courses["items"] if c["courseId"] == "crs_04"), None)
check("P3 零值课程三个 0 都显示",
      c4 and c4["stats"] == {"totalStudents": 0, "notRecorded": 0, "failed": 0},
      c4 and c4["stats"])
check("E3-1 不含他人课程 crs_05",
      all(c["courseId"] != "crs_05" for c in courses["items"]), None)

st, created = call("POST", "/api/teacher/courses", tt,
                   {"code": "NET-401", "name": "计算机网络基础"})
check("E3-2 新建课程 201", st == 201, (st, created))
new_id = created["courseId"] if created else None
check("E3-2 归属自动为当前教师", created and created["ownerTeacherId"] == "t_01", created)
check("E3-2 新课程统计全 0",
      created and created["stats"] == {"totalStudents": 0, "notRecorded": 0, "failed": 0}, created)

st, dup = call("POST", "/api/teacher/courses", tt, {"code": "JAVA2026A", "name": "重复代码"})
check("E3-2 代码重复 400 VALIDATION_FAILED",
      st == 400 and dup["error"] == "VALIDATION_FAILED", (st, dup))
check("E3-2 错误落在 code 字段",
      dup and dup["fieldErrors"][0]["field"] == "code", dup)

st, blank = call("POST", "/api/teacher/courses", tt, {"code": "NET-999", "name": "   "})
check("E3-2 名称空白 400 且落在 name 字段",
      st == 400 and blank["fieldErrors"][0]["field"] == "name", (st, blank))

st, del_resp = call("DELETE", "/api/teacher/courses/crs_01", tt)
check("E3-3 有成员删除被拒 409 HAS_MEMBERS",
      st == 409 and del_resp["error"] == "HAS_MEMBERS", (st, del_resp))
check("E3-3 拒绝时说明关联人数",
      del_resp and del_resp["relation"]["memberCount"] == 8, del_resp)

st, del_ok = call("DELETE", "/api/teacher/courses/" + new_id, tt)
check("E3-3 无成员删除成功", st == 200 and del_ok["deleted"] is True, (st, del_ok))

print("== P4 班级与学生目录 ==")
st, classes = call("GET", "/api/classes", tt)
check("E4-1 共享目录 4 个班", st == 200 and len(classes["items"]) == 4, st)
check("E4-1 班级带学生数",
      any(c["classId"] == "cls_01" and c["studentCount"] == 6 for c in classes["items"]),
      classes)

st, students = call("GET", "/api/classes/cls_01/students", tt)
check("E4-5 分页默认 pageSize=5", st == 200 and students["pageSize"] == 5, students)
check("E4-5 该班共 6 人", students and students["total"] == 6, students)

st, nomatch = call("GET", "/api/classes/cls_01/students?q=2026019999", tt)
check("E4-5 搜索无匹配回显搜索词", nomatch and nomatch.get("query") == "2026019999", nomatch)
check("E4-5 搜索无匹配 total=0 且 matchedOf=6",
      nomatch and nomatch["total"] == 0 and nomatch["matchedOf"] == 6, nomatch)

st, newc = call("POST", "/api/classes", tt, {"name": "2026计算机应用3班"})
check("E4-2 新建班级 201", st == 201, (st, newc))
new_class = newc["classId"] if newc else None

st, taken = call("POST", "/api/classes", tt, {"name": "2026计算机应用1班"})
check("E4-2 名称重复 409 NAME_TAKEN", st == 409 and taken["error"] == "NAME_TAKEN", (st, taken))

st, renamed = call("PATCH", "/api/classes/" + new_class, tt, {"name": "2026计算机应用3班（新）"})
check("E4-3 重命名 200", st == 200 and renamed["name"].endswith("（新）"), (st, renamed))

st, gone = call("PATCH", "/api/classes/cls_09", tt, {"name": "不存在"})
check("E4-3 目标已消失 404 NOT_FOUND", st == 404 and gone["error"] == "NOT_FOUND", (st, gone))

st, inuse = call("DELETE", "/api/classes/cls_01", tt)
check("E4-4 有学生删除被拒 409 CLASS_IN_USE",
      st == 409 and inuse["error"] == "CLASS_IN_USE", (st, inuse))
check("E4-4 拒绝时给出关联关系",
      inuse and inuse["relation"]["studentCount"] == 6
      and inuse["relation"]["historyCourseGroupRefs"] == 4, inuse)

st, del_class = call("DELETE", "/api/classes/" + new_class, tt)
check("E4-4 空班级可删除", st == 200 and del_class["deleted"] is True, (st, del_class))

st, preview = call("POST", "/api/student-accounts", tt,
                   {"name": "孙悦", "sno": "2026010107", "classId": "cls_01", "dryRun": True})
check("E4-6 预览不落库（返回 200）", st == 200 and "preview" in preview, (st, preview))
check("E4-6 预览给出最终登录名",
      preview and preview["preview"]["loginName"] == "s2026010107", preview)

st, acc = call("POST", "/api/student-accounts", tt,
               {"name": "孙悦", "sno": "2026010107", "classId": "cls_01"})
check("E4-6 创建学生成功", st == 201 and acc["studentId"] == "stu_0107", (st, acc))
check("BR04 凭据只出现一次且 showOnce=true",
      acc and acc["account"]["showOnce"] is True
      and acc["account"]["initialPassword"] == "123456", acc)

st, again = call("POST", "/api/student-accounts", tt,
                 {"name": "孙悦", "sno": "2026010107", "classId": "cls_01"})
check("E4-6 同学号重复创建 409 SNO_TAKEN",
      st == 409 and again["error"] == "SNO_TAKEN", (st, again))

st, sno_dup = call("POST", "/api/student-accounts", tt,
                   {"name": "张三", "sno": "2026010101", "classId": "cls_01"})
check("E4-6 学号冲突 409 SNO_TAKEN", st == 409 and sno_dup["error"] == "SNO_TAKEN", (st, sno_dup))
check("BR04 学号冲突时不留半成品",
      sno_dup and sno_dup["atomicity"] == {"accountCreated": False, "profileCreated": False},
      sno_dup)

st, del_stu = call("DELETE", "/api/students/stu_0101", tt)
check("E4-7 已加入课程 409 STUDENT_IN_COURSE",
      st == 409 and del_stu["error"] == "STUDENT_IN_COURSE", (st, del_stu))
check("E4-7 拒绝时列出关联课程",
      del_stu and set(del_stu["relation"]["joinedCourses"]) == {"crs_01", "crs_02", "crs_03", "crs_05"},
      del_stu)

st, del_stu_ok = call("DELETE", "/api/students/stu_0107", tt)
check("E4-7 无关联学生可删除", st == 200 and del_stu_ok["deleted"] is True, (st, del_stu_ok))

print("== P5 课程工作台 ==")
st, members = call("GET", "/api/teacher/courses/crs_01/members", tt)
check("E5-1 成员区 200", st == 200, st)
check("E5-1 两个班级分组", members and members["groupCount"] == 2, members and members.get("groupCount"))
check("E5-1 成员总数 8", members and members["memberTotal"] == 8, None)
check("BR05 joinedClassName 是快照",
      members and all(m["joinedClassName"].startswith("2026") for m in members["members"]), None)

st, sheet = call("GET", "/api/teacher/courses/crs_01/scoresheets/grp_01a", tt)
check("E5-5 成绩单 DRAFT 且未锁定",
      st == 200 and sheet["status"] == "DRAFT" and sheet["locked"] is False, (st, sheet))
check("E5-5 version=6", sheet and sheet["version"] == 6, sheet)
check("BR08 null 与 0 分同时存在",
      sheet and sheet["scores"][0]["score"] is None and sheet["scores"][1]["score"] == 0.0,
      sheet and sheet["scores"])

st, bad = call("PUT", "/api/teacher/courses/crs_01/scoresheets/grp_01a", tt,
               {"version": 6, "scores": [{"studentId": "stu_0103", "score": 100.55}]})
check("E5-6 非法分数 400 INVALID_SCORE", st == 400 and bad["error"] == "INVALID_SCORE", (st, bad))
check("E5-6 不做部分保存", bad and bad["partialSave"] is False, bad)
check("E5-6 点名到人",
      bad and bad["fieldErrors"][0]["name"] == "王强", bad and bad["fieldErrors"])

st, saved = call("PUT", "/api/teacher/courses/crs_01/scoresheets/grp_01a", tt,
                 {"version": 6, "scores": [
                     {"studentId": "stu_0101", "score": 78},
                     {"studentId": "stu_0102", "score": 0},
                     {"studentId": "stu_0103", "score": 59.9},
                     {"studentId": "stu_0104", "score": 60}]})
check("E5-6 暂存成功且版本 +1", st == 200 and saved["version"] == 7, (st, saved))
check("E5-6 返回课程统计",
      saved and saved["courseStats"] == {"totalStudents": 8, "notRecorded": 1, "failed": 3},
      saved and saved.get("courseStats"))

st, stale = call("PUT", "/api/teacher/courses/crs_01/scoresheets/grp_01a", tt,
                 {"version": 6, "scores": [{"studentId": "stu_0101", "score": 85}]})
check("BR12 旧版本 409 STALE_VERSION", st == 409 and stale["error"] == "STALE_VERSION", (st, stale))
check("BR12 并列给出双方的值",
      stale and stale["yourVersion"] == 6 and stale["currentVersion"] == 7
      and stale["yourValues"][0]["score"] == 85 and stale["rejectedWrite"] is True, stale)

st, inc = call("POST", "/api/teacher/courses/crs_01/scoresheets/grp_01b/confirm?version=3", tt)
check("E5-7 有未录入 409 INCOMPLETE_SHEET",
      st == 409 and inc["error"] == "INCOMPLETE_SHEET", (st, inc))
check("E5-7 列出未录入学生", inc and len(inc["notRecorded"]) == 1, inc and inc.get("notRecorded"))

st, conf = call("POST", "/api/teacher/courses/crs_01/scoresheets/grp_01a/confirm?version=7", tt)
check("E5-7 全部录入后可确认", st == 200 and conf["status"] == "CONFIRMED", (st, conf))
check("E5-7 只影响本班", conf and conf["otherGroupsAffected"] is False, conf)

st, locked = call("PUT", "/api/teacher/courses/crs_01/scoresheets/grp_01a", tt,
                  {"version": 7, "scores": [{"studentId": "stu_0101", "score": 90}]})
check("BR10 确认后再写入 409 SHEET_LOCKED",
      st == 409 and locked["error"] == "SHEET_LOCKED", (st, locked))
check("BR10 拒绝时不写入", locked and locked["noWrite"] is True, locked)

st, bulk_prev = call("POST", "/api/teacher/courses/crs_01/members:bulk", tt,
                     {"dryRun": True, "classId": "cls_02"})
check("E5-2 批量预览 200", st == 200 and "toAdd" in bulk_prev, (st, bulk_prev))
check("E5-2 预览区分已在课程的人",
      bulk_prev and bulk_prev["alreadyMember"] == 4 and bulk_prev["toAdd"] == 6, bulk_prev)

st, add_dup = call("POST", "/api/teacher/courses/crs_01/members", tt, {"studentId": "stu_0102"})
check("E5-3 重复加入 409 ALREADY_MEMBER",
      st == 409 and add_dup["error"] == "ALREADY_MEMBER", (st, add_dup))

st, rm_locked = call("DELETE", "/api/teacher/courses/crs_01/members/stu_0101", tt)
check("E5-4 已锁定成绩单 409 SHEET_LOCKED",
      st == 409 and rm_locked["error"] == "SHEET_LOCKED", (st, rm_locked))

st, rm_draft = call("DELETE", "/api/teacher/courses/crs_01/members/stu_0202", tt)
check("E5-4 有草稿成绩 409 HAS_DRAFT_SCORE",
      st == 409 and rm_draft["error"] == "HAS_DRAFT_SCORE", (st, rm_draft))

print("== P6 学生侧 ==")
st, sbody = call("POST", "/api/auth/login", body={"loginName": "s2026010101", "password": "123456"})
check("学生登录 200 且 role=STUDENT",
      st == 200 and sbody["user"]["role"] == "STUDENT", (st, sbody))
check("学生落点 /student/grades", sbody and sbody["redirectTo"] == "/student/grades", sbody)
stk = sbody["token"]

st, sme = call("GET", "/api/student/me", stk)
check("E6-1 学生身份与当前班级",
      st == 200 and sme["className"] == "2026计算机应用1班", (st, sme))

st, scourses = call("GET", "/api/student/courses", stk)
check("E6-2 已加入全部 4 门课", st == 200 and scourses["total"] == 4, (st, scourses))
unpub = [c for c in scourses["items"] if c["publishStatus"] == "UNPUBLISHED"]
check("BR15 未公布课程列出来但无分数",
      len(unpub) == 1 and all(c["score"] is None and c["passStatus"] is None for c in unpub), unpub)
check("BR15 未公布不下发草稿值",
      unpub and unpub[0]["serverDraftScoreHidden"] is True, unpub)
failed_items = [c for c in scourses["items"] if c["passStatus"] == "FAILED"]
check("BR08 0 分计为未通过且显示 0.0",
      any(c["score"] == 0 for c in failed_items), failed_items)
check("E6-2 passLine=60.0", scourses and scourses["passLine"] == 60.0, scourses.get("passLine"))

st, filt = call("GET", "/api/student/courses?status=FAILED", stk)
check("E6-2 筛选 FAILED", st == 200 and filt["filter"] == "FAILED" and filt["matchedOf"] == 4, (st, filt))

# 「筛选无匹配」要用一个只修过已通过课程的学生，才能真的筛出 0 条
st, sbody2 = call("POST", "/api/auth/login", body={"loginName": "s2026010105", "password": "123456"})
stk2 = sbody2["token"] if sbody2 else None
st, filt_no = call("GET", "/api/student/courses?status=FAILED", stk2)
check("E6-2 筛选无匹配区分于无课程",
      st == 200 and filt_no["total"] == 0 and filt_no["matchedOf"] == 1, (st, filt_no))

print("== 越权（X-01）==")
st, forbidden = call("GET", "/api/teacher/courses", stk)
check("学生调教师接口 403 FORBIDDEN",
      st == 403 and forbidden["error"] == "FORBIDDEN", (st, forbidden))
check("越权响应体不含业务数据",
      forbidden and set(forbidden.keys()) == {"code", "error", "message"}, forbidden)

st, others = call("GET", "/api/teacher/courses/crs_05/members", tt)
check("教师请求他人课程 403", st == 403, (st, others))
st, others_sheet = call("GET", "/api/teacher/courses/crs_05/scoresheets/grp_05a", tt)
check("他人课程成绩单 403 且无数据",
      st == 403 and "scores" not in (others_sheet or {}), (st, others_sheet))

st, stu_teacher = call("GET", "/api/student/courses", tt)
check("教师调学生接口 403", st == 403, (st, stu_teacher))

print()
print("== E1-3 学生自助注册 ==")
st, reg = call("POST", "/api/auth/register", None,
               {"sno": "2026010408", "name": "龚悦", "password": "abc123456789XYZ"})
check("E1-3 待注册学生注册成功", st == 200, (st, reg))
check("E1-3 注册即登录（返回 token 与学生角色）",
      bool((reg or {}).get("token")) and reg["user"]["role"] == "STUDENT", reg)
check("E1-3 登录名为 s+学号", (reg or {}).get("user", {}).get("loginName") == "s2026010408", reg)

st, reg_login = call("POST", "/api/auth/login", None,
                     {"loginName": "s2026010408", "password": "abc123456789XYZ"})
check("E1-3 用自己设的口令能登录", st == 200, (st, reg_login))

st, dup = call("POST", "/api/auth/register", None,
               {"sno": "2026010408", "name": "龚悦", "password": "abc123456789XYZ"})
check("E1-3 重复注册 409 ALREADY_REGISTERED",
      st == 409 and dup.get("error") == "ALREADY_REGISTERED", (st, dup))

st, notroster = call("POST", "/api/auth/register", None,
                     {"sno": "99999999", "name": "张三", "password": "abc123456789XYZ"})
check("E1-3 学号不在名单 404 NOT_IN_ROSTER",
      st == 404 and notroster.get("error") == "NOT_IN_ROSTER", (st, notroster))

st, badname = call("POST", "/api/auth/register", None,
                   {"sno": "2026010407", "name": "张伟", "password": "abc123456789XYZ"})
check("E1-3 姓名不匹配 400 且点名 name 字段",
      st == 400 and badname.get("fieldErrors", [{}])[0].get("field") == "name", (st, badname))

st, weak = call("POST", "/api/auth/register", None,
                {"sno": "2026010408", "name": "龚悦", "password": "123"})
check("E1-3 口令过短 400", st == 400 and weak.get("error") == "VALIDATION_FAILED", (st, weak))

print()
print("=" * 46)
print("  通过 %d 项，失败 %d 项" % (passed, failed))
print("=" * 46)
raise SystemExit(1 if failed else 0)
