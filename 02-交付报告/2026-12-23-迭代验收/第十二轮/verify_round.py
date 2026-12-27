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
    expected = {("manual",False):(8,5,7,22,10), ("online",False):(10,3,8,22,11),
                ("manual",True):(11,8,11,28,14), ("online",True):(21,8,18,38,21),
                ("guided",True):(14,8,18,32,22)}
    check(result == expected[key], (key, result))
    clocks = [r for r in record['requests'] if r['path']=='/api/schedule/clock']
    check(len(clocks)==(0 if key[0]=='manual' else 1+int(key[1])) and
          all(r['method']=='GET' and r['status']==200 for r in clocks), 'clock queries')
    print(key, *result)
    return key


def verify():
    digest = read('rebuild.json')['jarSha256']
    check(len(digest)==64 and not read('rebuild.json')['differences'], 'build')
    checks = [read(p) for p in sorted((BASE/'browser').glob('*.json'))]
    original=BASE/'first-run'
    check({p.stem for p in original.glob('*.json')}=={'board_studio_ui_test'},'first pass modules')
    initial=read('first-run/board_studio_ui_test.json')
    check(initial['sha256']==digest and initial['returnCode']!=0 and not initial['complete']
          and initial['suite']=='board_studio_ui_test' and len(initial['cases'])==63, 'initial result')
    check([initial['suite']+'::'+x['case'] for x in initial['cases'] if x['state']!='passed']==['board_studio_ui_test::test_status_definitions_keep_empty_separate_from_ready[missing-1-3 / 10]', 'board_studio_ui_test::test_combined_course_status_search_updates_all_visible_metrics', 'board_studio_ui_test::test_malformed_percent_query_does_not_break_board'], 'initial failures')
    check(Counter(x['state'] for x in initial['cases'])=={'passed':60,'failure':3}, 'initial states')
    check(read('browser/board_studio_ui_test.json')['suite']==initial['suite'], 'rerun module')
    for suite in checks:
        ids={r['case'] for r in suite['cases']}
        check(len(ids)==len(suite['cases']), 'unique cases')
        if suite['suite']==initial['suite']:
            check(ids=={r['case'] for r in initial['cases']},'full rerun')
    check(len(set(c['suite'] for c in checks)) == len(checks) == 23, 'browser suites')
    check(all(c['sha256'] == digest and c['returnCode']==0 and c['complete'] for c in checks), 'browser builds')
    check(Counter(t['state'] for c in checks for t in c['cases']) == {'passed':385}, 'browser cases')
    check(read('JUnit.json')['distribution'] == digest and len(read('JUnit.json')['tests']) == 435, 'JUnit')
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
    check(read('simclock/clock.json')['jar']==digest and read('simclock/clock.json')['unchanged'], 'clock')
    early = read('../第十一轮/keys-first/keys9.json')
    check(early['jarSha256']==read('../第十一轮/rebuild.json')['jarSha256'] and not early['passed'] and not early['issues'] and
          early['errors']==[['/api/teacher/gradebook','net::ERR_ABORTED']], 'retained failed attempt')
    service = read('server/server.json')
    check(service['jar']==digest and service['timetableUnchanged'] and
          not service['clockOverriddenInBrowser'], 'service clock')
    check('no-store' in service['cacheControl'].lower() and service['clock']['today']==service['day']
          and service['clock']['localTime'], 'fresh clock')
    yesterday, current, tomorrow = service['samples']
    check([x['dayOffset'] for x in service['samples']]==[-1,0,1], 'service dates')
    for record in (yesterday,current):
        check(record['status']==409 and record['response']['error']=='APPLICATION_CHANGED'
              and record['ledger']==service['before'], 'rejected expired start')
    check(tomorrow['status']==200 and tomorrow['ledger']=={**service['before'],tomorrow['response']['id']:'OFFICE'}
          and '00:00' in tomorrow['choices'], 'future approval')
    verify_keys(digest)
    verify_real(digest)
    check(read('rebuild.json')['rebuildSha256']==digest, 'clean build')
    packs=read('repeated.json')
    check(packs['sameArchive'] and packs['sameAsTested'] and packs['tested']==digest, 'two clean path builds')
    check(packs['source']==read('rebuild.json')['commit'] and
          packs['zipSHA256']==read('rebuild.json')['sourceZipSha256'], 'tested source')
    check(read('simclock/clock.json')['observedText'][2].find('2027-01-12')>=0, 'today at first week')
    check(len(packs['results'])==2 and all(r['sha256']==digest and r['entries']==564
          and not r['differentFromTested'] for r in packs['results']), 'rebuilds')
    tf=read('../第十轮/Timefold/result/summary.json')
    check(tf['trials']==tf['verified']==392 and tf['legal']==674729 and tf['totalShift']==74760
          and tf['totalSwitches']==492 and not tf['discrepancies'], 'external comparison')
    check(tf['sourceSHA256']==sha256((BASE/'multi/cases.json').read_bytes()).hexdigest(), 'compared cases')
    check(all(sha256((BASE.parent/'第十轮/Timefold/result'/f).read_bytes()).hexdigest()==v for f,v in tf['files'].items()),
          'solver files')
    verify_extended(digest)
    import subprocess,sys
    for script, *args in [('today.py',), ('slider.py',), ('../第十一轮/long/verify_long11.py',),
                          ('clock/verify_clock.py',), ('navigation/verify.py',), ('stories/trace.py',), ('student/verify.py',), ('catalog/verify.py',),
                          ('grades/verify.py',), ('fet/verify.py',),
                          ('property/property11.py','--verify',str(BASE/'property/run')),
                          ('comparison/verify_manual11.py',)]:
        subprocess.run([sys.executable, '-B', '-X', 'utf8', str(BASE/script), *args], check=True)
    tied=read('tied/tied.json')
    check(tied['jar']==digest and tied['submitted']['weeklyStarts']==[450]*3, 'same hour')
    check(len(tied['readback'])==2 and all(r['status']=='APPROVED' and r['retryOf']==tied['submitted']['retryOf']
          for r in tied['readback']), 'both readbacks')
    check(tied['scheduled']==[['2027-01-'+day,'07:30','09:00','rm_a'] for day in ('12','19','26')], 'timetable')
    joined = read('merge.json')
    check(joined['source']==read('rebuild.json')['commit'] and joined['files']==397, 'integration source')
    check(not joined['different'] and joined['byteIdentical']+len(joined['onlyLineEndings'])==397, 'checkout')
    check(joined['sourceSHA256']==read('rebuild.json')['sourceZipSha256'], 'source zip')
    check(joined['commits']==54 and joined['clean'] and joined['staticChecks'], 'integration')
    print('PASS', digest)


def verify_keys(digest):
    k=read('keys/keys9.json')
    check(k['jarSha256']==digest and k['passed'] and not k['errors'] and not k['issues'], 'keyboard')
    check(k['scriptSha256']==sha256((BASE/'keys9.py').read_bytes()).hexdigest(), 'keyboard script')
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
    old=read('../第九轮/keys-before/keys9.json')
    check(not old['passed'] and old['jarSha256']==read('../第八轮/rebuild.json')['jarSha256'], 'old controls')
    check(old['scriptSha256']==k['scriptSha256'], 'same measurement script')
    for record, failures in [(old,15),(k,0)]:
        controls=[control for step in record['steps'] for control in step['targets'].values() if control['interactive']]
        check(len(controls)==record['measuredTargetInstances']==71, 'measured instances')
        small=[c for c in controls if min(c['width'], c['height'])<24]
        check(len(small)==failures, 'target size')
        if failures:
            check({item['text'].strip() for item in small}=={'查看全部申请','查看原申请'}, 'small links')
        else:
            links=[item for item in controls if item['text'].strip() in {'查看全部申请','查看原申请'}]
            check(len(links)==15 and all(item['height']>=44 for item in links), 'link height')
        for index in [9,13]:
            step=record['steps'][index]
            if not failures:
                check(any(a.get('role')=='status' and a.get('live')=='polite' and
                      '课表或授课范围' in a.get('text','') for a in step['ax']), 'calendar status')
            group=step['targets']
            check(all((group[item]['toastOverlapPx2']>0)==bool(failures) for item in ['memo','submit','cancel']),
                  'toast collision')
    print('71 controls per path, 15 undersized to 0, alerts clear of preview actions')


def verify_real(digest):
    from itertools import product
    from multi10 import objective, prefer
    old=read('../第九轮/real-before/real9.json')
    new=read('real/real9.json')
    check(old['jarSha256']==read('../第八轮/rebuild.json')['jarSha256'] and not old['passed'], 'old warnings')
    check(old['scriptSha256']==new['scriptSha256']==sha256((BASE/'real9.py').read_bytes()).hexdigest(), 'cases script')
    check(new['passed'] and new['jarSha256']==digest and not new['pageErrors'], 'HTTP run')
    check(len(old['cases'])==len(new['cases'])==4, 'four examples')
    total=0
    failed=[]
    for before, row in zip(old['cases'],new['cases'],strict=True):
        check(all(before[k]==row[k] for k in ['name','dates','minutes','starts','occupied','failedWeek']), 'input')
        check(row['before']==row['afterPreview'] and row['unchanged'] and not row['issues'], 'no partial writes')
        week=row['failedWeek']
        if week:
            day=row['dates'][week-1]
            check(day not in before['message'] and day in row['message'] and ('第 '+str(week)+' 周') in row['message'],
                  'date and week')
            check('newId' not in row and row['enumeration']['optimum'] is None, 'blocked')
            failed.append(day)
            continue
        count=0
        best=None
        for candidate in product(*row['enumeration']['domain']):
            score=objective(row['starts'],candidate)
            if prefer(score,best):
                best=score
            count+=1
        check(row['enumeration']['combinations']==count and tuple(row['submitted']['weeklyStarts'])==best[2], 'schedule')
        total+=count
        check(row['readback']['teacher']==row['readback']['student'] and len(row['readback']['student'])==4, 'timetable')
        for i,lesson in enumerate(row['readback']['student']):
            hr,minute=divmod(best[2][i],60)
            check(lesson['start']==f'{hr:02d}:{minute:02d}' and lesson['date']==row['dates'][i], 'actual start')
        check(all(row['receipts'][role]['retryOf']==row['parent'] and row['receipts'][role]['status']=='APPROVED'
                  for role in ('teacher','admin')), 'linked receipt')
    check(failed==['2027-01-13','2027-01-28'] and total==7632, 'four cases')
    print('4 HTTP cases, 7632 combinations, blocked dates', *failed)


def verify_extended(digest):
    previous = read('../第十轮/rebuild.json')['jarSha256']
    last = read('../第十一轮/rebuild.json')['jarSha256']
    check(read('clock/baseline/results.json')['jar']==last and
          all(read('clock/'+k+'/results.json')['jar']==digest for k in ('candidate','resubmit')), 'frozen clocks')
    long = read('../第十一轮/long/paired.json')
    check(long['environment']['rounds']==5 and long['r10']['jarSha256']==previous
          and long['r11']['jarSha256']==last, 'long-term builds')
    check([long[k]['allSix']['suggestions'] for k in ('r10','r11')]==[1170,100], 'six paired tasks')
    prop = read('property/run/summary.json')['versions']
    check(prop['old']['jarSha256']==previous and prop['new']['jarSha256']==digest, 'property builds')
    check(read('comparison/manual.json')['jarSha256']==digest, 'four-week comparison')
    check((BASE/'multi/cases.json').read_bytes()==(BASE.parent/'第十轮/multi/cases.json').read_bytes(),
          '392 full output rows against the Timefold comparison')
    for name, script, asset in [('initial','initial10.py','weekly-planner.js'), ('summary','multi10.py','academic.js')]:
        data = read('multi/'+name+'.json')
        prior = read('../第十轮/multi/'+name+'.json')
        check(data.pop('jarSha256')==digest and prior.pop('jarSha256')==previous, name+' builds')
        key = 'weeklyPlannerSha256' if name=='initial' else 'academicJsSha256'
        actual = data.pop(key)
        prior.pop(key)
        assets = (BASE/'contents.sha256').read_text('utf8').splitlines()
        check(actual+'  BOOT-INF/classes/static/'+asset in assets, name+' asset')
        check(data['scriptSha256']==sha256((BASE/script).read_bytes()).hexdigest(), name+' script')
        check(data==prior, name+' unchanged answers and cases')

    manual=read('manual/manual.json')
    check(manual['passed'] and manual['jarSha256']==digest and not manual['pageErrors'] and not manual['humanAttempts'], 'manual')
    check(manual['scriptSha256']==sha256((BASE/'manual10.py').read_bytes()).hexdigest(), 'manual script')
    check(manual['unchangedBeforeApproval'] and manual['before'][manual['parent']]=='REJECTED', 'no early writes')
    check(manual['after']=={**manual['before'],manual['child']:'APPROVED'}, 'linked approval')
    check(manual['submitted']['weeklyStarts']==[540,630,840,900] and manual['submitted']['retryOf']==manual['parent'], 'manual times')
    rows=manual['readback']['teacher']
    check(rows==manual['readback']['student'] and len(rows)==4, 'four classes')
    check([(s['start'],s['end']) for s in rows]==[('09:00','10:30'),('10:30','12:00'),('14:00','15:30'),('15:00','16:30')], 'times')
    check(all((BASE/'manual'/(s+'.png')).is_file() for s in manual['stages']), 'evidence')
    check('不能跨日' in manual['stages']['overnight'] and '仍有冲突' in manual['stages']['clash'], 'validation')
    clock=read('simclock/clock.json')
    check(clock['clockOverriddenInBrowser'] and clock['capacityOverride'] and clock['requestsBefore']==clock['requestsAfter'], 'clock')
    both,expired,small=clock['observedText'][-3:]
    check('2027-01-12' in both and '2027-01-19' in both and '仍有冲突' in both, 'collision')
    check('首周时段已开始' in expired and '容量不足' in small and '手动调整' not in small, 'blocking')
    print('PASS previous timing baseline, current manual recheck, service readback and clocks')


if __name__=='__main__':
    verify()
