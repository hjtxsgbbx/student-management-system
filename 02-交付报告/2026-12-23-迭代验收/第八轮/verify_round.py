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
        seen=set()
        for audit in record["audit"]:
            for row in audit["records"]:
                if row['request_id']==new['id']:
                    check(row['retryOf']==old['id'], 'wrong receipt')
                    seen.add(audit['role'])
        check(seen=={'teacher','office'}, 'receipt visibility')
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
    check(read('JUnit.json')['distribution'] == digest and len(read('JUnit.json')['tests']) == 434, 'JUnit')
    h2 = read('cost/comparison.json')
    mysql = read('mysql-retry/verified.json')
    check(h2['jarSha256'] == mysql['jarSha256'] == read('launchers.json')['jarSHA256'] == digest, 'trial builds')
    check(h2['passed']==len(h2['attempts'])==5 and all(a['passed'] for a in h2['attempts']), 'H2')
    check(len({verify_route(a) for a in h2['attempts']})==5, 'H2 coverage')
    check(verify_route(mysql['attempt'])==('guided',True), 'MySQL')
    check([r[:3] for r in mysql['requests']] == [['APPROVED','2','1'],['REJECTED','2','1']], 'SQL history')
    check(mysql['meetings']==[[s['date'],s['start']+':00',s['end']+':00',s['roomId']]
                              for s in mysql['attempt']['savedRows']], 'SQL timetable')
    check(mysql['approvedAndRejected']==[a['id'] for a in reversed(mysql['attempt']['applications'])], 'join')
    paired=read('paired.json')
    initial=read('../第七轮/paired.json')
    check(paired.pop('jar')==digest and initial.pop('jar')==read('../第七轮/rebuild.json')['jarSha256'] and
          paired==initial, 'original schedule comparison')
    check(read('keyboard/keyboard.json')['jarSha256']==digest and
          read('keyboard/keyboard.json')['teacherReadback'], 'regular keyboard')
    check(read('clock/clock.json')['jar']==digest and read('clock/clock.json')['unchanged'], 'clock')
    verify_keys(digest)
    verify_multi(digest)
    joined = read('merge.json')
    check(joined['source']==read('rebuild.json')['commit'] and joined['files']==397, 'integration source')
    check(not joined['different'] and joined['byteIdentical']+len(joined['onlyLineEndings'])==397, 'checkout')
    check(joined['sourceSHA256']==read('rebuild.json')['sourceZipSha256'], 'source zip')
    check(joined['commits']==45 and joined['clean'] and joined['staticChecks'], 'integration')
    print('PASS', digest)


def verify_keys(digest):
    k=read('keys/keys8.json')
    check(k['jarSha256']==digest and k['passed'] and not k['errors'] and not k['issues'], 'keyboard')
    check(k['scriptSha256']==sha256((BASE/'keys8.py').read_bytes()).hexdigest(), 'keyboard script')
    check(len(k['steps'])==22 and k['humanAttempts']==0, 'steps')
    for step in k['steps']:
        check(step['viewport']==[320,820] and not step['horizontalOverflow'] and not step['issues'], step['shot'])
        check((BASE/'keys'/step['shot']).is_file(), step['shot'])
    blocked=k['steps'][12]
    check(blocked['expected']=='check' and blocked['active'].startswith('BUTTON'), 'focus after collision')
    for name in ['blockedRetry','blockedApproval']:
        check(k[name]['code']==409 and k[name]['error']=='SCHEDULE_CONFLICT', name)
    check(k['draftRestored'] and k['teacherReadback'] and k['linkReadback'] and k['existingIntact'], 'retry')
    check([s['start'] for s in k['saved']]==['10:30','07:30','10:30'], 'three saved lessons')
    check(all(not read('keyboard-failures/'+str(i)+'/keys8.json')['passed'] for i in range(1,4)), 'pilot history')


def verify_multi(digest):
    from itertools import product
    from multi8 import cases, choices, objective
    old, new=read('multi-before/cases.json'),read('multi/cases.json')
    check(read('multi/summary.json')['jarSha256']==digest, 'new JS')
    check(read('multi-before/summary.json')['jarSha256']==read('../第七轮/rebuild.json')['jarSha256'], 'old JS')
    check(len(old)==len(new)==392, 'sample size')
    total=feasible=shifts=older=newer=0
    flags=Counter()
    for c, before, after in zip(cases(),old,new,strict=True):
        check(c==before['case']==after['case'], c['name'])
        domain=choices(c)
        best=None
        count=0
        for starts in product(*domain):
            count+=1
            score=objective(c['starts'],starts)
            if best is None or score<best:
                best=score
        check(before['combinations']==count==after['combinations'], 'domain')
        total+=count
        expected=None if best is None else [best[0],best[1],list(best[2])]
        check(not after['problems'] and before['optimum']==after['optimum']==after['observed']==expected, c['name'])
        if best is None:
            check(before['observed'] is None and after['error'], 'infeasible')
            continue
        feasible+=1
        prev=before['observed']
        check(all(s in options for s, options in zip(prev[2],domain,strict=True)), 'old feasible')
        check(objective(c['starts'],prev[2])==(prev[0],prev[1],tuple(prev[2])), 'old objective')
        check(prev[0]==best[0], 'same total shift')
        older+=prev[1]
        newer+=best[1]
        shifts+=best[0]
        if prev[1]>best[1]:
            flags['switches']+=1
        elif prev[2]!=list(best[2]):
            flags['tie-only']+=1
    check((total,feasible,shifts,older,newer)==(674729,389,74760,533,492), 'enumerated totals')
    check(flags=={'switches':41,'tie-only':215}, 'pairs')
    tied=read('tied/tied.json')
    check(tied['jar']==digest and not tied['clockOverriddenInBrowser'], 'server')
    check(tied['original']==[540,540,450] and tied['submitted']['weeklyStarts']==[450]*3, 'three weeks')
    check(len(tied['readback'])==2 and all(r['status']=='APPROVED' and r['retryOf']==tied['submitted']['retryOf']
            for r in tied['readback']), 'both readbacks')
    check(tied['scheduled']==[['2027-01-'+day,'07:30','09:00','rm_a'] for day in ('12','19','26')], 'timetable')
    print('392 cases,', total, 'assignments,', older, 'to', newer, 'changes')


if __name__=='__main__':
    verify()
