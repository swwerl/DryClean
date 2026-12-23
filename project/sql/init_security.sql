-- Выполняется командой `flask init-db` после создания таблиц.

-- 1. Журналы только для добавления: запрет UPDATE / DELETE / TRUNCATE
CREATE OR REPLACE FUNCTION forbid_log_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION USING MESSAGE = 'Журнал предназначен только для добавления записей (' || TG_TABLE_NAME || ')';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_movement_log_row ON movement_log;
CREATE TRIGGER trg_movement_log_row BEFORE UPDATE OR DELETE ON movement_log
    FOR EACH ROW EXECUTE FUNCTION forbid_log_change();
DROP TRIGGER IF EXISTS trg_movement_log_truncate ON movement_log;
CREATE TRIGGER trg_movement_log_truncate BEFORE TRUNCATE ON movement_log
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_log_change();

DROP TRIGGER IF EXISTS trg_audit_log_row ON audit_log;
CREATE TRIGGER trg_audit_log_row BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION forbid_log_change();
DROP TRIGGER IF EXISTS trg_audit_log_truncate ON audit_log;
CREATE TRIGGER trg_audit_log_truncate BEFORE TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION forbid_log_change();

-- 2. Обезличенные представления для Yandex DataLens (ПДн отсутствуют)
CREATE OR REPLACE VIEW v_orders_analytics AS
SELECT o.id                                   AS order_id,
       o.status,
       o.delivery_method,
       o.total,
       o.created_at::date                     AS created_date,
       date_trunc('month', o.created_at)::date AS created_month,
       (SELECT count(*) FROM order_items i WHERE i.order_id = o.id) AS items_count,
       (o.courier_id IS NOT NULL)             AS has_courier
FROM orders o;

CREATE OR REPLACE VIEW v_services_analytics AS
SELECT s.category,
       s.name        AS service,
       count(*)      AS items,
       sum(i.price)  AS revenue
FROM order_items i
JOIN services s ON s.id = i.service_id
JOIN orders   o ON o.id = i.order_id
WHERE o.status <> 'cancelled'
GROUP BY s.category, s.name;

CREATE OR REPLACE VIEW v_stage_durations AS
SELECT order_id,
       from_stage AS stage,
       EXTRACT(EPOCH FROM (created_at - lag(created_at) OVER (PARTITION BY order_id ORDER BY id))) / 3600.0
           AS hours_in_stage
FROM movement_log;
