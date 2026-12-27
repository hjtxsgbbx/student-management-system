/* Choose one start per week from SlotFinder's original-room timeline. */
window.WeeklyPlanner = (() => {
  const RADIUS = 180, STEP = 15;

  function minute(text) {
    if (typeof text !== 'string' || !/^(?:[01]\d|2[0-3]):[0-5]\d(?::00(?:\.0{1,9})?)?$/.test(text)) return NaN;
    return Number(text.slice(0, 2)) * 60 + Number(text.slice(3, 5));
  }

  function validRange(date, weeks, lastDate) {
    if (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return false;
    const day = new Date(date + 'T00:00:00Z');
    if (!Number.isFinite(day.getTime()) || day.toISOString().slice(0, 10) !== date) return false;
    day.setUTCDate(day.getUTCDate() + (weeks - 1) * 7);
    return day.toISOString().slice(0, 10) === lastDate;
  }

  function validConflicts(list, weeks) {
    return Array.isArray(list) && list.length <= weeks && new Set(list).size === list.length
      && list.every(w => Number.isInteger(w) && w >= 1 && w <= weeks);
  }

  function eligible(plan, date, start) {
    return !plan.approvalRequired || date > plan.today ||
      (date === plan.today && start.slice(0, 5) > plan.localTime?.slice(0, 5));
  }

  function timeline(plan, original) {
    const {weeks, lastDate, conflictWeeks, roomTimeline, suitableRooms} = plan;
    const {date, roomId, courseId} = original;
    if (!Number.isInteger(weeks) || weeks < 1 || weeks > 52 || !validRange(date, weeks, lastDate)
        || typeof roomId !== 'string' || !roomId.trim() || typeof courseId !== 'string' || !courseId.trim()
        || plan.roomTooSmall !== false || !Number.isInteger(suitableRooms) || suitableRooms < 1
        || !validConflicts(conflictWeeks, weeks) || !Array.isArray(roomTimeline)) return null;

    const start = minute(original.start), end = minute(original.end);
    if (!(end > start)) return null;
    // An elapsed first start can require adjustment even in an empty room.
    if (!conflictWeeks.length && eligible(plan, date, original.start)) return null;
    // Require every legal start exactly once, even at the edges of the day.
    const offsets = new Set();
    for (let t = -RADIUS; t <= RADIUS; t += STEP) {
      if (start + t >= 0 && end + t < 1440) offsets.add(t);
    }
    if (roomTimeline.length !== offsets.size) return null;
    const windows = [];
    for (const row of roomTimeline) {
      const shiftMinutes = minute(row?.start) - start;
      if (!offsets.delete(shiftMinutes) || minute(row.end) !== end + shiftMinutes
          || !validConflicts(row.conflictWeeks, weeks)) return null;
      const conflicts = new Set(row.conflictWeeks);
      if (!shiftMinutes && (conflicts.size !== conflictWeeks.length || conflictWeeks.some(w => !conflicts.has(w)))) {
        return null;
      }
      const slot = {start:row.start.slice(0, 5), end:row.end.slice(0, 5), shiftMinutes};
      windows.push({slot, conflicts, distance:Math.abs(shiftMinutes)});
    }
    return windows.sort((a, b) => a.distance - b.distance || b.slot.shiftMinutes - a.slot.shiftMinutes);
  }

  // A fixed prefix adds the same costs to every suffix except for the first
  // transition. Ties keep the later start in the earliest differing week.
  function bestSuffix(paths, previous) {
    let next = null, switches = 0;
    for (const path of paths) {
      const cost = path.switches + (previous && previous.start !== path.slot.start ? 1 : 0);
      if (!next || cost < switches || (cost === switches && (path.moved < next.moved ||
          (path.moved === next.moved && path.totalShift < next.totalShift)))) {
        next = path;
        switches = cost;
      }
    }
    return {next, switches};
  }

  function available(plan, original) {
    if (!plan || !original) return null;
    const windows = timeline(plan, original);
    if (!windows) return null;

    const options = [];
    for (let week = 1; week <= plan.weeks; week++) {
      const free = windows.filter(w => !w.conflicts.has(week) &&
        (week > 1 || eligible(plan, original.date, w.slot.start)));
      options.push(free);
    }
    // Older responses have only a grid. A supplement may fill an empty week,
    // never replace a grid start or alter the room, day, radius or duration.
    const fallback = plan.minuteFallback === undefined ? [] : plan.minuteFallback;
    if (!Array.isArray(fallback) || fallback.length > 2 * plan.weeks) return null;
    for (const row of fallback) {
      const week = row?.week;
      if (!Number.isInteger(week) || week < 1 || week > plan.weeks) return null;
      const shiftMinutes = minute(row.start) - minute(original.start);
      const distance = Math.abs(shiftMinutes);
      if (!Number.isFinite(distance) || distance > RADIUS || shiftMinutes % STEP === 0 ||
          minute(row.end) !== minute(original.end) + shiftMinutes ||
          (week === 1 && !eligible(plan, original.date, row.start))) return null;
      const free = options[week - 1];
      if (free.length && (free.length !== 1 || free[0].slot.shiftMinutes !== -shiftMinutes)) return null;
      const slot = {start:row.start.slice(0, 5), end:row.end.slice(0, 5), shiftMinutes};
      free.push({slot, distance});
      free.sort((a, b) => b.slot.shiftMinutes - a.slot.shiftMinutes);
    }
    const blockedWeeks = options.flatMap((free, i) => free.length ? [] : [i + 1]);
    return {blockedWeeks, options};
  }

  function choose(options, nearestOnly) {
    let paths = [];
    for (let i = options.length - 1; i >= 0; i--) {
      const week = options[i];
      // Keeping only nearest starts fixes free weeks, peak shift and total
      // shift. The opt-in comparison considers all starts (at most 25).
      const candidates = nearestOnly ? week.filter(w => w.distance === week[0].distance)
        : [...week].sort((a, b) => b.slot.shiftMinutes - a.slot.shiftMinutes);
      paths = candidates.map(({slot, distance}) => {
        const {next, switches} = bestSuffix(paths, slot);
        return {slot, next, switches, moved:(distance ? 1 : 0) + (next?.moved ?? 0),
          totalShift:distance + (next?.totalShift ?? 0)};
      });
    }
    const {next, switches} = bestSuffix(paths);
    const slots = [];
    for (let path = next; path; path = path.next) slots.push({...path.slot});
    return {slots, maxShift:Math.max(...slots.map(slot => Math.abs(slot.shiftMinutes))),
      totalShift:next.totalShift, switches, blockedWeeks:[]};
  }

  function solve(plan, original) {
    const grid = available(plan, original);
    if (!grid) return null;
    return grid.blockedWeeks.length ? {blockedWeeks:grid.blockedWeeks} : choose(grid.options, true);
  }

  function alternative(plan, original) {
    const grid = available(plan, original);
    if (!grid || grid.blockedWeeks.length) return null;
    const nearest = choose(grid.options, true);
    if (!nearest.switches) return null;
    const stable = choose(grid.options, false);
    return stable.switches < nearest.switches ? stable : null;
  }

  return {solve, alternative};
})();
