"""Generate notebooks/sedona_geo_medallion.py (Databricks source notebook) from geo_samples.SEDONA so the SQL
shown on the blog and the SQL in the notebook never drift apart. Run: py -3.11 pipeline/geo/build_notebook.py"""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from geo_samples import SEDONA, TEXT, WEEK, DISEASE, ROOT

m = {p['slug']: p['metrics'] for p in json.loads((ROOT / 'public/data/geo_ports.json').read_text(encoding='utf-8'))['ports']}
cells = []
md = lambda t: cells.append('# MAGIC %md\n' + '\n'.join('# MAGIC ' + l for l in t.strip().splitlines()))
code = lambda t: cells.append(t.strip())

md(f"""# Geospatial medallion with Apache Sedona (Sao Paulo state)
Bronze: raw GeoJSON + Sinan slice. Silver: valid geometry, projected area, centroid, DRS. Gold: the queries behind the
Azure Maps sample ports on https://edneimendes.com.br/blog/. Disease `{DISEASE}`, epidemiological week {WEEK} (4-week window = weeks {WEEK-3}..{WEEK}).

**Cluster setup:** install `apache-sedona` (PyPI) and the Maven libraries `org.apache.sedona:sedona-spark-shaded-3.5_2.12:1.7.1`
and `org.datasyslab:geotools-wrapper:1.7.1-28.5` (match the Spark version of your runtime). Dedicated (single user) access mode.""")
code('''
BASE = "/Volumes/<catalog>/<schema>/<volume>/geo"   # folder holding municipios_sp.geojson, drs_sp.geojson, sinan_sp.json
from sedona.spark import SedonaContext
sedona = SedonaContext.create(spark)
WEEK, DISEASE = %d, "%s"
''' % (WEEK, DISEASE))
md('## 1. Bronze: files exactly as published')
code('''
sedona.read.format("geojson").option("multiLine", "true").load(f"{BASE}/municipios_sp.geojson").createOrReplaceTempView("bronze_mun")
sedona.read.format("geojson").option("multiLine", "true").load(f"{BASE}/drs_sp.geojson").createOrReplaceTempView("bronze_drs")
sedona.read.option("multiLine", "true").json(f"{BASE}/sinan_sp.json").createOrReplaceTempView("bronze_sinan")
''')
md('## 2. Silver: valid geometry, UTM area, centroid, DRS by spatial join')
code('''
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
''')
md('## 3. Gold: one query per ported sample (SQL is identical to the blog)')
checks = {
    'choropleth': "state = sedona.sql('SELECT SUM(cases4) / SUM(pop) * 1e5 AS inc FROM silver_mun').first()['inc']\nassert abs(state - %s) < 0.05, state" % m['choropleth']['state_incidence_per_100k'],
    'hull': "n = sedona.sql(\"SELECT COUNT(*) AS n FROM silver_mun WHERE st = '2'\").first()['n']\nassert n == %d, n" % m['hull']['municipalities_above_usual'],
    'merge': "a = sedona.sql('SELECT SUM(ST_Area(ST_Transform(geom, \"EPSG:4326\", \"EPSG:31983\"))) / 1e6 AS a FROM (SELECT ST_Union_Aggr(geom) AS geom FROM silver_mun_drs GROUP BY drs_id)').first()['a']\nassert abs(a - %d) < 50, a" % m['merge']['area_km2_dissolved'],
}
for slug, sql in SEDONA.items():
    md(f"### {TEXT[slug][1]} (`{slug}`)\n{TEXT[slug][3]}")
    code(f'gold_{slug} = sedona.sql("""\n{sql.rstrip(";")}\n""")\ndisplay(gold_{slug}.limit(20))')
    if slug in checks: code('# parity check against the Python (geopandas) run\n' + checks[slug])
md("## 4. Parity with the Python run\nThe asserts above compare Sedona results with the geopandas run that rendered the blog figures (same data, same week). Small differences in area come from the projection engine (GeoTools vs PROJ).")
out = pathlib.Path(ROOT / 'notebooks/sedona_geo_medallion.py')
out.write_text('# Databricks notebook source\n' + '\n\n# COMMAND ----------\n\n'.join(cells) + '\n', encoding='utf-8')
print(out, len(cells), 'cells')
