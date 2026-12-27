"""Check approved lookup evidence, exact ID comparisons, and image digests offline."""
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
JAR = 'da6b16a6d3211c572801bb798a9dc6a82df7f4e2805c3a1d1aed53e8c8430380'
DATE = '2097-05-11'
COURSE = '分周实验'
FIRST, SECOND, THIRD = '六月首条样例', '五月第二条样例', '三月跨页样例'
CHECKS = [('date', SECOND, DATE), ('next', SECOND, COURSE), ('previous', FIRST, COURSE),
          ('page2', THIRD, COURSE), ('page1', SECOND, DATE)]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify(folder):
    data = json.loads((folder / "evidence.json").read_text("utf8"))
    assert data['jar'] == JAR
    assert data['scripts'] == {p:digest(ROOT / p) for p in ('run.py', 'sample.py')}
    assert data['widths'] == [320, 1280] and data['engine'] == 'msedge' and data['store'] == 'H2'
    assert data['finderAbsent'] == ['emptyOffice', 'receipt', 'teacher', 'student']
    assert data['humanAttempts'] == data['mainPageErrors'] == 0
    assert datetime.fromisoformat(data['utc']).utcoffset() == timedelta(0)
    expected = ['Tab'] * 6 + ['Enter', 'Tab', 'Enter'] + ['Tab'] * 5 + ['Control+a'] + list(DATE) + ['Enter']
    identities = {}
    names = {'evidence.json'}
    for row, width in zip(data['samples'], (320, 1280), strict=True):
        assert row['width'] == width and row['directKeys'] == expected
        assert all(row[k] is True for k in ('blankSuppressed', 'retainedDraft', 'refreshed', 'outsideFocusKept'))
        for r, (action, label, term) in zip(row['queries'], CHECKS, strict=True):
            assert (r['action'], r['label'], r['query']) == (action, label, term)
            assert r['status'] == 200 and r['sessions'] == 3 and r['returned'] is True
            assert r['sent'] == r['application'] and r['received'] == r['expected']
            pair = r['application'], r['expected']
            assert all(re.fullmatch('[a-f0-9]{64}', k) for k in pair)
            assert identities.setdefault(label, pair) == pair
        for c, name in zip(row['controls'], ['search', 'next', 'previous'], strict=True):
            assert c['name'] == name and 24 <= c['width'] <= width and 24 <= c['height'] <= 900
        for item, key in zip(row['photos'], ['date', 'result', 'empty', 'page2'], strict=True):
            file = f'{width}-{key}.png'
            assert item == dict(name=file, sha256=digest(folder / file))
            assert (folder / file).read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
            names.add(file)
    assert len({key for pair in identities.values() for key in pair}) == 6
    assert names == {p.name for p in folder.iterdir()}


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) > 2:
        raise SystemExit('Run Python 3.12 without -O. Optional argument is the observation directory.')
    verify(Path(sys.argv[1]) if len(sys.argv) == 2 else ROOT / 'report')
    print("PASS 10 exact lookups across 3 approvals, 2 widths, 8 screenshots and 8 ancillary checks")
