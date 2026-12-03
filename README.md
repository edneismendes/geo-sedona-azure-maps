# Geospatial intelligence: Apache Sedona and Azure Maps in Python

Two posts with code:

- **A medallion architecture for geospatial data with Apache Sedona** (`blog/sedona-medalhao/`): Bronze, Silver and Gold for polygons and points, with a Databricks notebook in `notebooks/sedona_geo_medallion.py`.
- **Azure Maps samples re-done in Python** (`blog/azure-maps-em-python/`): a catalog of maps (choropleth, bubbles, heat, H3, Voronoi, buffers and more) rendered with GeoPandas, Shapely and Matplotlib over open health data from São Paulo State.

**Live demo:** [https://edneimendes.com.br/blog/](https://edneimendes.com.br/blog/)

## Quick start (pages)

```bash
npm install
npm run dev     # open http://localhost:5173/blog/
```

## Rebuild the figures and the catalog

```bash
pip install -r pipeline/geo/requirements.txt
python pipeline/geo/geo_samples.py       # renders public/blog/img/*.png and public/data/geo_ports.json
git clone https://github.com/Azure-Samples/AzureMapsCodeSamples ../azmaps-samples
python pipeline/geo/build_catalog.py --repo ../azmaps-samples   # metadata index in public/data/azmaps_samples.json (MIT)
python pipeline/geo/build_notebook.py    # regenerates the Sedona notebook
```

The meshes in `public/data/geo/` (GeoJSON and TopoJSON for municipalities, DRS, RRAS and Health Regions of São Paulo State) are unions of the IBGE municipal mesh.

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first; every change reaches `master` through a pull request reviewed by the maintainer. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md) and report vulnerabilities as described in [SECURITY.md](SECURITY.md).

More detail lives in the [wiki](https://github.com/edneismendes/geo-sedona-azure-maps/wiki).

## License

[MIT](LICENSE) © Ednei Mendes · [edneimendes.com.br](https://edneimendes.com.br)
