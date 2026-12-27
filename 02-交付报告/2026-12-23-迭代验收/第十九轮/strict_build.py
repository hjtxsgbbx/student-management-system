"""Validate the four frozen round 19 build records through a JSON reader."""
from hashlib import sha256
import re
import json
import math


# Source18 -> source19 export bytes, including the recorded line endings.
_FILE_DIGESTS = {
    "backend/src/main/java/com/example/sms/directory/ClassService.java": (
        "ac8deabbcf94b0418d18698d4f110b4031689902511984de53a412abc34ebdf6",
        "1bc23cf668919a11a22e27aaf9f7cae554637d80a065dfbe7a91c4ea63f72cc6",
    ),
    "backend/src/main/resources/static/app.js": (
        "684b85de5f1edb2cf7f5f594ce5d4c43c52a7d844a2d8d92820f54a34484193a",
        "f13e93285fc6f7baac0b10b24dcb7f908d563831d4a1b9eb6b722595f6ef1ca9",
    ),
    "backend/src/main/resources/static/score-editor.js": (
        "65b80c161a87b9aad88e41cdb06440e0d35a745bc4c222779394daccb6607cb0",
        "0f02dc159b9fe43ea05414623333bb586ac966bd735c7afe42d659de11958dfc",
    ),
    "backend/src/main/resources/static/index.html": (
        "5102a7afbeb49de3df0d31f869e040d7a36f7794342eb0656c90c6c81b4594d2",
        "59f8bf9424aafeb0615f71a002bef005bc2eb36d6abc7c8d9d4a5cab892c538b",
    ),
    "backend/src/main/resources/static/teaching-polish.css": (
        "2c3387d9cf87c14182eef9d6ac203cc53f445c27ccb2c1904a5b0d004f6354e3",
        "b408bdd2f178ec568c85167a88ed499e4928ddad04e0f9f38ad780fff07840bf",
    ),
    "backend/src/test/java/com/example/sms/directory/DirectoryApiTest.java": (
        "47398a1708fb8f940e8825746f9c304aba4393599c55c0afec92d4939de35663",
        "ae01e5cf04aceabf76df70529474d9767cd3c5dd1ed1b1c817a30059e82667c6",
    ),
    "backend/tools/directory_flow_test.py": (
        "a92ae606cb88adefd58666e3859d9fdbbaeb421890c924ae2ed738ae4bc3064d",
        "592bebc7cb0f41afc4a9f82125218e0e28cd86c68de8f7882bccd46f2ffa40d2",
    ),
    "backend/tools/score_editor_ui_test.py": (
        "6e23c82f2c01bce88c450a1908e74e39e4c96888b2471ff8dec35d7126faee34",
        "9fcb0a7959ec36e57b5cad61b6480e717b59b47051f1b4129abde9244e27f3f2",
    ),
}
_LINE_ENDINGS = "9ac5b97bb18d9cf53fd734b63289ee3e69441019cdd504571eed9e2b6ef7e935"


def check_build(get):
    """Raise AssertionError at the invalid record or field, even under -O."""
    def require(ok, field):
        if not ok:
            raise AssertionError(field)

    def record(name, obj, **expected):
        require(type(obj) is dict and obj.keys() == expected.keys(), name + " fields")
        for key, value in expected.items():
            actual = obj[key]
            # Container markers defer the contents to their own checks below.
            if value is dict or value is list:
                require(type(actual) is value, f"{name}.{key}")
            else:
                require(type(actual) is type(value) and actual == value, f"{name}.{key}")

    jar = "e4adc123fb8d4344c69256db367d1224e396a5c92ffff48b5a0ebb52204a9852"
    build = get("rebuild.json")
    record("rebuild", build, commit="79a24a350b3964ab2d83eb2a0596b87d241b16c8",
           sourceFiles=397, sourceFileBytesMatchWorktree=True,
           sourceZipSha256="1d6efc41bc237c9ac059ecc9338b2f47e5283d954f9587a95fc63f8564763cd0",
           jarSha256=jar, rebuildSha256=jar,
           comparedEntries=564, entriesByType=dict, differences=[])
    counts = build["entriesByType"]
    record("rebuild.entriesByType", counts, metadata=7, loader=99, resources=109,
           classes=295, dependencies=54)
    require(sum(counts.values()) == build["comparedEntries"], "rebuild.comparedEntries")

    merge = get("merge.json")
    record("merge", merge, utc="2026-12-23T15:23:36+00:00",
           mode="temporary clone, fast-forward-only, no remote writes",
           base="3d54e15f32a4287ffa440e36cbd0ba37d9e73df8",
           baseTree="fb10a9af38904dee713191248acb15b933d31857",
           source=build["commit"], sourceTree="d4f8712bdc5e1538e188904eda017e3ea2042af4",
           docs="01ff5c0ac1fdc6b91b0592b17b8884449abf1fe1",
           docsTree="f878d39f27b621557b5e192d8c83e803279b796d",
           commits=70, fsckConnectivity=True, clean=True, staticChecks=True,
           sourceSHA256=build["sourceZipSha256"], files=build["sourceFiles"],
           byteIdentical=272, onlyLineEndings=list, different=[])
    paths = merge["onlyLineEndings"]
    require(len(paths) + merge["byteIdentical"] == merge["files"], "merge.files")
    for index, path in enumerate(paths):
        require(type(path) is str and re.fullmatch(r"backend/(?:[\w-]+/)*[\w.-]+", path)
                and path.split("/")[-1] not in (".", ".."), f"merge.onlyLineEndings[{index}]")
    require(paths == sorted(set(paths)), "merge.onlyLineEndings order or duplicates")
    require(sha256("\n".join(paths).encode()).hexdigest() == _LINE_ENDINGS,
            "merge.onlyLineEndings paths")

    bundle = get("bundle-verified.json")
    record("bundle-verified", bundle, timestamp="2026-12-23T15:22:46+00:00",
           gitExport="d83eb72d2e3971fc3e46a574945afecfd8847c76", sourceCommit=build["commit"],
           sha256="a1bc6f255ae988a547d434ef22afa57cb97ab24e5545455829f345fa323c2fae",
           gitPrerequisites=[], standaloneFiles=build["sourceFiles"],
           entryCount=build["sourceFiles"] + 2, equalSourceBytes=True,
           usesAlternateObjectStore=False, fsck="passed")

    changes = get("changes.json")
    record("changes", changes, files=dict, entries=list)
    files = changes["files"]
    require(files.keys() == _FILE_DIGESTS.keys(), "changes.files paths")
    entries = []
    for path, (before, after) in _FILE_DIGESTS.items():
        record("changes.files." + path, files[path], before=before, after=after)
        require(before != after, "changes.files." + path)
        if path.startswith("backend/src/main/java/"):
            relative = path.removeprefix("backend/src/main/java/").removesuffix(".java") + ".class"
        elif path.startswith("backend/src/main/resources/"):
            relative = path.removeprefix("backend/src/main/resources/")
        else:
            continue
        entries.append("BOOT-INF/classes/" + relative)
    require(changes["entries"] == sorted(entries), "changes.entries")


def _unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Repeated JSON field: " + key)
        obj[key] = value
    return obj


def _finite_number(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("Nonfinite number: " + value)
    return n


def decode(text):
    return json.loads(text, object_pairs_hook=_unique_object,
                      parse_constant=_finite_number, parse_float=_finite_number)


def read(path):
    return decode(path.read_text(encoding="utf8"))


def verify_files(root):
    """Verify the frozen measurement files against the pinned inventory."""
    manifest = root / "records.sha256"
    raw = manifest.read_bytes()
    if sha256(raw).hexdigest() != "411bfe15bdb4d862696c0d796781c8d4a6889656a1dd607c8b7ccbf3ac3ba603":
        raise ValueError("Measurement inventory has changed")
    for line in raw.decode("utf8").splitlines():
        expected, name = line.split("  ", 1)
        if sha256((root/name).read_bytes()).hexdigest() != expected:
            raise ValueError("Measurement differs: " + name)
