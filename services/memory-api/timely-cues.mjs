/**
 * Device-side time cues for the LOCAL 'timely-local.3' surface ("bring something up at the right time").
 * Pure, deterministic helpers; no I/O, no clock reads (the caller passes dates), no judgement:
 *   - resolveDateWords: turn a time phrase the USER said ("下周三", "5月12号", "明天") into a calendar date, relative to the
 *     day it was said. Mechanical parsing only; whether something is yearly is the caller's call (it knows the context).
 *   - occasionsBetween: which occasions fall in a window. Only NAMES and dates are returned ("母亲节"); what they might
 *     mean for this person is found by meaning (meaning-local.2), never assumed here (no "buy a gift" rule).
 * Dates are plain 'YYYY-MM-DD' strings in the user's own calendar day.
 */

const DATE = /^(\d{4})-(\d{2})-(\d{2})$/;
const DAY_MS = 86400000;

/** 'YYYY-MM-DD' -> UTC midnight ms, or null for a malformed or impossible date. */
export function dayNumber(text) {
  const m = typeof text === 'string' && DATE.exec(text);
  if (!m) return null;
  const ms = Date.UTC(+m[1], +m[2] - 1, +m[3]);
  return new Date(ms).toISOString().slice(0, 10) === text ? ms : null;
}
const iso = ms => new Date(ms).toISOString().slice(0, 10);
export const addDays = (text, n) => iso(dayNumber(text) + n * DAY_MS);
export const daysBetween = (from, to) => Math.round((dayNumber(to) - dayNumber(from)) / DAY_MS);
const weekdayMon0 = text => (new Date(dayNumber(text)).getUTCDay() + 6) % 7; // Monday = 0 ... Sunday = 6.

// ---- Chinese numerals (1-31) ----
const DIGIT = { 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9 };
function smallNumber(s) {
  if (/^\d{1,2}$/.test(s)) return Number(s);
  if (/^[一二两三四五六七八九]$/.test(s)) return DIGIT[s];
  let m = /^十([一二三四五六七八九])?$/.exec(s);
  if (m) return 10 + (m[1] ? DIGIT[m[1]] : 0);
  m = /^([二三])十([一二三四五六七八九])?$/.exec(s);
  if (m) return DIGIT[m[1]] * 10 + (m[2] ? DIGIT[m[2]] : 0);
  return null;
}
const WEEKDAY = { 一: 0, 二: 1, 三: 2, 四: 3, 五: 4, 六: 5, 日: 6, 天: 6 };
const NUM = '(\\d{1,2}|[一二两三四五六七八九十]{1,3})';

/**
 * The date a phrase points to, as understood on `saidOn`, or null when the phrase is not one we can read mechanically.
 * Supported: 今天/明天/后天/大后天; [这|本|下|下下]周X / 星期X / 礼拜X (weeks start on Monday; a bare "周三" is the next
 * Wednesday from that day, today included); [这|下]周末 (its Saturday); [N月]N日/号 (a bare day: this month if not yet
 * past, else next month if it has that day, never further; a month-day: this year if not yet past, else next year). Nothing else (no lunar dates, no
 * "过几天", no holidays: those are left to the conversation layer).
 */
export function resolveDateWords(words, saidOn) {
  if (typeof words !== 'string' || dayNumber(saidOn) === null) return null;
  const w = words.trim();
  const rel = { 今天: 0, 今日: 0, 明天: 1, 明日: 1, 后天: 2, 大后天: 3 }[w];
  if (rel !== undefined) return addDays(saidOn, rel);
  const today = weekdayMon0(saidOn), monday = addDays(saidOn, -today);
  let m = /^(这|本|下下|下)?(?:周|星期|礼拜)([一二三四五六日天])$/.exec(w);
  if (m) {
    const target = WEEKDAY[m[2]];
    if (!m[1]) return addDays(saidOn, (target - today + 7) % 7);
    const weeks = { 这: 0, 本: 0, 下: 1, 下下: 2 }[m[1]];
    return addDays(monday, weeks * 7 + target);
  }
  m = /^(这|本|下)?周末$/.exec(w);
  if (m) return addDays(monday, (m[1] === '下' ? 7 : 0) + 5);
  m = new RegExp(`^(?:${NUM}月)?${NUM}[日号]$`).exec(w);
  if (m) {
    const day = smallNumber(m[2]), [y, mo] = saidOn.split('-').map(Number);
    if (m[1] !== undefined) {
      const month = smallNumber(m[1]);
      if (!month || month > 12 || !day) return null;
      for (const year of [y, y + 1]) {
        const text = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
        if (dayNumber(text) !== null && text >= saidOn) return text; // (2月29日: the next year that has it, within one year.)
      }
      return null;
    }
    if (!day) return null;
    for (const [year, month] of [[y, mo], mo === 12 ? [y + 1, 1] : [y, mo + 1]]) {
      const text = `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
      if (dayNumber(text) !== null && text >= saidOn) return text; // This month, else next month; never further.
    }
    return null;
  }
  return null;
}

// ---- Occasions ----
// Fixed Gregorian days.
const FIXED = [['元旦', 1, 1], ['情人节', 2, 14], ['妇女节', 3, 8], ['劳动节', 5, 1], ['儿童节', 6, 1], ['教师节', 9, 10],
  ['国庆节', 10, 1], ['平安夜', 12, 24], ['圣诞节', 12, 25]];
// Nth weekday of a month (weekday Monday=0 ... Sunday=6).
const NTH = [['母亲节', 5, 6, 2], ['父亲节', 6, 6, 3]];
// Lunar festivals: Gregorian dates checked on 2026-11-17 against published tables (usemooncal.com 2026/2028/2029, lingoace
// 2026, studycli 2030, nongli114 / printcalendarx 2027). 除夕 is the day before 春节. Years outside this table: unknown.
export const LUNAR_YEARS = Object.freeze([2026, 2030]);
const LUNAR = {
  春节: ['2026-02-17', '2027-02-06', '2028-01-26', '2029-02-13', '2030-02-03'],
  元宵节: ['2026-03-03', '2027-02-20', '2028-02-09', '2029-02-27', '2030-02-17'],
  端午节: ['2026-06-19', '2027-06-09', '2028-05-28', '2029-06-16', '2030-06-05'],
  七夕: ['2026-08-19', '2027-08-08', '2028-08-26', '2029-08-16', '2030-08-05'],
  中秋节: ['2026-09-25', '2027-09-15', '2028-10-03', '2029-09-22', '2030-09-12'],
};
function occasionsOfYear(year) {
  const out = FIXED.map(([name, mo, d]) => [name, `${year}-${String(mo).padStart(2, '0')}-${String(d).padStart(2, '0')}`]);
  for (const [name, mo, weekday, n] of NTH) {
    const first = `${year}-${String(mo).padStart(2, '0')}-01`;
    out.push([name, addDays(first, (weekday - weekdayMon0(first) + 7) % 7 + (n - 1) * 7)]);
  }
  if (year >= LUNAR_YEARS[0] && year <= LUNAR_YEARS[1]) {
    for (const [name, dates] of Object.entries(LUNAR)) out.push([name, dates[year - LUNAR_YEARS[0]]]);
    out.push(['除夕', addDays(LUNAR.春节[year - LUNAR_YEARS[0]], -1)]);
  }
  return out;
}

/**
 * Occasions on days [from, from+days], sorted by date then name: [{ name, on, days_away }], plus `lunar_known`:
 * false when part of the window lies outside the lunar table (lunar festivals there are then simply missing).
 */
export function occasionsBetween(from, days) {
  if (dayNumber(from) === null || !Number.isSafeInteger(days) || days < 0 || days > 366) throw new TypeError('OCCASION_WINDOW_INVALID');
  const to = addDays(from, days), y0 = +from.slice(0, 4), y1 = +to.slice(0, 4);
  const found = [];
  for (let y = y0; y <= y1; y++) {
    for (const [name, on] of occasionsOfYear(y)) if (on >= from && on <= to) found.push({ name, on, days_away: daysBetween(from, on) });
  }
  found.sort((a, b) => (a.on < b.on ? -1 : a.on > b.on ? 1 : a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  return Object.freeze({ occasions: Object.freeze(found.map(Object.freeze)), lunar_known: y0 >= LUNAR_YEARS[0] && y1 <= LUNAR_YEARS[1] });
}
