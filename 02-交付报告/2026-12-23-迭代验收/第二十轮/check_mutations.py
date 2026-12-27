"""Reject missing fields and incorrect types in build records and malformed JSON."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import json
import sys

PREV = Path(__file__).resolve().parent.parent/"第十九轮"
sys.path.insert(0, str(PREV))
import strict_build


def corruptions(value):
    if type(value) is bool:
        return [not value, int(value), str(value).lower(), "false" if value else "true", None, [], {}]
    if type(value) is int:
        return [float(value), value+1, str(value), True, False, None]
    if type(value) is str:
        return [None, 0, "", value+" "]
    if type(value) is list:
        return [None, False, {}, "", value+[None]]
    if type(value) is dict:
        return [None, [], {"unrecognized":1, **value}]
    raise ValueError("Missing mutation rule")


def visit(node, path=()):
    if path:
        for alternate in corruptions(node):
            yield path, alternate, False
        yield path, None, True
    if isinstance(node, dict):
        for field, child in node.items():
            yield from visit(child, path+(field,))
    elif isinstance(node, list):
        for index, child in enumerate(node):
            yield from visit(child, path+(index,))


def tests():
    files = ("merge.json", "rebuild.json", "bundle-verified.json", "changes.json")
    original = {key:strict_build.read(PREV/key) for key in files}
    strict_build.check_build(original.__getitem__)
    counts = Counter()
    for filename, pristine in original.items():
        for path, invalid, missing in visit(pristine):
            sample = deepcopy(pristine)
            target = sample
            for part in path[:-1]:
                target = target[part]
            if missing:
                del target[path[-1]]
            else:
                target[path[-1]] = invalid
            try:
                strict_build.check_build({**original,filename:sample}.__getitem__)
            except AssertionError:
                counts[filename] += 1
            else:
                raise AssertionError((filename,path,invalid))
    documents = ['{"ok":false,"ok":true}', '{"nested":{"count":1,"count":2}}',
                 '{"value":NaN}', '{"value":Infinity}', '{"value":-Infinity}', '{"value":1e999}']
    for sample in documents:
        try:
            strict_build.decode(sample)
        except ValueError:
            counts["malformed JSON"] += 1
        else:
            raise AssertionError(sample)
    strict_build.check_build(original.__getitem__)
    assert all(counts[k] > 0 for k in files) and counts["malformed JSON"] == len(documents)
    return dict(counts)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    results = tests()
    print(json.dumps(results, sort_keys=True))
    print("PASS",sum(results.values()),"rejections, original valid before and after")
