"""Exercise the classroom public course code using a new local H2 server."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http.client import HTTPConnection
import json
import os
from pathlib import Path
from threading import Barrier
from time import perf_counter_ns
from urllib.parse import urlsplit

from local_test_server import assert_runtime_fixture_free, fixture_args, server_env, test_server


COURSES = "/teacher/courses"
OFFERS = "/campus/offerings"


def verify(jar, rounds):
    assert_runtime_fixture_free(jar)
    args = [*fixture_args(), "--app.core-teaching=true", "--sms.allow-parallel-sections=true"]
    with test_server(*args, jar=jar, env=server_env(os.environ, True)) as base:
        address = urlsplit(base)
        if address.hostname != "127.0.0.1" or not address.port:
            raise RuntimeError("只允许访问本次启动的本机教学实例")

        def request(path, token=None, body=None):
            conn = HTTPConnection("127.0.0.1", address.port, timeout=25)
            headers = {"Content-Type": "application/json"}
            if token:
                headers["Authorization"] = "Bearer " + token
            data = json.dumps(body).encode() if body is not None else None
            try:
                conn.request("GET" if body is None else "POST", "/api" + path, data, headers)
                response = conn.getresponse()
                return response.status, json.loads(response.read())
            finally:
                conn.close()

        def login(name):
            status, result = request("/auth/login", body=dict(loginName=name, password="123456"))
            assert status == 200
            return result["token"]

        teacher, second = login("teacher01"), login("teacher02")
        office, batch = login("admin01"), login("admin01")
        for token in (teacher, second, office, batch):
            status, user = request("/me", token)
            assert status == 200 and user["coreTeaching"] is True
        status, term = request("/campus/terms", office,
                               dict(title="代码核对", start="2028-01-01", end="2099-12-31"))
        assert status == 200
        target = dict(teacherId="t_02", termId=term["termId"])
        settings = dict(capacity=30, credits=3)

        def read(code):
            matches = []
            for auth in (teacher, second):
                status, courses = request(COURSES + "?q=" + code, auth)
                assert status == 200
                matches += [item["name"] for item in courses["items"] if item["code"] == code]
            return matches

        # A preview is not a reservation. Let another role claim the code in between.
        prior = dict(**target, rows=[dict(**settings, code="BEFORE-A", name="允许创建"),
                                     dict(**settings, code="BEFORE-B", name="原计划")])
        status, preview = request(OFFERS + "/batch/preview", batch, prior)
        assert status == 200 and preview["errorCount"] == 0
        status, _ = request(COURSES, teacher, dict(code="BEFORE-B", name="教师先建"))
        assert status == 201
        status, denied = request(OFFERS + "/batch", batch, prior)
        assert status == 400 and denied["error"] == "INVALID_COURSE_BATCH"
        assert read("BEFORE-A") == [] and read("BEFORE-B") == ["教师先建"]

        samples = []
        with ThreadPoolExecutor(max_workers=3) as workers:
            for i in range(rounds):
                barrier = Barrier(3, timeout=15)
                code = f"RACE-{i:03d}"
                extra = f"PAIR-{i:03d}"
                names = ["教师单开", "教务单开", "教务批量"]
                candidates = [
                    (COURSES, teacher, dict(code=code, name=names[0])),
                    (OFFERS, office, dict(**target, **settings, code=code, name=names[1])),
                    (OFFERS + "/batch", batch, dict(**target, rows=[
                        dict(**settings, code=extra, name="同批陪测"), dict(**settings, code=code, name=names[2])])),
                ]

                def submit(index):
                    barrier.wait()
                    start = perf_counter_ns()
                    result, detail = request(*candidates[index])
                    return dict(index=index, startNs=start, endNs=perf_counter_ns(),
                                status=result, error=detail.get("error"))

                calls = sorted(workers.map(submit, [(j + i) % 3 for j in range(3)]), key=lambda x:x["index"])
                winners = [c["index"] for c in calls if c["status"] < 300]
                assert len(winners) == 1, calls
                winner = winners[0]
                for n, call in enumerate(calls):
                    if n == winner:
                        assert call["status"] == (201, 200, 200)[n], calls
                    else:
                        rejection = [(400, "VALIDATION_FAILED"), (409, "COURSE_CODE_IN_USE"),
                                     (400, "INVALID_COURSE_BATCH")][n]
                        assert (call["status"],call["error"]) == rejection, calls
                same, companion = read(code), read(extra)
                assert same == [names[winner]], (calls,same)
                assert companion == (["同批陪测"] if winner == 2 else []), (calls,companion)
                overlap = min(c["endNs"] for c in calls) - max(c["startNs"] for c in calls)
                samples.append(dict(code=code, calls=calls, winner=names[winner], overlapNs=overlap,
                                    saved=same, companion=companion))
        return dict(jar=sha256(jar.read_bytes()).hexdigest(), staleBatchRolledBack=True, samples=samples,
                    overlapRounds=sum(s["overlapNs"] > 0 for s in samples),
                    scope="临时 H2，三个客户端的请求区间。未测 SQL 是否同一时刻执行。")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("本工具使用断言，不能关闭断言运行")
    parser = argparse.ArgumentParser()
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rounds", type=int, choices=range(1,31), default=12)
    args = parser.parse_args()
    report = verify(args.jar.resolve(strict=True), args.rounds)
    with args.output.open("x", encoding="utf8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(report["jar"], len(report["samples"]), report["overlapRounds"])
