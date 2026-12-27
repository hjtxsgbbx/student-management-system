"""Two-teacher directory races on a fresh loopback MySQL. Run from backend."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from threading import Barrier
from time import perf_counter_ns

ROUNDS = 8
KINDS = ("create", "rename", "delete")
API = "/api/classes"
TAKEN = "该班级名称已存在"
GONE = "该班级已被删除"


def require(ok, label):
    if not ok:
        raise ValueError(label)


def valid_reply(method, key, name, status, body):
    if status == 409:
        return (body.get("error") == "NAME_TAKEN" and body.get("message") == TAKEN
                and body.get("fieldErrors") == [{"field": "name", "reason": TAKEN}])
    if status == 404:
        return body.get("error") == "NOT_FOUND" and body.get("message") == GONE
    if method == "DELETE":
        return status == 200 and body.get("classId") == key and body.get("deleted") is True
    return (status == (201 if method == "POST" else 200)
            and re.fullmatch(r"cls_[0-9]+", body.get("classId", "")) is not None
            and (not key or body["classId"] == key) and body.get("name") == name
            and body.get("studentCount") == 0)


def overlap(pair):
    return max(0, min(a["endNs"] for a in pair) - max(a["startNs"] for a in pair))


def verdict(kind, pair):
    codes = [a["status"] for a in pair]
    if not all(a["replyValid"] is True for a in pair):
        return False
    if kind == "delete":
        return codes in ([200, 200], [200, 404])
    return sorted(codes) == [201 if kind == "create" else 200, 409]


def summarize(data):
    summary = {}
    for kind in KINDS:
        rows = [row for row in data["samples"] if row["kind"] == kind]
        calls = [a for row in rows for a in row["pair"]]
        summary[kind] = dict(
            attempts=len(calls), statuses=dict(sorted(Counter(str(a["status"]) for a in calls).items())),
            overlappingPairs=sum(overlap(row["pair"]) > 0 for row in rows),
            unexpectedPairs=sum(not verdict(kind, row["pair"]) for row in rows),
            readbackFailures=sum(row.get("readback") is not True for row in rows),
            postDeleteChecks=sum(row.get("stale", {}).get("status") == 404
                                 and row["stale"]["replyValid"] is True for row in rows))
    return summary


def verify(data):
    require(data["finished"] is True and data["differentTeachers"] is True, "run")
    require(data["jarSha256"] == "e4adc123fb8d4344c69256db367d1224e396a5c92ffff48b5a0ebb52204a9852"
            and re.fullmatch(r"8\.4\.\d+ Win64", data["mysql"]), "build")
    rows = data["samples"]
    require(len(rows) == ROUNDS * len(KINDS), "missing races")
    last = 0
    for index, row in enumerate(rows):
        kind = KINDS[index % len(KINDS)]
        number = index // len(KINDS) + 1
        require(row["kind"] == kind and type(row["round"]) is int and row["round"] == number, "order")
        pair = row["pair"]
        methods = {"create": ["POST", "POST"], "rename": ["PATCH", "PATCH"],
                   "delete": ["DELETE", "PATCH"]}[kind]
        require([a["method"] for a in pair] == methods, "methods")
        require([a["actor"] for a in pair] == (["A", "B"] if number % 2 else ["B", "A"]), "actors")
        extra = [row["stale"]] if kind == "delete" else []
        for a in pair + extra:
            require(all(type(a[k]) is int for k in ("startNs", "endNs", "status"))
                    and last <= a["startNs"] < a["endNs"] and a["replyValid"] is True, "attempt")
        last = max(a["endNs"] for a in pair)
        require(verdict(kind, pair) and type(row["overlapNs"]) is int and row["overlapNs"] == overlap(pair) > 0, "pair")
        if extra:
            stale = row["stale"]
            require(stale["actor"] == pair[1]["actor"] and stale["method"] == "PATCH"
                    and stale["startNs"] >= last and stale["status"] == 404, "stale rename")
            last = stale["endNs"]
        require(row["readback"] is True, "directory state")
    summary = summarize(data)
    for row in data["summary"].values():
        require(all(type(n) is int for key,n in row.items() if key!="statuses")
                and all(type(n) is int for n in row["statuses"].values()), "summary counts")
    require(json.dumps(summary, sort_keys=True, allow_nan=False) == json.dumps(data["summary"], sort_keys=True, allow_nan=False) and all(r["overlappingPairs"] == ROUNDS for r in summary.values()),
            "summary or overlap")
    return summary


def exercise(db, port, data):
    from verify_local_reliability import DB, send

    def login(number):
        status, body, _ = send(port, "POST", "/api/auth/login",
                               body={"loginName": f"teacher0{number}", "password": "123456"})
        require(status == 200 and body["user"]["role"] == "TEACHER"
                and body["user"]["userId"] == f"t_0{number}" and body["token"], "teacher")
        return body["token"]

    tokens = {"A": login(1), "B": login(2)}
    data["differentTeachers"] = tokens["A"] != tokens["B"]
    require(data["differentTeachers"], "teachers")
    origin = perf_counter_ns()

    def snapshot():
        lines = db.sql(DB, "SELECT class_id, HEX(name) FROM school_class").stdout.splitlines()
        actual = {key: bytes.fromhex(value).decode("utf8") for key, value
                  in (line.split("\t") for line in lines)}
        require(len(lines) == len(actual) == len(set(actual.values())), "duplicate class")
        for token in tokens.values():
            code, body, _ = send(port, "GET", API, token)
            items = body["items"]
            require(code == 200 and len(items) == len(actual)
                    and {r["classId"]: r["name"] for r in items} == actual, "teacher view")
        return actual

    def attempt(actor, method, key, name, gate=None):
        path = API + ("/" + key if key else "")
        payload = {"name": name} if method != "DELETE" else None
        result = dict(actor=actor, method=method, status=0, replyValid=False)
        if gate:
            gate.wait(timeout=20)
        result["startNs"] = perf_counter_ns() - origin
        try:
            status, body, _ = send(port, method, path, tokens[actor], payload)
            result["status"] = status
            result["replyValid"] = valid_reply(method, key, name, status, body)
            return result, body.get("classId")
        except Exception as exc:
            result["failure"] = type(exc).__name__
            return result, None
        finally:
            result["endNs"] = perf_counter_ns() - origin

    with ThreadPoolExecutor(max_workers=2) as pool:
        for i in range(1, ROUNDS + 1):
            actors = ("A", "B") if i % 2 else ("B", "A")
            for kind in KINDS:
                name = f"R19-{kind}-{i}"
                before = snapshot()
                require(name not in before.values(), "target already exists")
                keys = []
                for j in range({"create": 0, "rename": 2, "delete": 1}[kind]):
                    original = f"{name}-old{j}"
                    response, key = attempt(actors[j], "POST", None, original)
                    require(response["replyValid"] and response["status"] == 201 and key not in before,
                            "setup")
                    before[key] = original
                    keys.append(key)
                if keys:
                    require(snapshot() == before, "setup state")
                if kind == "create":
                    jobs = (("POST", None), ("POST", None))
                elif kind == "rename":
                    jobs = (("PATCH", keys[0]), ("PATCH", keys[1]))
                else:
                    jobs = (("DELETE", keys[0]), ("PATCH", keys[0]))
                gate = Barrier(2)
                tasks = [pool.submit(attempt, actor, method, key, name, gate)
                         for actor, (method, key) in zip(actors, jobs, strict=True)]
                answers = [task.result() for task in tasks]
                pair = [result for result, _ in answers]
                row = dict(round=i, kind=kind, pair=pair, overlapNs=overlap(pair), readback=False)
                data["samples"].append(row)
                after = snapshot()
                if not verdict(kind, pair):
                    continue
                expected = before.copy()
                if kind == "delete":
                    del expected[keys[0]]
                    row["stale"], _ = attempt(actors[1], "PATCH", keys[0], name)
                    row["readback"] = after == expected == snapshot()
                else:
                    winner, = [key for result, key in answers if result["status"] < 300]
                    expected[winner] = name
                    row["readback"] = (kind != "create" or winner not in before) and after == expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--mysql-bin", type=Path)
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--verify", action="store_true", help="Only check the existing anonymous report")
    args = parser.parse_args()
    if args.verify:
        print(json.dumps(verify(json.loads(args.samples.read_text("utf8"))), indent=2))
        return 0
    if not args.jar or not args.mysql_bin or args.samples.suffix != ".json" or args.samples.is_symlink():
        parser.error("Use --jar, --mysql-bin, and --samples NEW.json")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path("tools").resolve()))
    from verify_local_reliability import (DB, WindowsRecovery, check_jar, check_server,
                                          loopback_port, seed, test_server)

    data = dict(startedUtc=datetime.now(timezone.utc).isoformat(), finished=False, samples=[])
    with args.samples.open("x", encoding="utf8") as stream:
        try:
            jar = args.jar.resolve(strict=True)
            data["jarSha256"] = sha256(jar.read_bytes()).hexdigest()
            check_jar(jar)
            with WindowsRecovery(args.mysql_bin).open() as db:
                data["mysql"], _ = check_server(db)
                seed(db, DB, 0)
                with test_server("--spring.profiles.active=mysql", "--spring.config.location=classpath:/",
                                 env=db.app_env(DB, demo=True), jar=jar) as base:
                    exercise(db, loopback_port(base), data)
            require(data["jarSha256"] == sha256(jar.read_bytes()).hexdigest(), "jar changed")
            data["finished"] = True
            data["summary"] = summarize(data)
            print(json.dumps(verify(data), indent=2))
        except Exception as exc:
            data["failure"] = type(exc).__name__
            data["failureLine"] = exc.__traceback__.tb_lineno
            data["summary"] = summarize(data)
            print("FAIL", data["failure"], data["failureLine"], json.dumps(data["summary"]))
            return 1
        finally:
            json.dump(data, stream, indent=2, allow_nan=False)
            stream.write("\n")
    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
