CREATE VIEW IF NOT EXISTS v_orders AS
SELECT o.id AS "Заказ", c.full_name AS "Клиент", COALESCE(k.full_name,'—') AS "Курьер",
o.status AS "Этап", o.delivery_method AS "Доставка", o.total AS "Сумма", o.created_at AS "Создан"
FROM orders o JOIN users c ON c.id=o.client_id LEFT JOIN users k ON k.id=o.courier_id;

CREATE VIEW IF NOT EXISTS v_couriers AS
SELECT u.id, u.full_name AS "Курьер", u.active AS "Активен", COUNT(o.id) AS "Открытые заказы"
FROM users u LEFT JOIN orders o ON o.courier_id=u.id AND o.status NOT IN ('cancelled','delivered')
WHERE u.role='courier' GROUP BY u.id;

CREATE VIEW IF NOT EXISTS v_transfers AS
SELECT m.order_id AS "Заказ", m.created_at AS "Дата", u.full_name AS "Сотрудник", m.note AS "Изменение"
FROM movement_log m JOIN users u ON u.id=m.actor_id WHERE m.note LIKE 'Смена курьера%' ORDER BY m.id DESC;
