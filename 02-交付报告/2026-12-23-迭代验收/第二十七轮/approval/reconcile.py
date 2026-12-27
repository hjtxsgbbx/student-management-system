"""Cross-check three batches against the schedule in an independent H2 instance."""
import json
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
JAR = 'da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380'


def digest(value):
    return sha256(value.encode()).hexdigest()


def validate(data):
    assert data["jar"] == JAR
    assert data["sample"] == sha256((HERE / "sample.py").read_bytes()).hexdigest()
    ids = set()
    for item, start in zip(data["matches"], ["2097-06-01", "2097-05-04", "2097-03-02"], strict=True):
        assert item["first"] == start
        assert item["actual"] == item["scheduled"] and len(item["actual"]) == 3
        ids.update(item["actual"])
    assert len(ids) == 9 and all(len(k) == 64 and int(k, 16) >= 0 for k in ids)


def collect(jar):
    sys.path.insert(0, str(Path("tools").resolve()))
    from local_test_server import assert_runtime_fixture_free, test_server
    from playwright.sync_api import sync_playwright
    from sample import ADMIN, arrange
    assert_runtime_fixture_free(jar)
    result = dict(jar=JAR, sample=sha256((HERE / "sample.py").read_bytes()).hexdigest(), matches=[])
    with tempfile.TemporaryDirectory() as d:
        copy = Path(shutil.copyfile(jar, Path(d) / "app.jar"))
        assert sha256(copy.read_bytes()).hexdigest() == JAR
        with test_server(jar=copy, verification_fixture=True) as base, sync_playwright() as pw:
            api = pw.request.new_context()
            cases = arrange(api, base)
            account = {"loginName": ADMIN[0], "password": ADMIN[1]}
            auth = api.post(base + "/api/auth/login", data=account)
            assert auth.ok
            headers = {"Authorization": "Bearer " + auth.json()["token"]}

            def get(path, **params):
                resp = api.get(base + "/api/" + path, headers=headers, params=params)
                assert resp.ok
                return resp.json()

            board = get("schedule")
            course, = [x["courseId"] for x in board["courses"] if x["code"] == "LOOK-27"]
            slots = [s for s in board["sessions"] if s["courseId"] == course]
            assert len(slots) == 9 and len({s["date"] for s in slots}) == 9
            per_date = {s["date"]:s["sessionId"] for s in slots}
            for case in cases:
                entry, = get("campus/history", kind="creationApplication", q=case.app)["rows"]
                assert entry["applicationId"] == case.app and entry["requestId"] == case.request
                wanted = [per_date[day] for day in case.dates]
                assert entry["sessionIds"] == wanted
                result["matches"].append(dict(first=case.dates[0], scheduled=list(map(digest, wanted)),
                                              actual=list(map(digest, entry["sessionIds"]))))
            api.dispose()
    validate(result)
    return result


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (1, 3):
        raise SystemExit("Use Python without -O. Optional arguments: JAR NEW_JSON")
    if len(sys.argv) == 3:
        report = collect(Path(sys.argv[1]).resolve(strict=True))
        with Path(sys.argv[2]).open("x", encoding="utf8") as f:
            json.dump(report, f, indent=2)
    else:
        validate(json.loads((HERE / "sessions.json").read_text("utf8")))
    print("PASS 3 batches of 3 IDs match 9 scheduled sessions in order")
