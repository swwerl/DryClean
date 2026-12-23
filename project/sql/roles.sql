-- Выполняется администратором СУБД вручную (один раз).
CREATE ROLE dryclean_app LOGIN PASSWORD 'ЗАМЕНИТЬ_СИЛЬНЫЙ_ПАРОЛЬ';
CREATE DATABASE dryclean OWNER dryclean_app ENCODING 'UTF8';

-- после `flask init-db`: лишаем приложение права менять журналы
REVOKE UPDATE, DELETE, TRUNCATE ON movement_log, audit_log FROM dryclean_app;

-- учётная запись для Yandex DataLens: только чтение обезличенных представлений
CREATE ROLE datalens_ro LOGIN PASSWORD 'ЗАМЕНИТЬ_ДРУГОЙ_СИЛЬНЫЙ_ПАРОЛЬ';
GRANT CONNECT ON DATABASE dryclean TO datalens_ro;
GRANT USAGE ON SCHEMA public TO datalens_ro;
GRANT SELECT ON v_orders_analytics, v_services_analytics, v_stage_durations TO datalens_ro;
