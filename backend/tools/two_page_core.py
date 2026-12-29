"""Check a two-page core sheet and the read-only policy with an isolated H2 instance."""

import os
import argparse
import hashlib
import json
import urllib.request as req
from pathlib import Path
from urllib.error import HTTPError
from local_test_server import (
    test_server,
    fixture_args,
    server_env,
    assert_runtime_fixture_free,
)

if not __debug__:
    raise SystemExit("two_page_core requires assertions. Disable -O and PYTHONOPTIMIZE.")


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--jar", required=True, type=Path)
jar = parser.parse_args().jar.resolve()
assert_runtime_fixture_free(jar)
print(
    "sha256",
    hashlib.sha256(jar.read_bytes()).hexdigest(),
    "script",
    hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
)
opener = req.build_opener(req.ProxyHandler({}))


def get(method, path, token=None, body=None, status=200):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = req.Request(
        base + "/api/" + path,
        headers=headers,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
    )
    try:
        r = opener.open(request, timeout=20)
    except HTTPError as e:
        r = e
    with r:
        data = json.load(r)
        assert r.status == status, (
            method,
            path,
            r.status,
            data.get("error"),
            data.get("message"),
        )
        return data


def login(name):
    return get("POST", "auth/login", body={"loginName": name, "password": "123456"})[
        "token"
    ]


with test_server(
    *fixture_args(),
    "--app.core-teaching=true",
    env=server_env(os.environ, True),
    jar=jar,
) as base:
    t = login("teacher01")
    s = login("s2026010105")
    course = "teacher/courses/crs_01/"
    sheet = course + "scoresheets/grp_01a"

    def marks():
        return next(
            c
            for c in get("GET", "student/courses?includeProfile=true", s)["items"]
            if c["courseId"] == "crs_01"
        )

    before = get("GET", course + "scoresheets/grp_01b", t)
    added = get("POST", course + "members", t, {"studentId": "stu_0105"})
    assert added["studentId"] == "stu_0105"
    initial = get("GET", sheet + "?pageSize=100", t)
    rows = [
        {"studentId": p["studentId"], "score": v}
        for p, v in zip(initial["scores"], [89, 0, 59.9, 60, None], strict=True)
    ]
    assert rows[-1]["studentId"] == "stu_0105"
    version = initial["version"]

    def save():
        return get("PUT", sheet, t, {"version": version, "scores": rows})["version"]

    version = save()
    first = get("GET", sheet, t)
    assert len(first["scores"]) == 4 and all(
        r["score"] is not None for r in first["scores"]
    )
    assert (
        first["classTotal"] == 5
        and first["classRecorded"] == 4
        and first["firstMissingPage"] == 2
    ), first
    missing = get("POST", sheet + "/confirm?version=" + str(version), t, {}, 409)
    assert (
        missing["error"] == "INCOMPLETE_SHEET"
        and missing["scannedPages"] == [1, 2]
        and missing["notRecorded"][0]["studentId"] == "stu_0105"
    ), missing
    assert missing["notRecorded"][0]["position"] == 5
    assert (
        get("GET", sheet, t)["version"] == version
        and not get("GET", sheet, t)["locked"]
    )
    print(
        "PASS 1: complete first page, 4/5, missing page 2. HTTP 409",
        missing["error"],
        missing["notRecorded"],
    )
    rows[-1]["score"] = 0
    version = save()
    draft = marks()
    assert draft["score"] is None and draft["publishStatus"] == "UNPUBLISHED"
    assert get("GET", sheet + "?page=2", t)["scores"][0]["score"] == 0
    print("PASS 2: draft 0 hidden, persisted on page 2. v", version)
    lock = get("POST", sheet + "/confirm?version=" + str(version), t, {})
    assert lock["locked"]
    final = marks()
    assert final["score"] == 0 and final["passStatus"] == "FAILED"
    locked = get("GET", sheet, t)
    rows[-1]["score"] = 99
    denial = get("PUT", sheet, t, {"version": locked["version"], "scores": rows}, 409)
    assert denial["error"] == "SHEET_LOCKED" and marks()["score"] == 0
    assert get("GET", course + "scoresheets/grp_01b", t) == before
    print(
        "PASS 3: published 0, FAILED, HTTP 409",
        denial["error"],
        "other class unchanged",
    )

    t = login("teacher01")
    admin = login("admin01")
    for kind in ["CORRECTION", "RETAKE", "MAKEUP"]:
        no = get(
            "POST",
            "results/changes",
            t,
            dict(
                sheetId=locked["scoresheetId"],
                studentId=rows[-1]["studentId"],
                version=locked["version"],
                score=82,
                kind=kind,
                reason="课堂复核",
            ),
            409,
        )
        assert no["error"] == "SHEET_LOCKED"
        assert (
            next(
                x
                for x in get(
                    "GET", "student/courses?includeProfile=true", login("s2026010105")
                )["items"]
                if x["courseId"] == "crs_01"
            )["score"]
            == 0
        )
        assert get("GET", sheet, t) == locked
        print("PASS no changes", kind, no["error"], "0 retained after sign-in")
    assert not any(
        x["sheetId"] == locked["scoresheetId"]
        for x in get("GET", "results/records", admin)["changes"]
    )
