`pipeline/geo/geo_samples.py` has one `port_*` function per Azure Maps sample. Each takes the Silver/Gold tables, draws a map with Matplotlib and returns a few metrics. Outputs: `public/blog/img/<slug>.png`, `public/data/geo_ports.json`, `pipeline/geo/ported.json`.

`pipeline/geo/build_catalog.py` indexes every sample of Azure-Samples/AzureMapsCodeSamples (MIT): only metadata (title, description, keywords, link) is kept; the original code stays upstream.
