"""Classify each collected test by its pytest fixture closure, without running the suite."""
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REFERENCE = HERE.parent / "第十四轮/browser"


class Cases:
    def __init__(self):
        self.rows = {}

    def pytest_collection_finish(self, session):
        for item in session.items:
            path = Path(item.path)
            suite = path.stem
            group = self.rows.setdefault(suite,dict(source=hashlib.sha256(path.read_bytes()).hexdigest(),tests={}))
            if item.name in group["tests"]:
                raise ValueError("Duplicate case: "+item.nodeid)
            dependencies = sorted(item.fixturenames)
            if "browser" in dependencies:
                runtime = "browser fixture"
            elif suite == "motion_scheduler_test" or item.name == "test_atmosphere_javascript_syntax_and_headless_motion_policy":
                runtime = "node"
            else:
                raise ValueError("Review new execution path: "+item.nodeid)
            group["tests"][item.name] = dict(runtime=runtime, fixtures=dependencies)


def verify(rows):
    counts = {"browser fixture":0,"node":0}
    if set(rows) != {f.stem for f in REFERENCE.glob("*.json")}:
        raise ValueError("Module set changed")
    for suite, record in rows.items():
        tests = record["tests"]
        expected = json.loads((REFERENCE/(suite+".json")).read_text(encoding="utf8"))
        if set(tests)!={r["case"] for r in expected["cases"]}:
            raise ValueError("Collected names differ: "+suite)
        for name, info in tests.items():
            condition = info["runtime"] == "browser fixture"
            if condition != ("browser" in info["fixtures"]):
                raise ValueError(name)
            if not condition and suite!="motion_scheduler_test" and name!="test_atmosphere_javascript_syntax_and_headless_motion_policy":
                raise ValueError(name)
            counts[info["runtime"]] += 1
    if counts != {"browser fixture":386,"node":3}:
        raise ValueError(counts)
    print("PASS collected suite membership",counts)


if __name__ == "__main__":
    if len(sys.argv)==1:
        verify(json.loads((HERE/"runtimes.json").read_text(encoding="utf8"))["suites"])
    else:
        sys.modules["_wmi"] = None
        sys.path.insert(0,str(Path("tools").resolve()))
        import pytest
        cases = Cases()
        files = ["tools/"+p.stem+".py" for p in sorted(REFERENCE.glob("*.json"))]
        rc = pytest.main(["--collect-only","-qq","-o","addopts=","-p","no:cacheprovider",
                          "--rootdir=.","--confcutdir=.",*files],plugins=[cases])
        if rc:
            raise SystemExit(rc)
        with Path(sys.argv[1]).open("x",encoding="utf8") as f:
            json.dump(dict(pytest=version("pytest"), suites=cases.rows),f,ensure_ascii=False,indent=2)
            f.write("\n")
        verify(cases.rows)
