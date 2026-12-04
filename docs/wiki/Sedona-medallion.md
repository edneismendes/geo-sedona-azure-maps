The notebook `notebooks/sedona_geo_medallion.py` is generated from `geo_samples.SEDONA` by `pipeline/geo/build_notebook.py`, so the SQL in the post and in the notebook never drift apart.

- **Bronze:** raw GeoJSON and point tables, geometry as WKT/WKB, CRS declared.
- **Silver:** `ST_MakeValid`, reprojection to a metric CRS (SIRGAS 2000 / UTM) for measurements, spatial index (H3).
- **Gold:** aggregates per polygon or hexagon at a scale the map can bear.

Always check bounds after reprojection: millions mean metres, small numbers mean degrees.
