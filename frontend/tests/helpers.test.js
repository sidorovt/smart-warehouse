import { test } from 'node:test';
import assert from 'node:assert/strict';
import { filterItems, chartRows, validSelection, percent, money, sourceName } from '../src/format.js';
import { request } from '../src/api.js';
const items = [
  {
    sku_id: 'A',
    name: 'Молоко',
    category: 'Еда',
    status: 'stockout_risk',
    recommended_qty: 10,
    excess_stock: false,
  },
  { sku_id: 'B', name: 'Чай', category: 'Еда', status: 'normal', recommended_qty: 0, excess_stock: true },
];
test('search and filters', () => {
  assert.equal(filterItems(items, 'МОЛ', 'order', 'Еда')[0].sku_id, 'A');
  assert.equal(filterItems(items, '', 'excess', '')[0].sku_id, 'B');
  assert.equal(filterItems(items, '', 'normal', 'Other').length, 0);
});
test('selection excludes nonorders and duplicates', () =>
  assert.deepEqual(validSelection(['A', 'B', 'A', 'C'], items), ['A']));
test('chart joins only at last historical point and preserves bounds', () => {
  const r = chartRows(
    [
      { date: '1', qty: 7 },
      { date: '2', qty: 9 },
    ],
    [{ date: '3', p10: 2, p50: 5, p90: 8 }],
    1,
  );
  assert.deepEqual(r, [
    { date: '2', actual: 9, predicted: 9 },
    { date: '3', predicted: 5, interval: [2, 8] },
  ]);
});
test('undefined WAPE and unknown currency not fabricated', () => {
  assert.equal(percent(null), '—');
  assert.ok(money(20, 'user_uploaded').endsWith('ден. ед.'));
});
test('M5 has explicit USD and declared source', () => {
  assert.ok(money(20, 'm5_hybrid').endsWith('USD'));
  assert.ok(sourceName('m5_hybrid').includes('M5'));
  assert.ok(money(20, 'synthetic_demo').endsWith('₽'));
});
test('API error detail and proxy path', async () => {
  await assert.rejects(
    request('/health', {}, async (path) => {
      assert.equal(path, '/api/v1/health');
      return { ok: false, status: 422, json: async () => ({ detail: 'Ошибка данных' }) };
    }),
    /Ошибка данных/,
  );
});
test('API network failure', async () => {
  await assert.rejects(
    request('/health', {}, async () => {
      throw new TypeError('network');
    }),
    /Backend недоступен/,
  );
});

import { weeklyRows, modelRows, modelName } from '../src/format.js';
test('weekly sums split history and forecast even within same week', () => {
  const r = weeklyRows(
    [
      { date: '2026-12-14', qty: 3 },
      { date: '2026-12-15', qty: 4 },
    ],
    [
      { date: '2026-12-16', p50: 2 },
      { date: '2026-12-17', p50: 5 },
      { date: '2026-12-21', p50: 8 },
    ],
    30,
  );
  assert.deepEqual(r, [
    { date: '2026-12-14', end: '2026-12-15', days: 2, actual: 7 },
    { date: '2026-12-16', end: '2026-12-17', days: 2, predicted: 7 },
    { date: '2026-12-21', end: '2026-12-21', days: 1, predicted: 8 },
  ]);
});
test('weekly aggregation respects history limit and empty data', () => {
  assert.equal(
    weeklyRows(
      [
        { date: '2026-12-14', qty: 3 },
        { date: '2026-12-15', qty: 4 },
      ],
      [],
      1,
    )[0].actual,
    4,
  );
  assert.deepEqual(weeklyRows([], [], 30), []);
});
test('model metrics remain distinct and missing metrics stay null', () => {
  const r = modelRows({
    test_wape: { seasonal_naive: 80, lightgbm_poisson: 70 },
    test_diagnostics: { lightgbm_poisson: { daily_wape: 70, sku_30d_wape: 24, bias_pct: 0 } },
  });
  assert.equal(r[0].total, null);
  assert.equal(r[1].total, 24);
  assert.equal(r[1].bias, 0);
  assert.equal(r[1].name, 'LightGBM Poisson');
  assert.equal(modelRows({}).length, 0);
  assert.equal(modelName('lightgbm_l1'), 'LightGBM L1');
});
