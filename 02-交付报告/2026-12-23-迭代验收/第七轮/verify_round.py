"""Reconstruct the paired totals from recorded actions, response states and SQL observations.
Run on an extracted evidence directory. Use verify_delivery.py for the actual JAR and sources.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent


def read(name):
    return json.loads((BASE / name).read_text(encoding='utf8'))


def check(condition, label):
    if not condition:
        raise ValueError(label)


def verify_route(record):
    key = (record["mode"], record["lateBooking"])
    check(record["originalIntact"] and not record["pageErrors"], key)
    check(len(record["attendance"]) == 3 and len(record["savedRows"]) == 3, key)
    check([r["start"] for r in record["savedRows"]] ==
          ["10:30","07:30","07:30" if key[1] else "09:00"], key)
    check(all(len(set(s["memberIds"])) == 8 for s in record["attendance"]), key)
    if key[0] == "guided":
        old, new = record["applications"]
        check(old["id"] != new["id"] and record["rejectedHistoryIntact"] and
              (old["status"],new["status"]) == ("REJECTED","APPROVED"), key)
    counts = Counter()
    roles = {}
    for step in record["stages"]:
        phase = step["stage"]
        role = step["role"]
        if role == "fixture":
            continue
        check(step["passed"] and all(a["completed"] for a in step["actions"]), phase)
        roles[phase] = role
        counts["all"] += len(step["actions"])
        if phase not in {"teacher-readback","student-readback"}:
            counts[role] += len(step["actions"])
    for req in record["requests"]:
        if req["stage"] in roles:
            counts["traffic"] += 1
            if req["stage"] not in {"teacher-readback","student-readback"}:
                counts["toSave"] += 1
            check(req["status"] in (200,409), key)
            counts["conflicts"] += int(req["status"] == 409)
    check(counts["conflicts"] == int(key[1]), key)
    result = tuple(counts[k] for k in ("teacher","office","toSave","all","traffic"))
    expected = {("manual",False):(8,5,7,22,10), ("online",False):(10,3,7,22,10),
                ("manual",True):(11,8,11,28,14), ("online",True):(21,8,16,38,19),
                ("guided",True):(14,8,16,32,20)}
    check(result == expected[key], (key, result))
    print(key, *result)
    return key


def verify():
    digest = read('rebuild.json')['jarSha256']
    check(len(digest)==64 and not read('rebuild.json')['differences'], 'build')
    checks = [read(p) for p in sorted((BASE/'browser').glob('*.json'))]
    check(len(set(c['suite'] for c in checks)) == len(checks) == 23, 'browser suites')
    check(all(c['sha256'] == digest and c['returnCode']==0 and c['complete'] for c in checks), 'browser builds')
    check(Counter(t['state'] for c in checks for t in c['cases']) == {'passed':382}, 'browser cases')
    check(read('JUnit.json')['distribution'] == digest and len(read('JUnit.json')['tests']) == 433, 'JUnit')
    h2 = read('cost/comparison.json')
    mysql = read('mysql-retry/verified.json')
    check(h2['jarSha256'] == mysql['jarSha256'] == read('launchers.json')['jarSHA256'] == digest, 'trial builds')
    check(h2['passed']==len(h2['attempts'])==5 and all(a['passed'] for a in h2['attempts']), 'H2')
    check(len({verify_route(a) for a in h2['attempts']})==5, 'H2 coverage')
    check(verify_route(mysql['attempt'])==('guided',True), 'MySQL')
    check([r[:3] for r in mysql['requests']] == [['APPROVED','2','1'],['REJECTED','2','1']], 'SQL history')
    check(mysql['meetings']==[[s['date'],s['start']+':00',s['end']+':00',s['roomId']]
                              for s in mysql['attempt']['savedRows']], 'SQL timetable')
    summary=read('Timefold/result/summary.json')
    check(summary['jar']==read('paired.json')['jar']==digest, 'paired builds')
    check(sha256((BASE/'paired.json').read_bytes()).hexdigest()==summary['pairedSHA256'], 'input')
    for name in ('solver.log','cases.jsonl','input.tsv','output.tsv'):
        check(sha256((BASE/'Timefold/result'/name).read_bytes()).hexdigest()==summary['files'][name],name)
    check(summary['matchingBlockedWeeks']==60 and summary['identicalObjectives']==45 and
          summary['verifiedOptima']==60 and summary['assignmentsVerified']==253500, 'Timefold')
    print('PASS', digest)


if __name__=='__main__':
    verify()
