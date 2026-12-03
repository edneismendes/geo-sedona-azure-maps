# Databricks notebook source
# MAGIC %md
# MAGIC # Geospatial medallion with Apache Sedona (Sao Paulo state)
# MAGIC Bronze: raw GeoJSON + Sinan slice. Silver: valid geometry, projected area, centroid, DRS. Gold: the queries behind the
# MAGIC Azure Maps sample ports on https://edneimendes.com.br/blog/. Disease `dengue`, epidemiological week 12 (4-week window = weeks 9..12).
# MAGIC 
# MAGIC **Cluster setup:** install `apache-sedona==1.7.1`, `geopandas==1.0.1`, `shapely==2.0.6` and `numpy==1.26.4` (PyPI) and the Maven libraries `org.apache.sedona:sedona-spark-shaded-3.5_2.12:1.7.1`
# MAGIC and `org.datasyslab:geotools-wrapper:1.7.1-28.5` (match the Spark version of your runtime). Dedicated (single user) access mode.

# COMMAND ----------

BASE = "/Volumes/<catalog>/<schema>/<volume>/geo"   # folder holding municipios_sp.geojson, drs_sp.geojson, sinan_sp.json
from sedona.spark import SedonaContext
sedona = SedonaContext.create(spark)
WEEK, DISEASE = 12, "dengue"

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Bronze: files exactly as published

# COMMAND ----------

def read_geojson(name, view):
    """The Sedona GeoJSON reader returns one row per file (a `features` array); explode it into one row per feature."""
    raw = sedona.read.format("geojson").option("multiLine", "true").load(f"{BASE}/{name}")
    raw.createOrReplaceTempView(f"{view}_raw")
    sedona.sql(f"SELECT f.geometry AS geometry, f.properties AS properties FROM (SELECT explode(features) AS f FROM {view}_raw)").createOrReplaceTempView(view)

read_geojson("municipios_sp.geojson", "bronze_mun")
read_geojson("drs_sp.geojson", "bronze_drs")
sedona.read.option("multiLine", "true").json(f"{BASE}/sinan_sp.json").createOrReplaceTempView("bronze_sinan")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Silver: valid geometry, UTM area, centroid, DRS by spatial join

# COMMAND ----------

sedona.sql(f"""
CREATE OR REPLACE TEMP VIEW sinan_tab AS
SELECT code, name, pop,
       aggregate(slice(series.{DISEASE}, {WEEK - 3}, 4), 0L, (a, x) -> a + x) AS cases4,
       substring(usual.{DISEASE}, {WEEK}, 1) AS st
FROM bronze_sinan""")
sedona.sql("""
CREATE OR REPLACE TEMP VIEW silver_mun_base AS
SELECT substring(b.properties.CD_MUN, 1, 6) AS code, t.name, t.pop, t.cases4, t.st,
       ST_MakeValid(b.geometry) AS geom,
       ST_Area(ST_Transform(ST_MakeValid(b.geometry), 'EPSG:4326', 'EPSG:31983')) / 1e6 AS area_km2,
       ST_Transform(ST_Centroid(ST_Transform(ST_MakeValid(b.geometry), 'EPSG:4326', 'EPSG:31983')), 'EPSG:31983', 'EPSG:4326') AS centroid
FROM bronze_mun b JOIN sinan_tab t ON substring(b.properties.CD_MUN, 1, 6) = t.code""")
sedona.sql("""
CREATE OR REPLACE TEMP VIEW silver_mun AS
SELECT m.*, d.properties.DRS_ID AS drs_id, d.properties.DRS_NOME AS drs_nome
FROM silver_mun_base m LEFT JOIN bronze_drs d ON ST_Within(m.centroid, d.geometry)""")
sedona.sql("CREATE OR REPLACE TEMP VIEW silver_mun_drs AS SELECT * FROM silver_mun")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Gold: one query per ported sample (SQL is identical to the blog)

# COMMAND ----------

# MAGIC %md
# MAGIC ### Choropleth map (`choropleth`)
# MAGIC The same data with two palettes: sequential for incidence, diverging when there is a natural centre (the state rate).

# COMMAND ----------

gold_choropleth = sedona.sql("""
SELECT code, name, cases4 / pop * 1e5 AS inc,
       NTILE(6) OVER (ORDER BY cases4 / pop) AS quantile_class, geom
FROM silver_mun
""")
display(gold_choropleth.limit(20))

# COMMAND ----------

# parity check against the Python (geopandas) run
state = sedona.sql('SELECT SUM(cases4) / SUM(pop) * 1e5 AS inc FROM silver_mun').first()['inc']
assert abs(state - 472.75) < 0.05, state

# COMMAND ----------

# MAGIC %md
# MAGIC ### Statistical classification (`classes`)
# MAGIC Equal interval, quantiles, natural breaks and standard deviation draw different maps from the same data: the choice is methodological.

# COMMAND ----------

gold_classes = sedona.sql("""
-- quantiles and equal interval are plain SQL; natural breaks (Fisher-Jenks) has no Sedona function:
-- collect the column and classify with mapclassify, or approximate with NTILE.
SELECT code, cases4 / pop * 1e5 AS inc,
       NTILE(5) OVER (ORDER BY cases4 / pop) AS quantile,
       FLOOR(5 * (cases4 / pop - mn) / (mx - mn + 1e-9)) AS equal_interval
FROM silver_mun CROSS JOIN (SELECT MIN(cases4 / pop) mn, MAX(cases4 / pop) mx FROM silver_mun)
""")
display(gold_classes.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Data-driven bubbles (`bubble`)
# MAGIC Size and colour carry two different variables (cases and incidence).

# COMMAND ----------

gold_bubble = sedona.sql("""
SELECT name, centroid, cases4, cases4 / pop * 1e5 AS inc
FROM silver_mun
ORDER BY cases4 DESC;   -- draw order: big bubbles first
""")
display(gold_bubble.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Weighted heat map (`heat`)
# MAGIC Kernel density over centroids weighted by cases. At scale, bin into H3 first and smooth the bins.

# COMMAND ----------

gold_heat = sedona.sql("""
-- Sedona has no kernel density function: export weighted points, then smooth.
-- At scale, bin first (H3), then smooth the bins.
SELECT ST_X(centroid) AS lon, ST_Y(centroid) AS lat, cases4 AS weight FROM silver_mun
""")
display(gold_heat.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Aggregates on H3 cells (`cluster`)
# MAGIC Uses the Databricks built-in `h3_longlatash3`: on Databricks Runtime, Sedona's `ST_H3CellIDs` fails with a `NoSuchMethodError` because the runtime ships an older H3 jar. Outside Databricks, `ST_H3CellIDs(centroid, 3, false)` is the equivalent. Each cell recomputes incidence as summed cases over summed population, not as the average of rates.

# COMMAND ----------

gold_cluster = sedona.sql("""
SELECT cell, SUM(cases4) AS cases, SUM(pop) AS pop, COUNT(*) AS municipalities,
       SUM(cases4) / SUM(pop) * 1e5 AS inc
FROM (SELECT h3_longlatash3(ST_X(centroid), ST_Y(centroid), 3) AS cell, cases4, pop FROM silver_mun)
GROUP BY cell
""")
display(gold_cluster.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Hexagon binning (`grid`)
# MAGIC Discretising space into hexagons summarises millions of points without point-by-point statistics.

# COMMAND ----------

gold_grid = sedona.sql("""
SELECT cell, SUM(cases4) AS cases
FROM (SELECT h3_longlatash3(ST_X(centroid), ST_Y(centroid), 4) AS cell, cases4 FROM silver_mun)
GROUP BY cell;   -- draw the hexagon with the h3 library (cell_to_boundary)
""")
display(gold_grid.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Voronoi diagram (`voronoi`)
# MAGIC Each cell is the area closer to one municipal seat than to any other, clipped to the state boundary.

# COMMAND ----------

gold_voronoi = sedona.sql("""
WITH v AS (
  SELECT explode(ST_Dump(ST_VoronoiPolygons(ST_Collect(collect_list(centroid))))) AS cell FROM silver_mun),
 sp AS (SELECT ST_Union_Aggr(geom) AS boundary FROM silver_mun)
SELECT ST_Intersection(v.cell, sp.boundary) AS cell FROM v CROSS JOIN sp
""")
display(gold_voronoi.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Distance rings (`rings`)
# MAGIC Buffers computed in metres (UTM), so each ring is a true circle on the ground.

# COMMAND ----------

gold_rings = sedona.sql("""
SELECT m.name, ST_DistanceSphere(c.pt, m.centroid) / 1000 AS km,
       CASE WHEN ST_DistanceSphere(c.pt, m.centroid) < 50000 THEN '0-50'
            WHEN ST_DistanceSphere(c.pt, m.centroid) < 100000 THEN '50-100'
            WHEN ST_DistanceSphere(c.pt, m.centroid) < 200000 THEN '100-200'
            WHEN ST_DistanceSphere(c.pt, m.centroid) < 400000 THEN '200-400' ELSE '400+' END AS ring
FROM silver_mun m CROSS JOIN (SELECT ST_Point(-46.6333, -23.5505) AS pt) c
""")
display(gold_rings.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Nearest neighbours (`nearest`)
# MAGIC Spherical distance between centroids and the 8 closest to the highest-incidence municipality.

# COMMAND ----------

gold_nearest = sedona.sql("""
SELECT * FROM (
  SELECT a.name, b.name AS neighbor, ST_DistanceSphere(a.centroid, b.centroid) / 1000 AS km,
         ROW_NUMBER() OVER (PARTITION BY a.code ORDER BY ST_DistanceSphere(a.centroid, b.centroid)) AS rn
  FROM silver_mun a JOIN silver_mun b ON a.code <> b.code)
WHERE rn <= 8
""")
display(gold_nearest.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Convex hull (`hull`)
# MAGIC Outlines where the above-usual municipalities concentrate in each DRS.

# COMMAND ----------

gold_hull = sedona.sql("""
SELECT drs_id, ST_ConvexHull(ST_Collect(collect_list(centroid))) AS hull, COUNT(*) AS n
FROM silver_mun WHERE st = '2'
GROUP BY drs_id HAVING COUNT(*) >= 3
""")
display(gold_hull.limit(20))

# COMMAND ----------

# parity check against the Python (geopandas) run
n = sedona.sql("SELECT COUNT(*) AS n FROM silver_mun WHERE st = '2'").first()['n']
assert n == 438, n

# COMMAND ----------

# MAGIC %md
# MAGIC ### Merge polygons (`merge`)
# MAGIC Union of municipalities by DRS; the dissolved area matches the official DRS file.

# COMMAND ----------

gold_merge = sedona.sql("""
SELECT drs_id, drs_nome, ST_Union_Aggr(geom) AS geom, ST_PointOnSurface(ST_Union_Aggr(geom)) AS label_pt
FROM silver_mun_drs
GROUP BY drs_id, drs_nome
""")
display(gold_merge.limit(20))

# COMMAND ----------

# parity check against the Python (geopandas) run
a = sedona.sql('SELECT SUM(ST_Area(ST_Transform(geom, "EPSG:4326", "EPSG:31983"))) / 1e6 AS a FROM (SELECT ST_Union_Aggr(geom) AS geom FROM silver_mun_drs GROUP BY drs_id)').first()['a']
assert abs(a - 249120) < 50, a

# COMMAND ----------

# MAGIC %md
# MAGIC ### GeoJSON optimizer (`simplify`)
# MAGIC Topology-preserving simplification: fewer vertices and a smaller file with the drawing still readable.

# COMMAND ----------

gold_simplify = sedona.sql("""
SELECT code, ST_NPoints(geom) AS vertices_before,
       ST_NPoints(ST_SimplifyPreserveTopology(geom, 0.004)) AS vertices_after,
       ST_AsGeoJSON(ST_ReducePrecision(ST_SimplifyPreserveTopology(geom, 0.004), 5)) AS geojson
FROM silver_mun
""")
display(gold_simplify.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Flow lines (`flow`)
# MAGIC Curved lines with data-driven width. The geometry is illustrative, not patient flows.

# COMMAND ----------

gold_flow = sedona.sql("""
SELECT b.name, b.cases4, ST_MakeLine(c.pt, b.centroid) AS line
FROM (SELECT * FROM silver_mun ORDER BY cases4 DESC LIMIT 25) b
CROSS JOIN (SELECT ST_Point(-46.6333, -23.5505) AS pt) c;   -- curve it client-side (Bezier)
""")
display(gold_flow.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ### Geodesic circle and CRS (`circle`)
# MAGIC A 100 km buffer in degrees gets the area wrong; in UTM the circle is right. The lesson: check the CRS before measuring.

# COMMAND ----------

gold_circle = sedona.sql("""
SELECT ST_Transform(
         ST_Buffer(ST_Transform(ST_Point(-46.6333, -23.5505), 'EPSG:4326', 'EPSG:31983'), 100000),
         'EPSG:31983', 'EPSG:4326') AS circle_100km;   -- buffer in metres, then back to lon/lat
""")
display(gold_circle.limit(20))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Parity with the Python run
# MAGIC The asserts above compare Sedona results with the geopandas run that rendered the blog figures (same data, same week). Small differences in area come from the projection engine (GeoTools vs PROJ).
