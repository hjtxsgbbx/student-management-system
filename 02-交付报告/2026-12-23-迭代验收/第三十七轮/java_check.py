"""Clone the local standalone bundle into a new directory and archive reduced Surefire results."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inspect(target, jar_hash):
    records = []
    for path in sorted((target/"surefire-reports").glob("TEST-*.xml")):
        node = ET.parse(path).getroot()
        cases = []
        for case in node.findall("testcase"):
            states = [f.tag for f in case if f.tag not in ("system-out","system-err","properties")]
            cases.append(dict(group=case.attrib["classname"],case=case.attrib["name"],
                              time=case.attrib["time"],state=",".join(states) if states else "passed"))
        counts = {key:int(node.attrib[key]) for key in ("tests","failures","errors","skipped","flakes")}
        if len(cases) != counts["tests"]:
            raise ValueError(path.name)
        records.append(dict(file=path.name,sha256=digest(path),counts=counts,cases=cases))
    return dict(jar=jar_hash,reports=records)


def check(data):
    before = json.loads((HERE.parent/"第十五轮/JUnit.json").read_text(encoding="utf8"))
    cases = [c for report in data["reports"] for c in report["cases"]]
    if data["jar"] != json.loads((HERE/"rebuild.json").read_text(encoding="utf8"))["jarSha256"] or len(data["reports"])!=42 or len(cases)!=445:
        raise ValueError("Wrong archive or incomplete set of reports")
    for report in data["reports"]:
        counts = report["counts"]
        if counts["tests"] != len(report["cases"]) or any(n for k,n in counts.items() if k!="tests"):
            raise ValueError(report["file"])
    ids = {(c["group"],c["case"]) for c in cases if c["state"]=="passed"}
    previous = {(c["group"],c["case"]) for c in before["tests"]}
    additions = {("com.example.sms.directory.DirectoryApiTest", case)
                 for case in ("missingClassName","trimClassName","createClassNameLength(String)[1]","createClassNameLength(String)[2]","renameClassNameLength(String)[1]","renameClassNameLength(String)[2]")}
    additions |= {("com.example.sms.schedule.ScheduleApiTest", name)
                  for name in json.loads((HERE.parent / "第二十四轮/red.json").read_text("utf8"))}
    if len(ids)!=445 or ids!=previous | additions:
        raise ValueError("Nonpassing, duplicate or mismatched cases")
    print("PASS 445 individual results, 42 suites, no errors, skips, failures or flakes")


def run(bundle, source, work):
    sys.path.insert(0,str(Path("tools").resolve()))
    from run_all_tests import find_mvn
    meta = json.loads((HERE/"bundle-verified.json").read_text(encoding="utf8"))
    build = json.loads((HERE/"rebuild.json").read_text(encoding="utf8"))
    if digest(bundle)!=meta["sha256"] or digest(source)!=build["sourceZipSha256"]:
        raise ValueError("Supply both frozen source artifacts")
    work.mkdir(parents=True,exist_ok=False)
    clone = work/"copy"
    subprocess.run(["git","clone","--no-local",str(bundle),str(clone)],check=True)
    subprocess.run(["git","fsck","--full"],cwd=clone,check=True)
    with ZipFile(source) as source_zip:
        if len(source_zip.namelist())!=401 or any((clone/n).read_bytes()!=source_zip.read(n) for n in source_zip.namelist()):
            raise ValueError("Source files differ")
    target = clone/"backend/target"
    command = [find_mvn(),"-o","-B","-DargLine=-Xms32m -Xmx512m -XX:+UseSerialGC -XX:ActiveProcessorCount=2","package"]
    subprocess.run(command,cwd=clone/"backend",check=True)
    data = inspect(target,digest(target/"student-management-system-1.0.0.jar"))
    (work/"java.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    check(data)


if __name__=="__main__":
    if len(sys.argv)==1:
        check(json.loads((HERE/"java.json").read_text(encoding="utf8")))
    elif len(sys.argv)==4:
        run(*(Path(s).resolve() for s in sys.argv[1:]))
    else:
        raise SystemExit("python java_check.py [BUNDLE SOURCE_ZIP NEW_DIRECTORY]")
