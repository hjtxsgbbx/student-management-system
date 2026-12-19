"""并发探针：把「看起来对、并发下会错」的地方逐个压一遍。

前置：起服务（使用 tools/demo.py 启动的独立教学实例）
    python -X utf8 tools/demo.py

用法：
    python tools/concurrency_probe.py                 # 默认压 save（乐观锁闸门）
    python tools/concurrency_probe.py --target confirm
    python tools/concurrency_probe.py --target bulk -n 8

三个场景各验一件事：

| target    | 压什么 | 期望 |
|-----------|--------|------|
| `save`    | N 个请求带**同一个版本号**暂存成绩 | 只 1 个成功，其余 409 STALE_VERSION，版本只 +1 |
| `confirm` | N 个请求同时点**最终确认** | 只 1 个成功，其余 409 SHEET_LOCKED，confirmed_by 不被覆盖 |
| `bulk`    | N 个请求同时**按班批量加入** | **一个 500 都不能有**，成员数正确（幂等） |
| `create`  | N 个请求同时**新建课程** | **一个 500 都不能有**，ID 全部唯一（发号器） |

为什么要有这个工具：
    这三类问题串行调用永远是对的（功能测试照不出来），只有并发才暴露。
    修 bug 时用同一组探针"修前/修后"各跑一次，是最硬的证据。

注意：会改数据，跑完建议重启服务。
"""
import argparse
import json
import os
import threading
import urllib.error
import urllib.request

BASE = os.environ.get("SMS_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
SHEET = "/api/teacher/courses/crs_01/scoresheets/grp_01a"
EMPTY_COURSE = "/api/teacher/courses/crs_04"      # 种子里没有成员的课
CLASS_ID = "cls_01"                                # 该班 6 人


def call(method, path, token=None, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return e.code, {"error": raw[:120]}
    except Exception as e:                    # 连接层错误
        return -1, {"error": str(e)}


def fire(n, fn):
    """并发发 n 个请求，收集 (status, error) 列表"""
    results = []
    lock = threading.Lock()

    def worker(i):
        r = fn(i)
        with lock:
            results.append(r)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def show(results):
    counts = {}
    for st, err in results:
        counts[(st, err)] = counts.get((st, err), 0) + 1
    for (st, err), c in sorted(counts.items(), key=lambda x: str(x[0])):
        print(f"    {st} {err} × {c}")


def probe_save(token, n):
    st, sheet = call("GET", SHEET, token)
    if st != 200:
        print("读成绩单失败", st, sheet)
        return False
    if sheet.get("locked"):
        print("该成绩单已确认（只读）——跳过，不是失败。重启服务后再跑。")
        return None
    version = sheet["version"]
    print(f"起始版本 v{version}，并发 {n} 个请求，全部携带 v{version}")

    def one(i):
        st, b = call("PUT", SHEET, token,
                     {"version": version, "scores": [{"studentId": "stu_0101", "score": (i + 1) * 10 % 100}]})
        value = next((r.get('score') for r in b.get('latestValues', []) if r['studentId'] == 'stu_0101'), None)
        return st, b.get("error") or "OK", b.get('currentVersion'), value

    results = fire(n, one)
    show([(st, err) for st, err, _, _ in results])
    ok = sum(1 for st, *_ in results if st == 200)
    st2, sheet2 = call("GET", SHEET, token)
    if st2 != 200:
        return False
    winner = next(r['score'] for r in sheet2['scores'] if r['studentId'] == 'stu_0101')
    conflict = results.count((409, 'STALE_VERSION', version + 1, winner))
    print(f"成功 {ok} / 冲突 {conflict}，最终版本 v{sheet2['version']}（期望 v{version + 1}）")
    return ok == 1 and conflict == n - 1 and sheet2["version"] == version + 1


def probe_confirm(token, n):
    # 先把 4 人填满，才可能确认成功
    st, sheet = call("GET", SHEET, token)
    if st != 200 or sheet.get("locked"):
        print(f"成绩单不可用（HTTP {st}，可能已确认）——跳过，不是失败。重启服务后再跑。")
        return None
    st, saved = call("PUT", SHEET, token, {"version": sheet["version"], "scores": [
        {"studentId": "stu_0101", "score": 78}, {"studentId": "stu_0102", "score": 11},
        {"studentId": "stu_0103", "score": 59.9}, {"studentId": "stu_0104", "score": 60}]})
    if st != 200:
        print("填分数失败", st)
        return False

    print(f"并发 {n} 个请求同时点最终确认")

    def one(i):
        st, b = call("POST", SHEET + "/confirm?version=" + str(saved["version"]), token, {})
        return st, b.get("error") or "OK"

    results = fire(n, one)
    show(results)
    ok = sum(1 for st, _ in results if st == 200)
    st2, sheet2 = call("GET", SHEET, token)
    print(f"成功 {ok}（期望 1），最终 confirmedBy={sheet2.get('confirmedBy')}")
    return (ok == 1 and results.count((409, "SHEET_LOCKED")) == n - 1
            and sheet2.get("locked") is True and sheet2.get("confirmedBy") == "t_01")


def probe_bulk(token, n):
    st, before = call("GET", EMPTY_COURSE + "/members", token)
    if st != 200:
        print("读课程失败", st, before)
        return False
    print(f"课程 crs_04 当前成员 {before.get('memberTotal')}，并发 {n} 个请求同时按班加入 cls_01")

    path = EMPTY_COURSE + "/members:bulk"
    st, reviewed = call("POST", path, token,
                        {"dryRun": True, "classId": CLASS_ID, "expectedCourseVersion": before["courseVersion"]})
    if st != 200 or not reviewed.get("preview"):
        print("预览失败", st, reviewed)
        return False

    def one(i):
        st, b = call("POST", path, token, {"dryRun": False, "classId": CLASS_ID, "preview": reviewed["preview"]})
        return st, b.get("error") or "OK"

    results = fire(n, one)
    show(results)
    bad = [r for r in results if r[0] >= 500]
    st2, after = call("GET", EMPTY_COURSE + "/members", token)
    print(f"5xx 数量 {len(bad)}（期望 0），最终成员数 {after.get('memberTotal')}（期望 6）")
    return len(results) == n and all(st == 200 for st, _ in results) and after.get("memberTotal") == 6


def probe_create(token, n):
    """并发新建课程：验证发号器不会算出重复 ID（原来会撞主键 → 500）。"""
    print(f"并发 {n} 个请求同时新建课程（代码各不相同，只有 ID 可能撞）")

    def one(i):
        st, b = call("POST", "/api/teacher/courses", token,
                     {"code": f"CP-{i:02d}-{int(__import__('time').time() * 1000) % 100000}",
                      "name": f"并发课{i}"})
        return st, b.get("error") or "OK", b.get("courseId")

    results = []
    lock = threading.Lock()

    def worker(i):
        st, err, cid = one(i)
        with lock:
            results.append((st, err, cid))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    counts = {}
    for st, err, _ in results:
        counts[(st, err)] = counts.get((st, err), 0) + 1
    for k, v in sorted(counts.items(), key=str):
        print(f"    {k[0]} {k[1]} × {v}")

    bad = [r for r in results if r[0] >= 500]
    ids = [cid for st, _, cid in results if st == 201]
    print(f"5xx {len(bad)}（期望 0），成功 {len(ids)}，ID 唯一 {len(set(ids)) == len(ids)}")
    return len(bad) == 0 and len(ids) == n and len(set(ids)) == n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", choices=["save", "confirm", "bulk", "create"], default="save")
    ap.add_argument("-n", "--threads", type=int, default=8)
    args = ap.parse_args()

    st, body = call("POST", "/api/auth/login",
                    body={"loginName": "teacher01", "password": "123456"})
    if st != 200:
        print("登录失败，服务起了吗？", st, body)
        return 1
    token = body["token"]

    print(f"=== 并发探针：{args.target}（{args.threads} 线程）===")
    passed = {"save": probe_save, "confirm": probe_confirm, "bulk": probe_bulk,
                       "create": probe_create}[args.target](
        token, args.threads)
    if passed is None:
        print("— 跳过（数据已终态），退出码 2")
        return 2
    print("✔ 通过" if passed else "✘ 不通过：并发下出现了不应该的结果")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
