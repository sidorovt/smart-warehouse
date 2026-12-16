export const statuses = {stockout_risk:'Риск дефицита', replenish:'Пополнение', normal:'В норме'};
export const modelName = name => ({lightgbm:'LightGBM', seasonal_naive:'Seasonal naive'}[name] || name || '—');
export const number = (v, digits=0) => v == null || !Number.isFinite(Number(v)) ? '—' : new Intl.NumberFormat('ru-RU',{maximumFractionDigits:digits}).format(Number(v));
export const percent = v => v == null ? '—' : `${number(v,2)}%`;
export const money = (v, source) => v == null ? '—' : `${number(v,2)}${source === 'synthetic_demo' ? ' ₽' : source === 'm5_hybrid' ? ' USD' : ' ден. ед.'}`;
export const date = v => !v ? '—' : String(v).slice(0,10).split('-').reverse().join('.');
export const sourceName = v => v === 'synthetic_demo' ? 'Синтетические демоданные' : v === 'm5_hybrid' ? 'M5 · гибридный набор (заявлено)' : v === 'user_uploaded' ? 'Загруженные данные' : 'Нет данных';
export function filterItems(items, query, filter, category) {
  const q = query.trim().toLocaleLowerCase('ru');
  return items.filter(x => (!q || [x.sku_id,x.name,x.category,x.supplier_id].some(v=>String(v ?? '').toLocaleLowerCase('ru').includes(q))) && (!category || x.category === category) && (filter === 'all' || (filter === 'excess' ? x.excess_stock : filter === 'order' ? x.recommended_qty > 0 : x.status === filter)));
}
export function chartRows(history, forecast, days) {
  const h = history.slice(-days).map(x => ({date:x.date, actual:x.qty}));
  const f = forecast.map(x => ({date:x.date, predicted:x.p50, interval:[x.p10,x.p90]}));
  if (h.length && f.length) h[h.length-1].predicted=h[h.length-1].actual;
  return [...h,...f];
}
export function validSelection(ids, items) {
  const allowed = new Set(items.filter(x=>x.recommended_qty>0).map(x=>x.sku_id));
  return [...new Set(ids)].filter(x=>allowed.has(x));
}
