-- ===========================================================================
-- consultas.sql - Consultas de históricos de la Cadena de Frío (SQLite)
-- Se pueden ejecutar en cualquier cliente SQLite (DB Browser, VS Code, CLI)
-- sobre data/cadena_frio.db. El gateway expone las mismas consultas en:
--     python -m gateway.consultas <subcomando>
-- ===========================================================================

-- 1) Últimas 20 lecturas (la más reciente primero)
SELECT timestamp, temperatura, humedad, energia, puerta_abierta, diferido
FROM lecturas
ORDER BY timestamp DESC, id DESC
LIMIT 20;

-- 2) Lecturas en un rango de fechas
SELECT timestamp, temperatura, humedad, energia
FROM lecturas
WHERE timestamp BETWEEN '2026-11-30 08:00:00' AND '2026-11-30 18:00:00'
ORDER BY timestamp;

-- 3) Resumen de las últimas 24 horas y % del tiempo dentro del rango +2/+8 °C
SELECT COUNT(*)                                                    AS muestras,
       ROUND(AVG(temperatura), 2)                                  AS temp_promedio,
       MIN(temperatura)                                            AS temp_min,
       MAX(temperatura)                                            AS temp_max,
       SUM(temperatura < 2 OR temperatura > 8)                     AS fuera_de_rango,
       ROUND(100.0 * SUM(temperatura BETWEEN 2 AND 8) / COUNT(*), 1) AS pct_en_rango
FROM lecturas
WHERE timestamp >= datetime('now', 'localtime', '-24 hours');

-- 4) Promedio, mínimo y máximo por hora (informe diario de temperatura)
SELECT strftime('%Y-%m-%d %H:00', timestamp) AS hora,
       COUNT(*)                     AS muestras,
       ROUND(AVG(temperatura), 2)   AS temp_promedio,
       MIN(temperatura)             AS temp_min,
       MAX(temperatura)             AS temp_max
FROM lecturas
GROUP BY hora
ORDER BY hora DESC;

-- 5) Excursiones de temperatura con su duración y lotes afectados
SELECT id, inicio, COALESCE(fin, 'en curso') AS fin, limite,
       temp_inicio, temp_extrema,
       duracion_s, ROUND(duracion_s / 60.0, 1) AS duracion_min,
       lotes_afectados
FROM excursiones
ORDER BY inicio DESC;

-- 6) Registro de biológicos: lotes por estado y próximos a vencer
SELECT codigo, producto, cantidad, vencimiento, estado,
       CAST(julianday(vencimiento) - julianday('now', 'localtime') AS INTEGER) AS dias_para_vencer
FROM lotes
ORDER BY estado, vencimiento;

-- 7) Lotes en revisión junto con la excursión que los afectó (JOIN)
SELECT l.codigo, l.producto, l.cantidad, e.inicio, e.fin, e.temp_extrema, e.duracion_s
FROM lotes l
JOIN excursiones e ON e.id = l.excursion_id
WHERE l.estado = 'en_revision';

-- 8) Aperturas de puerta por día y cuántas superaron el tiempo máximo
SELECT date(timestamp) AS dia,
       SUM(json_extract(detalle, '$.abierta') = 1
           AND IFNULL(json_extract(detalle, '$.excedida'), 0) = 0) AS aperturas,
       SUM(IFNULL(json_extract(detalle, '$.excedida'), 0) = 1)    AS excedidas
FROM eventos
WHERE tipo = 'puerta'
GROUP BY dia
ORDER BY dia DESC;

-- 9) Historial de alertas (cambios de nivel con sus motivos)
SELECT timestamp,
       json_extract(detalle, '$.nivel')   AS nivel,
       json_extract(detalle, '$.motivos') AS motivos,
       diferido
FROM eventos
WHERE tipo = 'alerta'
ORDER BY timestamp DESC
LIMIT 50;

-- 10) Comandos ejecutados/rechazados por origen (dashboard o CLI)
SELECT origen,
       COUNT(*)                     AS total,
       SUM(estado = 'ejecutado')    AS ejecutados,
       SUM(estado = 'rechazado')    AS rechazados,
       SUM(estado = 'pendiente')    AS pendientes
FROM comandos
GROUP BY origen;

-- 11) Almacenamiento resiliente: lecturas recuperadas de la memoria local y
--     cuánto tiempo estuvieron esperando antes de llegar al gateway
SELECT timestamp   AS ocurrio,
       recibido_en AS llego,
       CAST((julianday(recibido_en) - julianday(timestamp)) * 86400 AS INTEGER) AS retraso_s,
       temperatura
FROM lecturas
WHERE diferido = 1
ORDER BY timestamp DESC;
