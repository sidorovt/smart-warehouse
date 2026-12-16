\set ON_ERROR_STOP on
BEGIN;
DO $$
DECLARE t text; cols text; expr text;
BEGIN
 IF (SELECT count(*) FROM sku) <> 500 OR (SELECT count(*) FROM sales_daily) <> 365000 OR (SELECT count(*) FROM forecast_daily) <> 45000 OR (SELECT count(*) FROM stock_daily) <> 500 OR (SELECT count(*) FROM replenishment_recommendation) <> 500 OR (SELECT count(*) FROM import_state) <> 1 THEN
 RAISE EXCEPTION 'Expected original 500-SKU dataset; aborting';
 END IF;
 FOREACH t IN ARRAY ARRAY['sku','sales_daily','stock_daily','forecast_daily','replenishment_recommendation'] LOOP
 SELECT string_agg(format('%I',column_name), ', ' ORDER BY ordinal_position),
 string_agg(CASE WHEN column_name='sku_id' THEN 's.sku_id || ''__LOAD_'' || g.n::text' ELSE format('s.%I',column_name) END, ', ' ORDER BY ordinal_position)
 INTO cols,expr FROM information_schema.columns WHERE table_schema='public' AND table_name=t;
 EXECUTE format('INSERT INTO public.%I (%s) SELECT %s FROM public.%I s CROSS JOIN generate_series(1,9) g(n)',t,cols,expr,t);
 END LOOP;
 UPDATE import_state SET sku_count=5000,sales_rows=3650000,forecast_rows=450000,source='user_uploaded',metrics=(metrics::jsonb || '{"load_test_only":true,"metrics_copied_from_500_sku":true}'::jsonb)::json;
 IF (SELECT count(*) FROM sku) <> 5000 OR (SELECT count(*) FROM sales_daily) <> 3650000 OR (SELECT count(*) FROM forecast_daily) <> 450000 OR (SELECT count(*) FROM stock_daily) <> 5000 OR (SELECT count(*) FROM replenishment_recommendation) <> 5000 THEN RAISE EXCEPTION 'Unexpected scaled counts'; END IF;
END $$;
COMMIT;
ANALYZE;
SELECT 'sku' AS entity,count(*) FROM sku UNION ALL SELECT 'sales_daily',count(*) FROM sales_daily UNION ALL SELECT 'stock_daily',count(*) FROM stock_daily UNION ALL SELECT 'forecast_daily',count(*) FROM forecast_daily UNION ALL SELECT 'replenishment_recommendation',count(*) FROM replenishment_recommendation;
