'use strict';

// Run with node forward_test.js path/to/academic.js
// Only the private planning functions run in this VM. The API and preview are in-memory fakes.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {createHash} from 'node:crypto';

if (process.argv.length !== 3) {
  console.error('Usage: node forward_test.js path/to/academic.js');
  process.exit(2);
}
const filename = process.argv[2];
const source = fs.readFileSync(filename, 'utf8');
const marker = 'return {render, showChange, dirty, busy};';
assert.equal(source.split(marker).length, 2, 'Expected one AcademicUI export to instrument in memory');
const exposed = source.replace(marker, 'return {forwardWeeks,forwardCenter};');
const {forwardWeeks, forwardCenter} = vm.runInNewContext(exposed + '\nAcademicUI', {}, {filename});
const report = {
  sha256: createHash('sha256').update(source).digest('hex'),
  node: process.version,
  sample: {},
  passed: [],
  failed: [],
  boundary: {valid: 0, noRoomToDelay: 0}
};
const time = m => String(Math.floor(m / 60)).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
const minutes = s => Number(s.slice(0, 2)) * 60 + Number(s.slice(3, 5));
const original = ['2096-09-03', '2096-09-10', '2096-09-17', '2096-09-24'].map(date =>
  Object.freeze({date, start: '09:00', end: '10:30', roomId: 'rm_a', courseId: 'test'}));
const center = forwardCenter(original);

// Return the windows in reverse order so choosing the first received row cannot pass.
function timeline(slot = center, thresholds = [540, 630, 840, 900]) {
  const d = minutes(slot.end) - minutes(slot.start);
  const conflicts = t => thresholds.map((limit, i) => t < limit ? i + 1 : null).filter(w => w !== null);
  const roomTimeline = [];
  for (let t = minutes(slot.start) - 180; t <= minutes(slot.start) + 180; t += 15) {
    if (t < 0 || t + d > 1439) continue;
    roomTimeline.unshift({start: time(t) + ':00', end: time(t + d) + ':00', conflictWeeks: conflicts(t)});
  }
  return {
    roomTimeline, today: '2096-09-03', localTime: '08:59:59.123456789', roomTooSmall: false,
    suitableRooms: 1, approvalRequired: true, weeks: 4, lastDate: '2096-09-24',
    conflictWeeks: conflicts(minutes(slot.start))
  };
}

async function check(name, task) {
  try {
    await task();
    report.passed.push(name);
  } catch (error) {
    report.failed.push({name, error: error.message});
  }
}

async function run() {
  await check('one query and one preview for four weeks', async () => {
    const calls = [];
    let previewRows;
    const rows = await forwardWeeks(original, center, async batch => {
      calls.push('preview ' + batch.length);
      previewRows = batch;
      return [];
    }, async (method, path, body) => {
      calls.push(method + ' ' + path + ' ' + body.slot.start);
      assert.deepEqual(structuredClone(body), {
        kind: 'CLASS', weeks: 4, slot: {...original[0], start: '12:00', end: '13:30'}
      });
      return timeline();
    });
    report.sample = {calls, starts: Array.from(rows, s => s.start)};
    assert.deepEqual(calls, ['POST /api/schedule/suggestions 12:00', 'preview 4']);
    assert.deepEqual(structuredClone(rows), ['09:00', '10:30', '14:00', '15:00'].map((start, i) =>
      ({...original[i], start, end: time(minutes(start) + 90)})));
    assert.deepEqual(previewRows, rows);
  });
  await check('all free weeks remain unchanged and still get previewed', async () => {
    let previews = 0;
    const rows = await forwardWeeks(original, center, () => {
      previews++;
      return [];
    }, async () => timeline(center, [0, 0, 0, 0]));
    assert.deepEqual(structuredClone(rows), original);
    assert.equal(previews, 1);
  });

  const invalid = {
    'missing window': p => p.roomTimeline.pop(),
    'duplicate window': p => p.roomTimeline.push(p.roomTimeline[0]),
    'wrong duration': p => { p.roomTimeline[0].end = '10:00'; },
    'nonzero seconds': p => { p.roomTimeline[0].start = '15:00:05'; },
    'wrong room': p => { p.roomTimeline[0].roomId = 'rm_b'; },
    'duplicate week': p => { p.roomTimeline[0].conflictWeeks = [2, 2]; },
    'week outside range': p => { p.roomTimeline[0].conflictWeeks = [0]; },
    'inconsistent center': p => { p.conflictWeeks = []; },
    'mismatched week count': p => { p.weeks = 3; },
    'mismatched last date': p => { p.lastDate = '2096-09-23'; },
    'bad school time': p => { p.localTime = 'bad'; },
    'invalid calendar day': p => { p.today = '2096-02-30'; },
    'first start reached': p => { p.localTime = '09:00'; },
    'first start elapsed': p => { p.localTime = '09:00:01'; },
    'first date elapsed': p => { p.today = '2096-09-04'; },
    'room too small': p => { p.roomTooSmall = true; },
    'no suitable room': p => { p.suitableRooms = 0; },
    'approval disabled': p => { p.approvalRequired = false; },
    'approval string false': p => { p.approvalRequired = 'false'; },
    'approval string true': p => { p.approvalRequired = 'true'; },
    'approval absent': p => { delete p.approvalRequired; },
    'approval null': p => { p.approvalRequired = null; },
    'approval numeric zero': p => { p.approvalRequired = 0; }
  };
  for (const [name, mutate] of Object.entries(invalid)) {
    await check(name, async () => {
      const p = timeline();
      mutate(p);
      let previews = 0;
      let problem;
      try {
        await forwardWeeks(original, center, () => {
          previews++;
          return [];
        }, async () => p);
      } catch (error) {
        problem = error;
      }
      assert.equal(previews, 0, 'Unexpected preview for ' + name);
      assert.ok(problem?.message, 'Missing rejection for ' + name);
      assert.notEqual(problem.name, 'TypeError');
      if (name.startsWith('first ')) assert.match(problem.message, /2096-09-03.*已开始/);
    });
  }

  await check('only blocked weeks are listed', async () => {
    let previews = 0;
    await assert.rejects(() => forwardWeeks(original, center, () => {
      previews++;
      return [{row: 2}, {row: 4}];
    }, async () => timeline(center, [540, 901, 840, 901])),
    e => e.message.includes('2096-09-10') && e.message.includes('2096-09-24') &&
      !e.message.includes('2096-09-03') && !e.message.includes('2096-09-17') &&
      Array.from(e.blocked).join(',') === '1,3');
    assert.equal(previews, 1);
  });
  await check('offer no manual edits when blocked snapshot changed', async () => {
    const blocked = async () => timeline(center, [540, 901, 840, 901]);
    await assert.rejects(() => forwardWeeks(original, center, () => [], blocked),
      e => !e.blocked && e.message.includes('空档已变化'));
    await assert.rejects(() => forwardWeeks(original, center, rows => {
      assert.equal(rows, original);
      throw new Error('HANDOFF_STALE');
    }, blocked), e => !e.blocked && e.message === 'HANDOFF_STALE');
  });
  await check('new conflict reported by preview', async () => {
    await assert.rejects(() => forwardWeeks(original, center, () => [{row: 3}], async () => timeline()),
      /2096-09-17/);
  });
  for (const [name, change] of Object.entries({
    'different start': {start: '09:01', end: '10:31'},
    'different room': {roomId: 'rm_b'},
    'different duration': {end: '10:31'},
    'non-weekly date': {date: '2096-09-18'}
  })) {
    await check(name, async () => {
      assert.equal(forwardCenter(original.map((s, i) => i === 2 ? {...s, ...change} : s)), null);
    });
  }

  await check('all start minutes for eight durations', async () => {
    for (const d of [1, 15, 89, 90, 120, 210, 600, 1200]) {
      for (let start = 0; start + d <= 1439; start++) {
        const rows = original.map(s => ({...s, start: time(start), end: time(start + d)}));
        const c = forwardCenter(rows);
        const legal = [];
        for (let t = start; t <= start + 360 && t + d < 1440; t += 15) legal.push(t);
        if (legal.length === 1) {
          assert.equal(c, null);
          report.boundary.noRoomToDelay++;
          continue;
        }
        const last = legal.at(-1);
        const mid = legal[Math.min(12, legal.length - 1)];
        assert.equal(c.start, time(mid));
        assert.equal(c.end, time(mid + d));
        const p = timeline(c, [start, start + 1, last, last]);
        p.today = '2096-09-02';
        const actual = await forwardWeeks(rows, c, () => [], async () => p);
        assert.deepEqual(Array.from(actual, s => s.start), [start, start + 15, last, last].map(time));
        assert.deepEqual(Array.from(actual, s => s.end), [start, start + 15, last, last].map(t => time(t + d)));
        report.boundary.valid++;
      }
    }
    assert.deepEqual(report.boundary, {valid: 9075, noRoomToDelay: 120});
  });
  console.log(JSON.stringify(report, null, 2));
  if (report.failed.length) process.exitCode = 1;
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
