-- AgroSense · consultas analíticas (Athena sobre agrosense.lecturas_curated)
-- Filtrar siempre por fecha y predio: Athena solo lee esas particiones.

-- 1. Resumen diario por zona: temperatura mínima/máxima y humedad promedio
SELECT fecha, zona_id,
       ROUND(MIN(temperatura_c), 1)     AS temp_min,
       ROUND(MAX(temperatura_c), 1)     AS temp_max,
       ROUND(AVG(humedad_suelo_pct), 1) AS humedad_prom
FROM agrosense.lecturas_curated
WHERE predio = 'PR-001'
  AND fecha BETWEEN '2026-10-01' AND '2026-10-31'
GROUP BY fecha, zona_id
ORDER BY fecha, zona_id;

-- 2. Horas en riesgo de helada por zona (lecturas cada 1 min en temporada de heladas)
SELECT zona_id,
       COUNT(*)                     AS lecturas_bajo_2c,
       ROUND(COUNT(*) / 60.0 / 2, 1) AS horas_aprox   -- 2 sensores por zona
FROM agrosense.lecturas_curated
WHERE predio = 'PR-001'
  AND fecha BETWEEN '2026-09-01' AND '2026-10-31'
  AND temperatura_c <= 2
GROUP BY zona_id
ORDER BY lecturas_bajo_2c DESC;

-- 3. Zonas que pasaron más tiempo bajo el umbral de humedad (apoyo a la decisión de riego)
SELECT zona_id,
       ROUND(100.0 * SUM(CASE WHEN humedad_suelo_pct < 20 THEN 1 ELSE 0 END) / COUNT(*), 1)
         AS pct_lecturas_secas
FROM agrosense.lecturas_curated
WHERE predio = 'PR-001'
  AND fecha >= '2026-10-01'
GROUP BY zona_id
ORDER BY pct_lecturas_secas DESC;

-- 4. Comparación entre predios de la cartera (analista, sin datos personales)
SELECT predio,
       ROUND(AVG(humedad_suelo_pct), 1) AS humedad_prom,
       ROUND(MIN(temperatura_c), 1)     AS temp_min
FROM agrosense.lecturas_curated
WHERE fecha = '2026-10-15'
GROUP BY predio
ORDER BY temp_min;
