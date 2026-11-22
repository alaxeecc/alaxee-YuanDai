import { test } from 'node:test';
import assert from 'node:assert/strict';
import { resolveDateWords, occasionsBetween, daysBetween, addDays, dayNumber } from './timely-cues.mjs';

// Pure device-side helpers: no database, no network, no clock (every date is passed in).
test('TC01 relative days and weekdays, read from the day the words were said (weeks start on Monday)', () => {
  const thu = '2026-11-19'; // A Thursday.
  assert.deepEqual(['今天', '明天', '后天', '大后天'].map(w => resolveDateWords(w, thu)), ['2026-11-19', '2026-11-20', '2026-11-21', '2026-11-22']);
  assert.equal(resolveDateWords('周三', thu), '2026-11-25'); // Bare weekday: the next one.
  assert.equal(resolveDateWords('周四', thu), '2026-11-19'); // ...today included.
  assert.equal(resolveDateWords('这周三', thu), '2026-11-18'); // This week's Wednesday (already past: still that day).
  assert.equal(resolveDateWords('下周三', thu), '2026-11-25');
  assert.equal(resolveDateWords('下星期一', thu), '2026-11-23');
  assert.equal(resolveDateWords('下下礼拜天', thu), '2026-12-06');
  assert.equal(resolveDateWords('周末', thu), '2026-11-21');
  assert.equal(resolveDateWords('下周末', thu), '2026-11-28');
  assert.equal(resolveDateWords(' 明天 ', thu), '2026-11-20');
});

test('TC02 month and day: the next one from that day; Chinese numerals; impossible dates refused', () => {
  const said = '2026-11-19';
  assert.equal(resolveDateWords('5月12号', said), '2027-05-12');
  assert.equal(resolveDateWords('十二月二十五日', said), '2026-12-25');
  assert.equal(resolveDateWords('11月19日', said), '2026-11-19');
  assert.equal(resolveDateWords('三十号', said), '2026-11-30');
  assert.equal(resolveDateWords('5号', said), '2026-12-05');
  assert.equal(resolveDateWords('31号', '2026-11-19'), '2026-12-31');
  assert.equal(resolveDateWords('31号', '2026-04-19'), '2026-05-31'); // April has no 31st: next month.
  assert.equal(resolveDateWords('30号', '2027-01-31'), null); // Neither this month nor next has it: not guessed further.
  assert.equal(resolveDateWords('2月29日', '2026-11-19'), null); // 2027 is not a leap year.
  assert.equal(resolveDateWords('2月29日', '2027-11-19'), '2028-02-29');
  for (const w of ['13月1日', '0号', '过几天', '春节', '下个月', '周八', '', '明天下午', 'tomorrow']) assert.equal(resolveDateWords(w, said), null, w);
  assert.equal(resolveDateWords('明天', '2026-02-30'), null);
  assert.equal(resolveDateWords(42, said), null);
});

test('TC03 occasions: names and dates only, in order; lunar festivals from the checked table, unknown outside it', () => {
  const { occasions, lunar_known } = occasionsBetween('2026-11-17', 120);
  assert.equal(lunar_known, true);
  assert.deepEqual(occasions.map(o => o.name), ['平安夜', '圣诞节', '元旦', '除夕', '春节', '情人节', '元宵节', '妇女节']);
  assert.deepEqual(occasions.find(o => o.name === '春节'), { name: '春节', on: '2027-02-06', days_away: 81 });
  assert.equal(Object.isFrozen(occasions[0]), true);
  const may = occasionsBetween('2027-05-01', 45).occasions.map(o => o.name + o.on);
  assert.deepEqual(may, ['劳动节2027-05-01', '母亲节2027-05-09', '儿童节2027-06-01', '端午节2027-06-09']);
  assert.equal(occasionsBetween('2028-06-01', 30).occasions.find(o => o.name === '父亲节').on, '2028-06-18');
  assert.deepEqual(occasionsBetween('2026-09-20', 11).occasions.map(o => o.name), ['中秋节', '国庆节']);
  const late = occasionsBetween('2030-12-20', 60);
  assert.equal(late.lunar_known, false); assert.equal(late.occasions.some(o => o.name === '春节'), false);
  assert.deepEqual(occasionsBetween('2026-11-17', 0).occasions, []);
  for (const bad of [['2026-11-17', -1], ['2026-11-17', 400], ['2026-13-01', 3], ['2026-11-17', 1.5]]) assert.throws(() => occasionsBetween(...bad), /OCCASION_WINDOW_INVALID/);
});

test('TC04 date arithmetic is calendar-exact', () => {
  assert.equal(daysBetween('2026-12-31', '2027-01-01'), 1);
  assert.equal(addDays('2028-02-28', 1), '2028-02-29');
  assert.equal(dayNumber('2026-02-29'), null);
});
