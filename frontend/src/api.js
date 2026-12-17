export async function request(path, options = {}, fetcher = fetch) {
  let response;
  try {
    response = await fetcher(`/api/v1${path}`, options);
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Error('Backend недоступен. Проверь запуск FastAPI на порту 8000.');
  }
  if (!response.ok) {
    let detail;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* non-JSON server error */
    }
    const message =
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? detail.map((x) => `${(x.loc || []).join('.')}: ${x.msg}`).join('; ')
          : `Ошибка API (${response.status})`;
    throw new Error(message);
  }
  return response;
}
const json = async (path, options) => (await request(path, options)).json();
export const api = {
  health: () => json('/health'),
  catalog: () => json('/skus'),
  recommendations: () => json('/recommendations'),
  forecast: (sku, signal) => json(`/skus/${encodeURIComponent(sku)}/forecast`, { signal }),
  demo: () => json('/imports/demo', { method: 'POST' }),
  upload: (sales, stock, datasetSource = 'user_uploaded') => {
    const body = new FormData();
    body.append('sales_file', sales);
    body.append('stock_file', stock);
    body.append('dataset_source', datasetSource);
    return json('/imports', { method: 'POST', body });
  },
  export: async (sku_ids, format = 'csv', import_id) =>
    (
      await request(`/orders/export?format=${encodeURIComponent(format)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sku_ids, import_id }),
      })
    ).blob(),
};
