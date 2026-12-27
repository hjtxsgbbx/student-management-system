"""Summarize raw timings without starting applications. Run beside timing.py."""
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys

path = Path(sys.argv[1]) if len(sys.argv) == 2 else Path(__file__).with_name('runs.json')
data = json.loads(path.read_text(encoding='utf8'))
if data['scriptSha256'] != sha256(Path(__file__).with_name('timing.py').read_bytes()).hexdigest():
    raise ValueError('Capture script differs')
rows = data['serial'] + data['paired']
if len(rows) != data['planned'] or sum(bool(r['ok']) for r in rows) != data['passed']:
    raise ValueError('Incorrect denominator or pass count')
if data['failed'] != len(rows)-data['passed']:
    raise ValueError('Unreconciled failures')

for kind in ('live','mock'):
    for phase in ('serial','paired'):
        runs = [r for r in data[phase] if r['kind']==kind]
        if sorted(r['index'] for r in runs) != [1,2,3,4]:
            raise ValueError('Incomplete run order')
        print(kind,phase,'attempts',len(runs),'failed',sum(not r['ok'] for r in runs))
        metrics = {'navigation':('navigate','gotoReturned')}
        if kind == 'live':
            metrics.update(login=('loginWait','loginResponse'),roundtrip=('loginRequest','loginResponse'),
                           identity=('loginWait','meResponse'),visible=('meResponse','railChecked'))
        for name,(left,right) in metrics.items():
            observed = [r['msFromStart'] for r in runs if r['ok']]
            values = [record[right]-record[left] for record in observed]
            if values:
                print(f'{name} n={len(values)} median={median(values):.1f} max={max(values):.1f}')
        if phase=='paired':
            for key in ('pairedOverlapMs','additionalJvmStartingMs'):
                overlap = [r[key] for r in runs if key in r]
                if overlap:
                    print(f'{key} n={len(overlap)} min={min(overlap):.1f} max={max(overlap):.1f}')
        busy = [r['machineBusyPct'] for r in runs if r.get('machineBusyPct') is not None]
        if busy:
            print(f'CPU n={len(busy)} median={median(busy):.1f}% max={max(busy):.1f}%')
