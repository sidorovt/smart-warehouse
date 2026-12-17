import React, { useEffect, useState, useMemo, useCallback } from 'react';
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
  CartesianGrid,
  XAxis,
  YAxis,
  ComposedChart,
  Area,
  Line,
  Legend,
  ReferenceLine,
} from 'recharts';
import { api } from './api.js';
import {
  statuses,
  modelName,
  number,
  percent,
  money,
  date,
  sourceName,
  filterItems,
  chartRows,
  validSelection,
  weeklyRows,
  modelRows,
} from './format.js';

const pages = [
  ['overview', '◫', 'Обзор'],
  ['forecast', '⌁', 'Прогнозирование'],
  ['orders', '▤', 'Закупки'],
  ['import', '⇧', 'Импорт данных'],
  ['diagnostics', '⚙', 'Диагностика'],
];
const titles = {
  overview: ['Обзор склада', 'Контроль запасов и приоритетов закупок'],
  forecast: ['Прогнозирование спроса', 'История продаж и прогноз по товарной позиции'],
  orders: ['Рекомендации по закупкам', 'Приоритеты пополнения и формирование заказа'],
  import: ['Импорт данных', 'Обновление истории продаж и параметров запасов'],
  diagnostics: ['Диагностика прогнозирования', 'Технические показатели качества и ограничения моделей'],
};
const palette = ['#d15350', '#dc9a35', '#21977c'];
function Badge({ status }) {
  return (
    <span className={`tag ${status}`}>
      <i />
      {statuses[status] || status}
    </span>
  );
}
function Notice({ children, kind = 'info' }) {
  return (
    <div className={`notice ${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
      {children}
    </div>
  );
}
function Panel({ title, subtitle, children, action, className = '' }) {
  return (
    <section className={`panel ${className}`}>
      <div className="panelhead">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}
function Kpi({ label, value, detail, accent = '' }) {
  return (
    <div className={`kpi ${accent}`}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </div>
  );
}
function Empty({ go }) {
  return (
    <section className="panel empty">
      <span className="empty-icon">⇧</span>
      <h2>Пока нет данных</h2>
      <p>Загрузите демонстрационный набор или свои CSV или XLSX, чтобы получить прогнозы и рекомендации.</p>
      <button className="primary" onClick={go}>
        Перейти к импорту
      </button>
    </section>
  );
}
function Overview({ data, openSku, go }) {
  const s = data.summary,
    info = data.import,
    source = info.source;
  const risks = [
    { name: 'Риск дефицита', value: s.stockout_risk_count },
    { name: 'Пополнение', value: s.replenish_count },
    { name: 'Без пополнения', value: s.normal_count },
  ];
  const top = data.items.filter((x) => x.stockout_risk || x.recommended_qty > 0).slice(0, 7);
  return (
    <>
      <div className="kpis">
        <Kpi
          label="Товарных позиций"
          value={number(s.sku_count)}
          detail={`${number(info.sales_rows)} записей продаж`}
        />
        <Kpi
          label="Риск дефицита"
          value={number(s.stockout_risk_count)}
          detail="До окончания срока поставки"
          accent="danger"
        />
        <Kpi
          label="Требуют заказа"
          value={number(s.sku_to_order)}
          detail={`${number(s.total_order_units)} ед. к закупке`}
          accent="amber"
        />
        <Kpi
          label="Стоимость закупок"
          value={money(s.total_order_cost, source)}
          detail="По рекомендуемому объёму"
          accent="teal"
        />
      </div>
      <div className="two">
        <Panel title="Состояние запасов" subtitle="Распределение товаров по статусам">
          <div className="donutrow">
            <div className="donut">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={risks}
                    dataKey="value"
                    nameKey="name"
                    innerRadius="65%"
                    outerRadius="93%"
                    paddingAngle={2}
                    stroke="none"
                  >
                    {risks.map((r, i) => (
                      <Cell key={r.name} fill={palette[i]} />
                    ))}
                  </Pie>
                  <Tooltip />
                </PieChart>
              </ResponsiveContainer>
              <div className="donutlabel">
                <strong>{s.sku_count}</strong>
                <small>SKU</small>
              </div>
            </div>
            <div className="risklegend">
              {risks.map((r, i) => (
                <div key={r.name}>
                  <i style={{ background: palette[i] }} />
                  {r.name}
                  <b>{r.value}</b>
                </div>
              ))}
            </div>
          </div>
          <div className="footnote">
            Избыточный запас: <b>{s.excess_stock_count} SKU</b> (отдельный флаг, может пересекаться со
            статусами).
          </div>
        </Panel>
        <Panel title="Приоритеты закупок" subtitle="По результатам последнего расчёта">
          <div className="details">
            <div>
              <span>Товаров с риском дефицита</span>
              <b>{number(s.stockout_risk_count)}</b>
            </div>
            <div>
              <span>Товаров к заказу</span>
              <b>{number(s.sku_to_order)}</b>
            </div>
            <div>
              <span>Избыточные запасы</span>
              <b>{number(s.excess_stock_count)}</b>
            </div>
            <div>
              <span>Объём закупок</span>
              <b>{number(s.total_order_units)} шт.</b>
            </div>
          </div>
          <p>
            Сначала проверьте риски дефицита. Откройте товар для просмотра прогноза или перейдите к выбору
            позиций.
          </p>
          <button className="primary" onClick={() => go('orders')}>
            Перейти к закупкам
          </button>
        </Panel>
      </div>
      <Panel
        title="Товары, требующие внимания"
        subtitle="Приоритеты по результатам последнего расчёта"
        action={
          <button className="secondary" onClick={() => go('orders')}>
            Все рекомендации →
          </button>
        }
      >
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Товар</th>
                <th>Статус</th>
                <th>Остаток</th>
                <th>Заказать</th>
                <th>Стоимость</th>
              </tr>
            </thead>
            <tbody>
              {top.map((x) => (
                <tr key={x.sku_id}>
                  <td>
                    <button className="link" onClick={() => openSku(x.sku_id)}>
                      {x.name}
                    </button>
                    <small>{x.sku_id}</small>
                  </td>
                  <td>
                    <Badge status={x.status} />
                  </td>
                  <td>{number(x.stock_on_hand)}</td>
                  <td className="strong">{number(x.recommended_qty)}</td>
                  <td>{money(x.order_cost, source)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!top.length && <p className="muted">Нет товаров с риском дефицита или положительным заказом.</p>}
        </div>
      </Panel>
    </>
  );
}
function Diagnostics({ data }) {
  const m = data.import.metrics || {},
    accuracy = modelRows(m);
  return (
    <>
      <Notice>
        Технический раздел для контроля качества прогнозирования. Метрики описывают прошлые проверки и не
        гарантируют точность будущего спроса.
      </Notice>
      <Panel title="Качество прогнозирования" subtitle="Тестовый период: 30 дней">
        <div className="metricline">
          <strong>{percent(m.test_diagnostics?.[m.selected_model]?.sku_30d_wape)}</strong>
          <span>WAPE суммарного спроса по SKU · {modelName(m.selected_model)}</span>
        </div>
        <div className="footnote">
          Дневной WAPE выбранной модели: {percent(m.selected_test_wape)}. Улучшение дневного WAPE против
          сезонного наивного: {percent(m.relative_improvement_vs_baseline_pct)}. Модель выбрана на валидации
          по суммарному спросу.
        </div>
      </Panel>
      <Panel title="Сравнение моделей" subtitle="Дневной WAPE и WAPE сумм спроса за 30 дней — разные метрики">
        <div className="tablewrap">
          <table>
            <thead>
              <tr>
                <th>Модель</th>
                <th>Дневной WAPE</th>
                <th>WAPE сумм по SKU</th>
                <th>Смещение</th>
              </tr>
            </thead>
            <tbody>
              {accuracy.map((x) => (
                <tr key={x.id}>
                  <td>
                    {x.name}
                    {x.id === m.selected_model && <small>Выбрана на валидации</small>}
                  </td>
                  <td>{percent(x.daily)}</td>
                  <td>{percent(x.total)}</td>
                  <td>{percent(x.bias)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="footnote">
          Меньше WAPE — лучше. Положительное смещение означает завышение спроса. Результаты M5 —
          ретроспективный эксперимент, не независимая финальная проверка.
        </div>
      </Panel>
      {m.interval_test && (
        <Panel title="Качество интервалов P10–P90" subtitle="Проверка на 30-дневном тестовом периоде">
          <div className="details">
            <div>
              <span>Фактическое покрытие</span>
              <b>{percent(m.interval_test.coverage_pct)}</b>
            </div>
            <div>
              <span>До калибровки</span>
              <b>{percent(m.interval_test_baseline?.coverage_pct)}</b>
            </div>
            <div>
              <span>Ниже P10 / выше P90</span>
              <b>
                {percent(m.interval_test.below_pct)} / {percent(m.interval_test.above_pct)}
              </b>
            </div>
            <div>
              <span>Наблюдений</span>
              <b>{number(m.interval_test.observations)}</b>
            </div>
          </div>
          <p className="footnote">
            Целевое покрытие 75–85%.{' '}
            {m.interval_test.coverage_pct >= 75 && m.interval_test.coverage_pct <= 85
              ? 'Цель достигнута на этом периоде.'
              : 'Цель не достигнута на этом периоде.'}{' '}
            Покрытие на 60/90 днях не подтверждено.
          </p>
        </Panel>
      )}
      {m.long_horizon_backtest && (
        <Panel
          title="Проверка длинных горизонтов"
          subtitle={`Ранний срез ${date(m.long_horizon_backtest.origin)} · ${modelName(m.long_horizon_backtest.selected_model)}`}
        >
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>Горизонт</th>
                  <th>Модель</th>
                  <th>Дневной WAPE</th>
                  <th>WAPE сумм по SKU</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(m.long_horizon_backtest.horizons || {}).flatMap(([h, models]) =>
                  Object.entries(models).map(([id, v]) => (
                    <tr key={h + id}>
                      <td>{h} дней</td>
                      <td>{modelName(id)}</td>
                      <td>{percent(v.daily_wape)}</td>
                      <td>{percent(v.sku_total_wape)}</td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          </div>
          <p className="footnote">
            Модель на раннем срезе может отличаться от текущей. Это не оценка текущей модели на всех
            горизонтах.
          </p>
        </Panel>
      )}
    </>
  );
}
function Forecast({ data, selected, setSelected, review }) {
  const [detail, setDetail] = useState(null),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false),
    [days, setDays] = useState(60),
    [horizon, setHorizon] = useState(30),
    [aggregation, setAggregation] = useState('daily');
  const sku = data.items.some((x) => x.sku_id === selected) ? selected : data.items[0]?.sku_id;
  useEffect(() => {
    if (!sku) return;
    const controller = new AbortController();
    let alive = true;
    setBusy(true);
    setDetail(null);
    setError('');
    api
      .forecast(sku, controller.signal)
      .then((x) => {
        if (alive) {
          if (x.import_id !== data.import.import_id)
            setError('Остатки обновились. Нажмите «Обновить», чтобы увидеть новый расчёт.');
          else setDetail(x);
        }
      })
      .catch((e) => {
        if (alive && e.name !== 'AbortError') setError(e.message);
      })
      .finally(() => {
        if (alive) setBusy(false);
      });
    return () => {
      alive = false;
      controller.abort();
    };
  }, [sku, data.import?.import_id]);
  const available = detail?.forecast.length || 30;
  const shownHorizon = Math.min(horizon, available);
  const shownForecast = useMemo(() => detail?.forecast.slice(0, shownHorizon) || [], [detail, shownHorizon]);
  const rows = useMemo(
    () =>
      detail
        ? aggregation === 'weekly'
          ? weeklyRows(detail.history, shownForecast, days)
          : chartRows(detail.history, shownForecast, days)
        : [],
    [detail, shownForecast, days, aggregation],
  );
  return (
    <>
      <Panel title="Выбор товара">
        <div className="filters">
          <label>
            Товар
            <select value={sku || ''} onChange={(e) => setSelected(e.target.value)}>
              {data.items.map((x) => (
                <option key={x.sku_id} value={x.sku_id}>
                  {x.sku_id} — {x.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            История
            <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {[30, 60, 90, 365].map((n) => (
                <option key={n} value={n}>
                  {n} дней
                </option>
              ))}
            </select>
          </label>
          <label>
            Горизонт прогноза
            <select value={shownHorizon} onChange={(e) => setHorizon(Number(e.target.value))}>
              {[30, 60, 90]
                .filter((n) => n <= available)
                .map((n) => (
                  <option key={n} value={n}>
                    {n} дней
                  </option>
                ))}
            </select>
          </label>
          <label>
            Агрегация
            <select value={aggregation} onChange={(e) => setAggregation(e.target.value)}>
              <option value="daily">По дням</option>
              <option value="weekly">По неделям</option>
            </select>
          </label>
        </div>
      </Panel>
      {busy && <Notice>Получаем прогноз…</Notice>}
      {error && <Notice kind="error">{error}</Notice>}
      {detail?.sku_id === sku && detail && (
        <>
          <div className="kpis">
            <Kpi
              label={`Прогноз на ${shownHorizon} дней`}
              value={`${number(
                shownForecast.reduce((sum, x) => sum + x.p50, 0),
                1,
              )} шт.`}
              detail="Сумма точечных прогнозов"
            />
            <Kpi
              label="Текущий остаток"
              value={number(detail.sku.stock_on_hand)}
              detail={`В пути: ${number(detail.sku.on_order)} шт.`}
            />
            <Kpi
              label="Риск дефицита"
              value={detail.sku.stockout_risk ? 'Есть' : 'Не выявлен'}
              detail="До окончания срока поставки"
              accent={detail.sku.stockout_risk ? 'danger' : ''}
            />
            <Kpi
              label="Рекомендуемый заказ"
              value={`${number(detail.sku.recommended_qty)} шт.`}
              detail={`Срок поставки: ${number(detail.sku.lead_time_days)} дн.`}
              accent="teal"
            />
          </div>
          <Panel
            title={detail.sku.name}
            subtitle={`Прогноз: ${date(detail.forecast[0]?.date)} — ${date(shownForecast.at(-1)?.date)}`}
            action={<Badge status={detail.sku.status} />}
          >
            <div className="chart large">
              <ResponsiveContainer>
                <ComposedChart data={rows} margin={{ top: 12, right: 18, bottom: 8, left: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={(v) => date(v).slice(0, 5)} minTickGap={32} />
                  <YAxis width={48} domain={[0, 'auto']} />
                  <Tooltip
                    labelFormatter={(v, p) =>
                      aggregation === 'weekly'
                        ? `${date(v)} — ${date(p?.[0]?.payload?.end)} (${p?.[0]?.payload?.days ?? 0} дн.)`
                        : date(v)
                    }
                    formatter={(v, n) => [
                      Array.isArray(v) ? v.map((a) => number(a, 1)).join(' — ') : number(v, 1),
                      n,
                    ]}
                  />
                  <Legend />
                  <ReferenceLine x={detail.forecast[0]?.date} stroke="#899bab" strokeDasharray="4 4" />
                  {aggregation === 'daily' && (
                    <Area
                      type="linear"
                      dataKey="interval"
                      name="Диапазон спроса (P10–P90)"
                      stroke="none"
                      fill="#81cabe"
                      fillOpacity={0.28}
                      isAnimationActive={false}
                    />
                  )}
                  <Line
                    type="linear"
                    dataKey="actual"
                    name="Факт"
                    stroke="#354b65"
                    strokeWidth={2}
                    dot={false}
                    isAnimationActive={false}
                  />
                  <Line
                    type="linear"
                    dataKey="predicted"
                    name="Ожидаемый спрос"
                    stroke="#138c7b"
                    strokeWidth={2.5}
                    dot={false}
                    isAnimationActive={false}
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            <div className="footnote">
              Ожидаемый спрос — точечная оценка. Диапазон показывает возможные отклонения, но не гарантирует
              фактический спрос. Надёжность диапазона проверялась только на 30 днях.{' '}
              {aggregation === 'daily'
                ? 'Линия прогноза соединена с последним фактом для наглядности.'
                : 'Недельные суммы: календарные недели, неполные недели не дополняются. Факт и прогноз разделены; недельные интервалы не рассчитаны.'}
            </div>
          </Panel>
          <Panel
            title="Рекомендация по товару"
            subtitle="Срок расчёта заказа зависит от поставщика. Переключение графика на 60 или 90 дней не меняет заказ."
            action={
              <button className="primary" onClick={() => review(detail.sku)}>
                Открыть в закупках →
              </button>
            }
          >
            <div className="details">
              <div>
                <span>Страховой запас (SS)</span>
                <b>{number(detail.sku.safety_stock)} шт.</b>
              </div>
              <div>
                <span>Точка заказа (ROP)</span>
                <b>{number(detail.sku.reorder_point)} шт.</b>
              </div>
              <div>
                <span>Объём заказа (Q)</span>
                <b>{number(detail.sku.recommended_qty)} шт.</b>
              </div>
              <div>
                <span>Срок поставки</span>
                <b>{number(detail.sku.lead_time_days)} дн.</b>
              </div>
            </div>
            <OrderExplanation item={detail.sku} />
            <div className="footnote">
              {detail.test_wape == null
                ? 'На проверочном периоде недостаточно продаж для оценки ошибки.'
                : 'Ошибка прогноза по товару за 30 проверочных дней (WAPE) — ' +
                  percent(detail.test_wape) +
                  '. Чем меньше значение, тем ближе прогноз к продажам. Это оценка по прошлым данным.'}
            </div>
          </Panel>
        </>
      )}
    </>
  );
}
function OrderExplanation({ item: x }) {
  const need = Math.max(0, x.target_stock - x.inventory_position);
  return (
    <div>
      <p>
        За {x.coverage_days} дн. (срок поставки — {x.lead_time_days} дн., интервал между заказами —{' '}
        {x.review_days} дн.) ожидаем спрос на {number(x.forecast_coverage, 2)} шт. Со страховым запасом{' '}
        {number(x.safety_stock)} шт. нужно {number(x.target_stock, 2)} шт.
      </p>
      <p>
        На складе и в пути {number(x.inventory_position)} шт.{' '}
        {need > 0 ? (
          <>
            Не хватает примерно {number(need, 2)} шт. С учётом минимальной партии {number(x.moq)} шт. и
            кратности {number(x.order_multiple)} шт. рекомендуем заказать{' '}
            <strong>{number(x.recommended_qty)} шт.</strong>
          </>
        ) : (
          'Дополнительная закупка по объёму не требуется.'
        )}
      </p>
      {x.stockout_risk && (
        <Notice>
          Без поступлений остаток исчерпается на {x.stockout_day}-й день.{' '}
          {x.on_order > 0 && 'Уточните дату прихода товара в пути. '}Проверьте возможность ускоренной
          поставки.
        </Notice>
      )}
      {x.excess_stock && (
        <p>Запас с учётом товара в пути превышает прогноз на 30 дней и страховой запас вместе.</p>
      )}
    </div>
  );
}
function Orders({ data, openSku, draft, focus, clearFocus }) {
  const { query, filter, category, ids } = draft.value;
  const setQuery = (query) => draft.update({ query }),
    setFilter = (filter) => draft.update({ filter }),
    setCategory = (category) => draft.update({ category }),
    setIds = (ids) => draft.update({ ids });
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [success, setSuccess] = useState(''),
    [expanded, setExpanded] = useState(focus || ''),
    [reviewing, setReviewing] = useState(false);
  const source = data.import.source;
  const filtered = useMemo(
    () => filterItems(data.items, query, filter, category),
    [data.items, query, filter, category],
  );
  const selected = validSelection(ids, data.items);
  const selectedSet = new Set(selected);
  const chosen = data.items.filter((x) => selectedSet.has(x.sku_id));
  const items = reviewing ? chosen : focus ? data.items.filter((x) => x.sku_id === focus) : filtered;
  const units = chosen.reduce((sum, x) => sum + x.recommended_qty, 0);
  const cost = chosen.reduce((sum, x) => sum + x.order_cost, 0);
  const hidden = selected.length - items.filter((x) => selectedSet.has(x.sku_id)).length;
  const selectable = items.filter((x) => x.recommended_qty > 0).map((x) => x.sku_id);
  const all = selectable.length > 0 && selectable.every((x) => selectedSet.has(x));
  async function download(format) {
    setBusy(true);
    setError('');
    setSuccess('');
    try {
      const blob = await api.export(selected, format, data.import.import_id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `stocksight_order.${format}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setSuccess(`${format.toUpperCase()} сформирован и передан браузеру для скачивания.`);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="kpis three">
        {reviewing ? (
          <>
            <Kpi label="Позиций в заказе" value={selected.length} detail="Выбранные товары" />
            <Kpi label="Объём заказа" value={number(units) + ' шт.'} detail="По выбранным позициям" />
            <Kpi
              label="Стоимость заказа"
              value={money(cost, source)}
              detail="По выбранным позициям"
              accent="teal"
            />
          </>
        ) : (
          <>
            <Kpi
              label="Товаров к заказу"
              value={data.summary.sku_to_order}
              detail="Позиции с ненулевым заказом"
            />
            <Kpi
              label="Общий объём"
              value={`${number(data.summary.total_order_units)} шт.`}
              detail="По всем товарам"
            />
            <Kpi
              label="Стоимость"
              value={money(data.summary.total_order_cost, source)}
              detail="По всем рекомендациям"
              accent="teal"
            />
          </>
        )}
      </div>
      <Panel
        title={reviewing ? 'Проверка заказа' : 'План закупок'}
        subtitle={
          reviewing
            ? 'Скачайте проект заказа в CSV или Excel. Поставщикам он не отправляется.'
            : 'Нажмите на название для просмотра прогноза или на детали для объяснения.'
        }
        action={
          reviewing ? (
            <div>
              <button className="primary" disabled={!selected.length || busy} onClick={() => download('csv')}>
                CSV ({selected.length})
              </button>{' '}
              <button
                className="primary"
                disabled={!selected.length || busy}
                onClick={() => download('xlsx')}
              >
                XLSX ({selected.length})
              </button>
            </div>
          ) : (
            <button className="primary" disabled={!selected.length} onClick={() => setReviewing(true)}>
              Проверить заказ ({selected.length}) →
            </button>
          )
        }
      >
        {reviewing ? (
          <Notice>
            Проверьте объём, сумму и поставщиков.{' '}
            <button className="link" onClick={() => setReviewing(false)}>
              Вернуться к подбору
            </button>
          </Notice>
        ) : focus ? (
          <Notice>
            Показан товар из прогноза.{' '}
            <button className="link" onClick={clearFocus}>
              Вернуться к списку и фильтрам
            </button>
          </Notice>
        ) : (
          <div className="filters">
            <label>
              Поиск
              <input
                placeholder="Название, SKU, поставщик…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label>
              Статус
              <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                <option value="all">Все товары</option>
                {Object.entries(statuses).map(([v, n]) => (
                  <option key={v} value={v}>
                    {n}
                  </option>
                ))}
                <option value="excess">Избыточный запас</option>
                <option value="order">К заказу</option>
              </select>
            </label>
            <label>
              Категория
              <select value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">Все категории</option>
                {[...new Set(data.items.map((x) => x.category))].sort().map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
          </div>
        )}
        {hidden > 0 && (
          <Notice>За пределами списка выбрано ещё {hidden} поз. Они тоже войдут в заказ.</Notice>
        )}
        <div className="selection">
          <span>
            Найдено: {items.length} · Выбрано: {selected.length} · {number(units)} шт. · {money(cost, source)}
          </span>
          <button className="link" onClick={() => setIds([])}>
            Снять выбор
          </button>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
        {success && <Notice kind="success">{success}</Notice>}
        <div className="tablewrap">
          <table className="orders">
            <thead>
              <tr>
                <th>
                  <input
                    aria-label="Выбрать все доступные товары на экране"
                    type="checkbox"
                    checked={all}
                    disabled={!selectable.length}
                    onChange={() =>
                      setIds(
                        all
                          ? selected.filter((x) => !selectable.includes(x))
                          : [...new Set([...selected, ...selectable])],
                      )
                    }
                  />
                </th>
                <th>Товар</th>
                <th>Статус</th>
                <th>Остаток</th>
                <th>В пути</th>
                <th>Страховой запас</th>
                <th>Точка заказа</th>
                <th>Заказать</th>
                <th>Стоимость</th>
                <th>Детали</th>
              </tr>
            </thead>
            <tbody>
              {items.map((x) => (
                <React.Fragment key={x.sku_id}>
                  <tr>
                    <td>
                      <input
                        aria-label={`Выбрать ${x.name}`}
                        type="checkbox"
                        disabled={x.recommended_qty <= 0}
                        checked={selectedSet.has(x.sku_id)}
                        onChange={() =>
                          setIds(
                            selectedSet.has(x.sku_id)
                              ? selected.filter((v) => v !== x.sku_id)
                              : [...selected, x.sku_id],
                          )
                        }
                      />
                    </td>
                    <td>
                      <button className="link" onClick={() => openSku(x.sku_id)}>
                        {x.name}
                      </button>
                      <small>
                        {x.sku_id} · {x.category} · {x.supplier_id}
                      </small>
                    </td>
                    <td>
                      <Badge status={x.status} />
                      {x.excess_stock && <small className="excess">Избыток</small>}
                    </td>
                    <td>{number(x.stock_on_hand)}</td>
                    <td>{number(x.on_order)}</td>
                    <td>{number(x.safety_stock)}</td>
                    <td>{number(x.reorder_point, 1)}</td>
                    <td className="strong">{number(x.recommended_qty)}</td>
                    <td>{money(x.order_cost, source)}</td>
                    <td>
                      <button
                        className="link"
                        aria-expanded={expanded === x.sku_id}
                        onClick={() => setExpanded(expanded === x.sku_id ? '' : x.sku_id)}
                      >
                        {expanded === x.sku_id ? 'Скрыть' : 'Открыть'}
                      </button>
                    </td>
                  </tr>
                  {expanded === x.sku_id && (
                    <tr className="expanded">
                      <td colSpan="10">
                        <div className="details">
                          <div>
                            <span>Поставщик / срок</span>
                            <b>
                              {x.supplier_id} / {x.lead_time_days} дн.
                            </b>
                          </div>
                          <div>
                            <span>Мин. партия / кратность</span>
                            <b>
                              {x.moq} / {x.order_multiple}
                            </b>
                          </div>
                          <div>
                            <span>Ожидаемая дата поставки</span>
                            <b>{date(x.due_date)}</b>
                          </div>
                          <div>
                            <span>День исчерпания без поставок</span>
                            <b>{x.stockout_day ?? '—'}</b>
                          </div>
                        </div>
                        <OrderExplanation item={x} />
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              ))}
            </tbody>
          </table>
          {!items.length && (
            <p className="muted">
              {reviewing ? 'Заказ пуст. Вернитесь к подбору и отметьте товары.' : 'Ничего не найдено.'}
            </p>
          )}
        </div>
        <div className="footnote">
          Риск оценивается без поступлений. Экспорт — проект заказа, не автоматическая отправка поставщику.
        </div>
      </Panel>
    </>
  );
}
function ImportPage({ data, onImport, busy, error, success }) {
  const [sales, setSales] = useState(null),
    [stock, setStock] = useState(null),
    [datasetSource, setDatasetSource] = useState('user_uploaded');
  function confirmImport() {
    return (
      !data?.import || window.confirm('Новый расчёт заменит текущие данные и выбор товаров. Продолжить?')
    );
  }
  function submit(e) {
    e.preventDefault();
    if (sales && stock && confirmImport()) onImport(() => api.upload(sales, stock, datasetSource));
  }
  return (
    <>
      <Notice>
        Импорт заменяет текущий набор данных после успешного расчёта. Старые результаты сохраняются при ошибке
        обработки.
      </Notice>
      {busy && (
        <Notice>Выполняется валидация, обучение модели и расчёт закупок. Не закрывайте страницу.</Notice>
      )}
      {error && <Notice kind="error">{error}</Notice>}
      {success && <Notice kind="success">{success}</Notice>}
      <div className="two">
        <Panel title="Демонстрационный набор" subtitle="Быстрый старт">
          <div className="importicon">▤</div>
          <p>
            Синтетическая история продаж за 365 дней, 30 товарных позиций, остатки и параметры поставщиков.
            Подходит для демонстрации функций, но не подтверждает точность на реальных продажах.
          </p>
          <button className="primary" disabled={busy} onClick={() => confirmImport() && onImport(api.demo)}>
            {busy ? 'Обработка…' : 'Загрузить демоданные'}
          </button>
        </Panel>
        <Panel title="Собственные данные" subtitle="Два файла CSV или XLSX, до 20 МиБ каждый">
          <form onSubmit={submit}>
            <label className="filelabel">
              Тип набора
              <select
                value={datasetSource}
                disabled={busy}
                onChange={(e) => setDatasetSource(e.target.value)}
              >
                <option value="user_uploaded">Пользовательские данные</option>
                <option value="m5_hybrid">M5: продажи и цены USD, синтетические остатки</option>
              </select>
            </label>
            {datasetSource === 'm5_hybrid' && (
              <p className="muted">
                Выбирайте только подготовленные файлы M5. Источник указывается пользователем, а не проверяется
                автоматически.
              </p>
            )}
            <label className="filelabel">
              История продаж (sales_file)
              <input
                type="file"
                accept=".csv,.xlsx"
                required
                disabled={busy}
                onChange={(e) => setSales(e.target.files[0] || null)}
              />
            </label>
            <label className="filelabel">
              Остатки (stock_file)
              <input
                type="file"
                accept=".csv,.xlsx"
                required
                disabled={busy}
                onChange={(e) => setStock(e.target.files[0] || null)}
              />
            </label>
            <button className="primary" disabled={busy || !sales || !stock} type="submit">
              {busy ? 'Обработка…' : 'Импортировать и рассчитать'}
            </button>
          </form>
        </Panel>
      </div>
      <Panel title="Требования к CSV и XLSX">
        <p>
          CSV: UTF-8, разделитель — запятая. XLSX: первый лист, заголовки в первой строке, только значения без
          формул; идентификаторы храните как текст. Один склад, не менее 180 дней по каждому SKU. Допустимые
          внутренние пропуски восстанавливаются (до 3 дней подряд и 5% истории SKU). Даты в формате
          YYYY-MM-DD. Снимок остатков соответствует последней дате продаж. Срок поставки — до 23 дней.
        </p>
        <h3>sales.csv</h3>
        <code className="code">sku_id,date,qty,price,warehouse</code>
        <h3>stock.csv</h3>
        <code className="code">
          sku_id,name,category,supplier_id,stock_on_hand,on_order,lead_time_days,moq,order_multiple,purchase_cost,as_of_date
        </code>
      </Panel>
      {data?.import && (
        <Panel title="Последний успешный импорт">
          <div className="details">
            <div>
              <span>Источник</span>
              <b>{sourceName(data.import.source)}</b>
            </div>
            <div>
              <span>Дата загрузки</span>
              <b>{date(data.import.imported_at)}</b>
            </div>
            <div>
              <span>Записи продаж</span>
              <b>{number(data.import.sales_rows)}</b>
            </div>
            <div>
              <span>Прогнозные записи</span>
              <b>{number(data.import.forecast_rows)}</b>
            </div>
          </div>
        </Panel>
      )}
      {data?.import && <QualityReport quality={data.import.metrics?.data_quality} />}
    </>
  );
}
function QualityReport({ quality: q }) {
  if (!q)
    return (
      <Panel title="Качество данных">
        <p>Отчёт отсутствует. Повторите импорт для его формирования.</p>
      </Panel>
    );
  const fields = [
    ['Исходные записи', 'input_sales_rows'],
    ['После обработки', 'output_sales_rows'],
    ['Восстановленные даты', 'added_dates'],
    ['Заполненные количества', 'imputed_qty'],
    ['Заполненные цены', 'imputed_price'],
    ['Исправленные SKU', 'repaired_skus'],
    ['Потенциальные выбросы IQR', 'outliers_iqr'],
    ['Нулевые продажи (SKU-дни)', 'zero_sales_days'],
    ['SKU с нулевым остатком', 'snapshot_zero_stock_skus'],
  ];
  return (
    <Panel title="Отчёт о качестве данных" subtitle="Последний успешный импорт">
      <div className="details">
        {fields.map(([label, key]) => (
          <div key={key}>
            <span>{label}</span>
            <b>{number(q[key])}</b>
          </div>
        ))}
      </div>
      <p>
        Выбросы отмечаются, но не удаляются. Нулевые продажи не доказывают дефицит. Исторический дефицит
        неизвестен без ежедневных остатков.
      </p>
      <p className="footnote">
        Внутренние пропуски: линейная интерполяция, до 3 дней подряд и 5% истории SKU. При восстановлении
        возможна утечка между периодами оценки.
      </p>
      {q.repairs?.length > 0 && (
        <details>
          <summary>Журнал исправлений ({q.repairs.length} SKU)</summary>
          <div className="tablewrap">
            <table>
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Даты</th>
                  <th>Количество</th>
                  <th>Цена</th>
                  <th>Затронутые дни</th>
                </tr>
              </thead>
              <tbody>
                {q.repairs.map((r) => (
                  <tr key={r.sku_id}>
                    <td>{r.sku_id}</td>
                    <td>{number(r.added_dates)}</td>
                    <td>{number(r.imputed_qty)}</td>
                    <td>{number(r.imputed_price)}</td>
                    <td>{r.affected_dates?.map(date).join(', ')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </Panel>
  );
}
const emptyOrder = { query: '', filter: 'all', category: '', ids: [] };
export default function App() {
  const [order, setOrder] = useState(null),
    [focus, setFocus] = useState(null);
  const [page, setPage] = useState('overview'),
    [data, setData] = useState(null),
    [health, setHealth] = useState(null),
    [selected, setSelected] = useState(''),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(''),
    [importBusy, setImportBusy] = useState(false),
    [importError, setImportError] = useState(''),
    [success, setSuccess] = useState('');
  const refresh = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const [h, d] = await Promise.all([api.health(), api.catalog()]);
      setHealth(h);
      setData(d);
      return true;
    } catch (e) {
      setError(e.message);
      setHealth(null);
      setData(null);
      return false;
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    refresh();
  }, [refresh]);
  function go(p) {
    setFocus(null);
    setPage(p);
    window.scrollTo(0, 0);
  }
  function openSku(id) {
    setSelected(id);
    go('forecast');
  }
  async function onImport(action) {
    setImportBusy(true);
    setImportError('');
    setSuccess('');
    try {
      const r = await action();
      setSelected('');
      setOrder(null);
      setSuccess(
        `Импорт завершён: ${number(r.sku_count)} SKU, ${number(r.forecast_rows)} прогнозных записей.`,
      );
      if (await refresh()) go('overview');
    } catch (e) {
      setImportError(e.message);
    } finally {
      setImportBusy(false);
    }
  }
  const info = data?.import;
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brandmark">
            <svg viewBox="0 0 32 32" aria-hidden="true">
              <path
                d="M5 23V9m0 14h22M9 19l6-6 5 3 7-9"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>
          <div>
            <strong>
              StockSight<span>.</span>
            </strong>
            <small>Управление запасами</small>
          </div>
        </div>
        <div className="navlabel">РАБОЧАЯ ОБЛАСТЬ</div>
        <nav>
          {pages
            .filter((x) => x[0] !== 'diagnostics')
            .map(([id, icon, label]) => (
              <button
                key={id}
                className={page === id ? 'active' : ''}
                aria-current={page === id ? 'page' : undefined}
                disabled={importBusy}
                onClick={() => go(id)}
              >
                <span aria-hidden="true">{icon}</span>
                {label}
              </button>
            ))}
        </nav>
        <div className="navlabel" style={{ marginTop: 24 }}>
          СИСТЕМА
        </div>
        <nav>
          <button
            className={page === 'diagnostics' ? 'active' : ''}
            aria-current={page === 'diagnostics' ? 'page' : undefined}
            disabled={importBusy}
            onClick={() => go('diagnostics')}
          >
            <span aria-hidden="true">⚙</span>Диагностика
          </button>
        </nav>
        <div className="sidebarfoot">
          <div className="connection">
            <i className={health?.status === 'ok' ? 'online' : 'offline'} />
            {health?.status === 'ok' ? 'API подключён' : 'API не подтверждён'}
          </div>
          <small>StockSight v0.3.0 · прототип</small>
        </div>
      </aside>
      <main>
        <header className="topbar">
          <span>Рабочая область / {pages.find((x) => x[0] === page)[2]}</span>
          <div className="topactions">
            <span className="dbtag">{health?.database === 'postgresql' ? 'PostgreSQL' : 'База данных'}</span>
            <button className="secondary" disabled={loading || importBusy} onClick={refresh}>
              ↻ Обновить
            </button>
          </div>
        </header>
        <div className="content">
          <div className="heading">
            <div>
              <h1>{titles[page][0]}</h1>
              <p>{titles[page][1]}</p>
            </div>
            <div className="source">
              <span>{sourceName(info?.source)}</span>
              <small>{info ? `Данные до ${date(info.metrics?.test_end)}` : 'Ожидание импорта'}</small>
            </div>
          </div>
          {info?.source === 'm5_hybrid' && (
            <Notice>
              Исторический эксперимент M5 (источник заявлен при импорте): цены в USD, складские остатки и
              закупочная себестоимость синтетические. Не использовать для реальных закупок.
            </Notice>
          )}
          {error && (
            <Notice kind="error">
              {error}{' '}
              <button className="link" onClick={refresh}>
                Повторить
              </button>
            </Notice>
          )}
          {loading && !data && <Notice>Подключение к StockSight…</Notice>}
          {page === 'import' ? (
            <ImportPage
              data={data}
              onImport={onImport}
              busy={importBusy}
              error={importError}
              success={success}
            />
          ) : data && !info ? (
            <Empty go={() => go('import')} />
          ) : info && page === 'overview' ? (
            <Overview data={data} openSku={openSku} go={go} />
          ) : info && page === 'forecast' ? (
            <Forecast
              review={(x) => {
                go('orders');
                setFocus({ sku: x.sku_id, id: info.import_id });
              }}
              data={data}
              selected={selected}
              setSelected={setSelected}
            />
          ) : info && page === 'diagnostics' ? (
            <Diagnostics data={data} />
          ) : info && page === 'orders' ? (
            <Orders
              focus={focus?.id === info.import_id ? focus.sku : null}
              clearFocus={() => setFocus(null)}
              draft={{
                value: order && order.id === info.import_id ? order.value : emptyOrder,
                update: (patch) =>
                  setOrder((prev) => ({
                    id: info.import_id,
                    value: { ...(prev && prev.id === info.import_id ? prev.value : emptyOrder), ...patch },
                  })),
              }}
              key={info.import_id}
              data={data}
              openSku={openSku}
            />
          ) : null}
          <footer>
            StockSight · Система поддержки решений по закупкам. Рекомендации требуют проверки менеджером.
          </footer>
        </div>
      </main>
    </div>
  );
}
