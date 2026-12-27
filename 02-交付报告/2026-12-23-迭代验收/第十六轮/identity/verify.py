"""Offline check of S01b observations. Requires only the standard library."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
PACKAGE = "f3b298fa8dff7dab45386e862c15c90745b4a7a83791b150dd950795e91e6cbd"
FIXTURE = "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
AUTH = "/api/auth/login"
OPTIONS = "/api/auth/options"
ME = "/api/me"
BOARD = "/api/teacher/gradebook"
PREFIX = [
    ["start", "GET", OPTIONS], ["start", "GET", OPTIONS, 200],
    ["first", "POST", AUTH], ["first", "POST", AUTH, 200],
    ["first", "GET", ME], ["first", "GET", ME, 401],
    ["first", "GET", OPTIONS], ["first", "GET", OPTIONS, 200],
    ["retry", "POST", AUTH], ["retry", "POST", AUTH, 200],
    ["retry", "GET", ME], ["retry", "GET", ME, 200],
]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_case(case):
    assert "failure" not in case and case["start"] == "/login"
    assert case["simulated"] == 1 and case["pageErrors"] == case["blocked"] == 0
    events = case["events"]
    assert events[:len(PREFIX)] == PREFIX
    tail = events[len(PREFIX):]
    assert ["retry", "GET", BOARD] in tail and ["retry", "GET", BOARD, 200] in tail
    for item in tail:
        assert item[:2] == ["retry", "GET"]
        assert item[2] in {BOARD, "/api/campus/overview", "/api/live"}
        assert len(item) == 3 or item[3:] == [200]
    raw = (ROOT / f"notice-{case['width']}.png").read_bytes()
    assert raw.startswith(b"\x89PNG\r\n\x1a\n")
    assert case["returned"] == {
        "businessMounts": 0, "businessRemaining": 0, "readingMounts": 1,
        "hashChanges": 0, "alertInViewport": True, "overflow": 0, "route": "/login",
        "form": True, "ready": True, "message": "登录已过期，请重新登录",
        "imageSha256": hashlib.sha256(raw).hexdigest(),
    }
    assert case["recovered"] == {
        "route": "/teacher/dashboard", "groups": 5, "rail": True, "formRemaining": 0,
    }
    print(case["width"], "login 200 -> simulated me 401 -> login form -> login 200 -> me 200 -> dashboard")


def main():
    if not __debug__:
        raise RuntimeError("Run without -O")
    data = json.loads((ROOT / "results.json").read_text("utf8"))
    assert data["jar"] == PACKAGE and data["fixture"] == FIXTURE and data["sourceUnchanged"] is True
    assert data["edge"] and [(c["width"], c["height"]) for c in data["cases"]] == [(1440, 900), (320, 800)]
    for case in data["cases"]:
        check_case(case)
    if len(sys.argv) > 1:
        assert digest(Path(sys.argv[1])) == PACKAGE
        print("JAR matched")
    fixture = Path("src/test/resources/verification/teaching-fixture.sql")
    if fixture.is_file():
        assert digest(fixture) == FIXTURE
        print("Fixture matched")
    print("S01b simulated identity response evidence verified")


if __name__ == "__main__":
    main()
