"""Read-only validation of the local archive or of a separate new capture."""
from statistics import median
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
CASES = {"login": "/#/login",
         "missing": "/#/teacher/dashboard?status=missing",
         "combined": "/#/teacher/dashboard",
         "malformed": "/#/teacher/dashboard?course=%E0%A4%A&status=%&view=%ZZ"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


ARCHIVE = "38b3481c390d22f44f583c299bd5fda2749ec69e00f64b62cca55b828b06b24e"
JAR = "a2ff98822ab8c098831930274f74ec625b15f443c621381c5d2f651f9052d7cd"
# Counts derived from teaching-fixture.sql. The draft score of zero is recorded.
GROUPS = [
    ["crs_01", "grp_01a", "DRAFT", 3, 4, 2, 1, 0, 0],
    ["crs_01", "grp_01b", "DRAFT", 3, 4, 1, 0, 1, 1],
    ["crs_02", "grp_02a", "DRAFT", 3, 4, 2, 1, 0, 0],
    ["crs_03", "grp_03a", "CONFIRMED", 3, 3, 1, 0, 1, 1],
    ["crs_04", "", None, 0, 0, 0, 0, 0, 0],
]


def expected(subset, status="all", course="", search="", mode="all"):
    def total(i):
        return sum(g[i] for g in subset)

    published = mode == "published"
    return dict(visible=True, normalized=True, clean=True, labels=True, course=course,
                status=status, search=search, mode=mode, view="list",
                counts=[len(subset), len(GROUPS), sum(bool(g[1]) for g in subset),
                        len({g[0] for g in subset})],
                progress=f"{total(3)} / {total(4)}",
                links=sorted("#/teacher/courses/" + g[0] + ("?group=" + g[1] if g[1] else "")
                             for g in subset),
                bands=[] if published else [total(i) for i in range(5, 9)], empty=published)


def check(condition, reason):
    if not condition:
        raise SystemExit("Mismatch: " + reason)


def validate(row, key):
    case = key[-1]
    ident = str(key)
    check(tuple(row[k] for k in ("cycle", "width", "lane", "case")) == key, ident + " order")
    check("failure" not in row, ident + " " + str(row.get("failure")))
    check(row["errors"] == row["external"] == 0 and row["requests"] >= 4 and row["doc"] == 200,
          ident + " document")
    http = dict(me=[["GET", 200]], board=[["GET", 200]], overview=[["GET", 200]],
                login=[["POST", 200]] if case == "login" else [])
    check(row["http"] == http and row["teacher"] and row["schedule"] and row["groups"] == GROUPS,
          ident + " API")
    states = [expected(GROUPS[:3], "missing") if case == "missing" else expected(GROUPS)]
    times = ["start", "load"]
    if case == "login":
        times.append("click")
    times.append("visible")
    if case == "combined":
        times.extend(["edit", "edited"])
        states.extend([expected(GROUPS[:2], "missing", "crs_01"),
                       expected(GROUPS[1:2], "missing", "crs_01", "target"),
                       expected(GROUPS[1:2], "missing", "crs_01", "target", "published")])
    check(row["states"] == states, ident + " visible results or URL")
    times.append("end")
    check(all(0 < row[a] < row[b] for a, b in zip(times, times[1:])), ident + " timing")


def summarize(name, rows, start="start", end="visible"):
    durations = [row[end] - row[start] for row in rows]
    good = sum(d <= 2_500_000 for d in durations)
    print(f"{name:21} n={len(rows):2} <=2500ms={good:2} >2500ms={len(rows)-good:2} "
          f"median={median(durations)/1000:.3f}ms max={max(durations)/1000:.3f}ms")


def audit(path):
    data = json.loads(path.read_text("utf8"))
    if path.resolve() == (HERE / "results.json").resolve():
        check(digest(path) == ARCHIVE and data["jar"] == JAR, "archive digest or release")
    check(data["run"] == digest(HERE / "run.py"), "collector digest")
    rows = data["rows"]
    check(len(rows) == 48, "sample count")
    cursor, last_end = 0, 0
    cases = ["missing", "combined", "malformed"]
    for i in range(3):
        for width in (1, 3):
            for case in ["login"] + cases[i:] + cases[:i]:
                batch = rows[cursor:cursor+width]
                cursor += width
                for lane, row in enumerate(batch, 1):
                    validate(row, (i + 1, width, lane, case))
                check(min(r["start"] for r in batch) > last_end, "separate batches")
                check(max(r["start"] for r in batch) < min(r["load"] for r in batch),
                      "overlapping navigations")
                last_end = max(r["end"] for r in batch)
    print("Verified 12 logins and 36 dashboard navigations. JAR SHA256", data["jar"])
    for width in (1, 3):
        print(f"Concurrent contexts: {width}")
        login = [r for r in rows if r["width"] == width and r["case"] == "login"]
        board = [r for r in rows if r["width"] == width and r["case"] != "login"]
        summarize("login page to visible", login)
        summarize("login click to visible", login, "click")
        summarize("dashboard goto(load)", board, end="load")
        summarize("dashboard visible", board)
        for case in cases:
            summarize(case, [r for r in board if r["case"] == case])
        summarize("filter actions", [r for r in board if r["case"] == "combined"], "edit", "edited")


if __name__ == "__main__":
    audit((Path(sys.argv[1]) if len(sys.argv) > 1 else HERE) / "results.json")
