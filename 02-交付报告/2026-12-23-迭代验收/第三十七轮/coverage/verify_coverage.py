"""Recompute R37 coverage from XML, cross-check CSV, test identities and class bytes."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from run_coverage import HERE, ARG_LINE, PLUGIN, VERSION, digest


METRICS = ("INSTRUCTION", "BRANCH", "LINE", "CLASS")
# Sorted identities from R35's independently imported build.
TEST_IDS = "32573d0d882647586802fc1065f191eb28c28151a16c25251eac63a5ef613f3f"
JAVA_FILES = "6eecc272da0ad6f24c6a927b48233fb71eaf77f85972e43599a0004365d2be17"
CLASS_FILES = "0856f637f25d831a4c0572079d9f9a38d6e0c001f9202ff033d83a842e493601"
FOCUS = (
    "student/StudentSelfService", "auth/AuthService", "directory/DirectoryOperationsService",
    "workspace/ScoresheetService", "gradebook/GradebookService",
    "results/ResultPublication", "results/ReviewController", "results/TranscriptService",
    "schedule/EnrollmentService", "schedule/WaitlistRecheck", "schedule/AcademicRequests",
    "schedule/SlotFinder", "schedule/AttendanceService",
)


def require(condition, label):
    if not condition:
        raise ValueError(label)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def inventory(archive, prefix, suffix):
    with ZipFile(archive) as z:
        names = [n for n in z.namelist() if n.startswith(prefix) and n.endswith(suffix)]
        require(len(set(names)) == len(names), "Duplicate archive entry")
        return {n.removeprefix(prefix): sha256(z.read(n)).hexdigest() for n in sorted(names)}


def inventory_hash(items):
    return sha256("".join(f"{v}  {k}\n" for k, v in sorted(items.items())).encode()).hexdigest()


def tests_in(target):
    suites = []
    for path in sorted((target / "surefire-reports").glob("TEST-*.xml")):
        node = ET.parse(path).getroot()
        tests = []
        for case in node.findall("testcase"):
            require(case.get("classname") == node.get("name"), "Mismatched case owner")
            states = [x.tag for x in case if x.tag not in ("system-out", "system-err", "properties")]
            tests.append(dict(name=case.attrib["name"], state=",".join(states) or "passed"))
        counts = {k: int(node.attrib[k]) for k in ("tests", "errors", "failures", "skipped", "flakes")}
        suites.append(dict(name=node.attrib["name"], sha256=digest(path), counts=counts, cases=tests))
    return suites


def check_tests(suites):
    ids = []
    for suite in suites:
        require(suite["counts"] == dict(tests=len(suite["cases"]), errors=0, failures=0,
                                        skipped=0, flakes=0), suite["name"])
        for case in suite["cases"]:
            require(case["state"] == "passed", case["name"])
            ids.append((suite["name"], case["name"]))
    require(len(suites) == len({s["name"] for s in suites}) == 42, "Wrong suites")
    require(len(ids) == len(set(ids)) == 445, "Missing or repeated cases")
    key = "".join(f"{group}::{case}\n" for group, case in sorted(ids))
    require(sha256(key.encode()).hexdigest() == TEST_IDS, "Unexpected test identities")


def counters(node):
    return Counter({(x.attrib["type"], attr): int(x.attrib[attr]) for x in node.findall("counter")
                    for attr in ("missed", "covered") if x.attrib["type"] in METRICS})


def rates(node):
    result = {}
    values = counters(node)
    for metric in METRICS:
        covered, missed = values[metric, "covered"], values[metric, "missed"]
        total = covered + missed
        result[metric] = dict(covered=covered, missed=missed, total=total,
                              percent=round(100 * covered / total, 2) if total else None)
    return result


def measurements(folder, classes):
    root = ET.parse(folder / "jacoco.xml").getroot()
    sessions = root.findall("sessioninfo")
    require(len(sessions) == 1 and sessions[0].get("id") == "Folio-R37-JUnit", "Unexpected session")
    files = {}
    by_class = {}
    totals = Counter()
    for package in root.findall("package"):
        for node in package.findall("class"):
            name = node.attrib["name"]
            require(name + ".class" in classes, "Unbound class: " + name)
            c = counters(node)
            if c["CLASS", "covered"] + c["CLASS", "missed"]:
                by_class[name.replace("/", ".").replace("$", ".")] = c
        for node in package.findall("sourcefile"):
            path = package.attrib["name"] + "/" + node.attrib["name"]
            require(path not in files, "Repeated source: " + path)
            files[path] = node
            c = counters(node)
            totals.update(c)
            lines = node.findall("line")
            require(len(lines) == len({l.attrib["nr"] for l in lines}), "Repeated line")
            for metric in ("INSTRUCTION", "BRANCH"):
                for attr in ("missed", "covered"):
                    key = attr[0] + metric[0].lower()
                    require(sum(int(l.attrib[key]) for l in lines) == c[metric, attr], path)
            hit = sum(int(l.attrib["ci"]) > 0 for l in lines)
            require((hit, len(lines) - hit) == (c["LINE", "covered"], c["LINE", "missed"]), path)
    require(totals == counters(root), "Source totals differ from report")
    require(sum(c["CLASS", "covered"] for c in by_class.values()) == totals["CLASS", "covered"]
            and len(by_class) == totals["CLASS", "covered"] + totals["CLASS", "missed"], "Class totals")
    with (folder / "jacoco.csv").open(encoding="utf-8-sig", newline="") as stream:
        remaining = by_class.copy()
        for row in csv.DictReader(stream):
            name = row["PACKAGE"] + "." + row["CLASS"]
            c = remaining.pop(name)
            for metric in ("INSTRUCTION", "BRANCH", "LINE"):
                for attr in ("missed", "covered"):
                    require(int(row[metric + "_" + attr.upper()]) == c[metric, attr], name)
        require(not remaining, "Missing CSV classes")
    focus = {p: rates(files["com/example/sms/" + p + ".java"]) for p in FOCUS}
    return dict(overall=rates(root), focus=focus, session=sessions[0].attrib,
                sourceFiles=len(files), xmlClasses=len(root.findall("package/class")))


def check_run(run, source, jar):
    require(run["passed"] and run["mavenExit"] == 0 and run["pluginVersion"] == VERSION,
            "Unsuccessful coverage build")
    require(run["jarSha256"] == run["rebuiltJarSha256"] and
            run["mavenArgs"] == ["-o", "-B", "-Dmaven.repo.local=../repo",
                                 "-DargLine=" + ARG_LINE, "package", PLUGIN], "Build identity")
    if source:
        require(digest(source) == run["sourceZipSha256"], "Source digest mismatch")
    if jar:
        require(digest(jar) == run["jarSha256"], "JAR digest mismatch")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path)
    ap.add_argument("--jar", type=Path)
    ap.add_argument("--work", type=Path, help="Inspect a fresh run instead of the archived reports")
    args = ap.parse_args()
    saved = read(HERE / "summary.json")
    classes = read(HERE / "classes.json")
    require(len(classes) == 299 and inventory_hash(classes) == saved["classListSha256"] == CLASS_FILES,
            "Class list")
    require(saved["javaListSha256"] == JAVA_FILES and saved["fileCounts"] ==
            dict(mainJavaFiles=146, testJavaFiles=43, classFiles=299), "Production and test file counts")
    if args.source:
        java = inventory(args.source, "backend/src/", ".java")
        require(inventory_hash(java) == saved["javaListSha256"], "Java source list")
    if args.jar:
        require(inventory(args.jar, "BOOT-INF/classes/", ".class") == classes, "JAR class bytes")
    check_run(saved["run"], args.source, args.jar)
    if args.work:
        run = read(args.work / "run.json")
        check_run(run, args.source, args.jar)
        require(run["jarSha256"] == saved["run"]["jarSha256"] and
                run["sourceZipSha256"] == saved["run"]["sourceZipSha256"], "Different inputs")
        target = args.work / "backend/target"
        actual = {p.relative_to(target / "classes").as_posix(): digest(p)
                  for p in (target / "classes").rglob("*.class")}
        require(actual == classes, "Compiled classes differ")
        check_tests(tests_in(target))
        require((target / "jacoco.exec").stat().st_size > 0, "Missing probes")
        measured = measurements(target / "site/jacoco", classes)
    else:
        for name in ("jacoco.exec", "jacoco.csv", "jacoco.xml", "tests.json", "classes.json", "attempts.json"):
            require(digest(HERE / name) == saved["sha256"][name], "Digest mismatch: " + name)
        attempts = read(HERE / "attempts.json")
        require(sum(t["run"] == saved["run"] for t in attempts) == 1, "Missing run record")
        require(all(t["run"]["passed"] or t.get("reason") for t in attempts), "Missing failure record")
        replay = {n: saved["sha256"][n] for n in ("jacoco.exec", "jacoco.xml", "jacoco.csv")}
        require(any(t["run"]["passed"] and t["run"]["mode"] == "replay"
                    and t["run"]["jarSha256"] == saved["run"]["jarSha256"]
                    and t["run"]["sourceZipSha256"] == saved["run"]["sourceZipSha256"]
                    and t.get("replaySha256") == replay for t in attempts), "Missing probe replay")
        check_tests(read(HERE / "tests.json"))
        measured = measurements(HERE, classes)
        require(measured == saved["measurements"], "Saved measurements differ")
    print("PASS 42 suites, 445 JUnit cases, 299 production class files")
    print(json.dumps(measured["overall"], indent=2))


if __name__ == "__main__":
    main()
