export const statuses = { stockout_risk: 'Риск дефицита', replenish: 'Пополнение', normal: 'Без пополнения' };
export const modelName = (name) =>
  ({
    lightgbm: 'LightGBM',
    seasonal_naive: 'Сезонный наивный',
    weekday_mean_56: 'Среднее по дням недели',
    lightgbm_poisson: 'LightGBM Poisson',
    lightgbm_l1: 'LightGBM L1',
  })[name] ||
  name ||
  '—';
export const number = (v, digits = 0) =>
  v == null || !Number.isFinite(Number(v))
    ? '—'
    : new Intl.NumberFormat('ru-RU', { maximumFractionDigits: digits }).format(Number(v));
export const percent = (v) => (v == null ? '—' : `${number(v, 2)}%`);
export const money = (v, source) =>
  v == null
    ? '—'
    : `${number(v, 2)}${source === 'synthetic_demo' ? ' ₽' : source === 'm5_hybrid' ? ' USD' : ' ден. ед.'}`;
export const date = (v) => (!v ? '—' : String(v).slice(0, 10).split('-').reverse().join('.'));
export const sourceName = (v) =>
  v === 'synthetic_demo'
    ? 'Синтетические демоданные'
    : v === 'm5_hybrid'
      ? 'M5 · гибридный набор (заявлено)'
      : v === 'user_uploaded'
        ? 'Загруженные данные'
        : 'Нет данных';
export function filterItems(items, query, filter, category) {
  const q = query.trim().toLocaleLowerCase('ru');
  return items.filter(
    (x) =>
      (!q ||
        [x.sku_id, x.name, x.category, x.supplier_id].some((v) =>
          String(v ?? '')
            .toLocaleLowerCase('ru')
            .includes(q),
        )) &&
      (!category || x.category === category) &&
      (filter === 'all' ||
        (filter === 'excess'
          ? x.excess_stock
          : filter === 'order'
            ? x.recommended_qty > 0
            : x.status === filter)),
  );
}
export function chartRows(history, forecast, days) {
  const h = history.slice(-days).map((x) => ({ date: x.date, actual: x.qty }));
  const f = forecast.map((x) => ({ date: x.date, predicted: x.p50, interval: [x.p10, x.p90] }));
  if (h.length && f.length) h[h.length - 1].predicted = h[h.length - 1].actual;
  return [...h, ...f];
}
export function validSelection(ids, items) {
  const allowed = new Set(items.filter((x) => x.recommended_qty > 0).map((x) => x.sku_id));
  return [...new Set(ids)].filter((x) => allowed.has(x));
}

// Calendar weeks, split at the forecast boundary; partial weeks remain partial.
export function weeklyRows(history, forecast, days) {
  function group(rows, predicted) {
    const groups = new Map();
    for (const x of rows) {
      const d = new Date(x.date + 'T00:00:00Z');
      d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
      const week = d.toISOString().slice(0, 10);
      if (!groups.has(week))
        groups.set(week, {
          date: x.date,
          end: x.date,
          days: 0,
          ...(predicted ? { predicted: 0 } : { actual: 0 }),
        });
      const r = groups.get(week);
      r.end = x.date;
      r.days++;
      if (predicted) r.predicted += x.p50;
      else r.actual += x.qty;
    }
    return [...groups.values()];
  }
  return [...group(history.slice(-days), false), ...group(forecast, true)];
}
export function modelRows(m) {
  return [...new Set([...Object.keys(m.test_wape || {}), ...Object.keys(m.test_diagnostics || {})])].map(
    (id) => ({
      id,
      name: modelName(id),
      daily: m.test_diagnostics?.[id]?.daily_wape ?? m.test_wape?.[id] ?? null,
      total: m.test_diagnostics?.[id]?.sku_30d_wape ?? null,
      bias: m.test_diagnostics?.[id]?.bias_pct ?? null,
    }),
  );
}
