"""Offline verification of membership snapshots and the login-name collision example."""
from hashlib import sha256
import json
from pathlib import Path
import sys


def verify(root):
    if not __debug__:
        raise RuntimeError("Run without -O")
    data = json.loads((root / "results.json").read_text(encoding="utf8"))
    assert data["jar"] == "a2ff98822ab8c098831930274f74ec625b15f443c621381c5d2f651f9052d7cd"
    assert data["fixture"] == "077c9cbbb50b955ff35a53e11c7984a8236797f29d756623b3992cb2a6d09880"
    assert set(data["screenshots"]) == {"before.png", "after.png", "suffix.png"}
    for file, digest in data["screenshots"].items():
        assert sha256((root / file).read_bytes()).hexdigest() == digest
    change = data["S13"]
    assert change["course"] == "crs_01"
    assert change["transfer"] == dict(studentId="stu_0101", sno="2026010101", name="张伟",
                                     previousClassId="cls_01", classId="cls_02", className="2026计算机应用2班")
    for moment, current in (("before","cls_01"), ("after","cls_02")):
        snapshot = change[moment]
        assert snapshot["status"] == 200 and snapshot["currentClassIds"] == [current]
        assert len(snapshot["ui"]) == 2 and len(snapshot["api"]) == 8
        for number, (group, names) in enumerate((("grp_01a", ["张伟","李静","王强","赵敏"]),
                                                ("grp_01b", ["孙悦","周航","吴迪","郑爽"])), 1):
            label = f"2026计算机应用{number}班"
            panel, = [p for p in snapshot["ui"] if p["heading"] == label]
            assert len(panel["rows"]) == 4
            for i, name in enumerate(names, 1):
                sno = f"2026010{number}0{i}"
                assert dict(sno=sno, name=name, basis="加入时班级：" + label) in panel["rows"]
                assert dict(sno=sno, name=name, groupId=group, joinedClassName=label) in snapshot["api"]
    account = data["S08"]
    assert "'2026019901','占位学生','cls_01','s2026010107'" in account["seed"]
    assert account["previewStatus"] == 200 and account["status"] == 201
    assert account["sno"] == "2026010107" and account["name"] == "后缀测试"
    assert account["account"] == dict(baseName="s2026010107", baseNameTaken=True, loginName="s2026010107-2")
    assert account["finalUI"] == account["previewUI"] == account["preview"] == "s2026010107-2"
    print("PASS S08 exact conflict example, S13 eight UI rows and API groups before and after transfer")


if __name__ == "__main__":
    verify(Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent / "evidence")
