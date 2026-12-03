"""Azure Maps code samples, re-done as a geospatial data pipeline rendered in Python.

Each `port_*` function takes the Silver/Gold tables (`G`), draws one map with matplotlib and returns a few
metrics. The Apache Sedona SQL that does the same data treatment on Spark lives in SEDONA[<slug>] and in
notebooks/sedona_geo_medallion.py. Run:  py -3.11 pipeline/geo/geo_samples.py
Outputs: public/blog/img/<slug>.png, public/data/geo_ports.json, pipeline/geo/ported.json
"""
import inspect, json, pathlib, sys
import warnings
warnings.filterwarnings('ignore')

import geopandas as gpd, h3, matplotlib
import mapclassify as mc, numpy as np, pandas as pd, shapely
matplotlib.use('Agg')
import matplotlib.colors as mcolors
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPoly
from pyproj import Geod
from scipy.ndimage import gaussian_filter
from shapely.geometry import MultiPoint, Point, Polygon

ROOT = pathlib.Path(__file__).resolve().parents[2]
GEO = ROOT / 'public/data/geo'
IMG = ROOT / 'public/blog/img'
DISEASE, WEEK = 'dengue', 12          # epidemiological week 12 (4-week window = weeks 9..12)
BG, FG, MUTED, ACC = '#0b0d14', '#eef1f8', '#9aa3b8', '#22d3ee'
CAPITAL = (-46.6333, -23.5505)          # Sao Paulo city, lon/lat
GEOD = Geod(ellps='WGS84')


# ---------------------------------------------------------------- Bronze -> Silver -> Gold tables
def load():
    """Bronze: raw GeoJSON + Sinan slice. Silver: valid geometry, UTM area, centroid. Gold: incidence, DRS."""
    mun = gpd.read_file(GEO / 'municipios_sp.geojson').set_crs(4326, allow_override=True)
    drs = gpd.read_file(GEO / 'drs_sp.geojson').set_crs(4326, allow_override=True)
    rras = gpd.read_file(GEO / 'rras_sp.geojson').set_crs(4326, allow_override=True)
    sinan = json.loads((ROOT / 'public/data/sinan_sp.json').read_text(encoding='utf-8'))
    tab = pd.DataFrame([{'code': r['code'], 'name': r['name'], 'pop': r['pop'],
                         'cases4': sum(r['series'][DISEASE][WEEK - 4:WEEK]), 'cases1': r['series'][DISEASE][WEEK - 1],
                         'prev1': r['series'][DISEASE][WEEK - 2], 'st': (r['usual'][DISEASE][WEEK - 1])} for r in sinan])
    mun['code'] = mun['CD_MUN'].str[:6]
    mun = mun.merge(tab, on='code', how='inner')
    mun['geometry'] = shapely.make_valid(mun.geometry.values)                     # ST_MakeValid
    utm = mun.to_crs(31983)                                                         # ST_Transform -> SIRGAS 2000 / UTM 23S
    mun['area_km2'] = utm.area / 1e6                                                # ST_Area
    c = utm.centroid.to_crs(4326)                                                   # ST_Centroid in a projected CRS
    mun['lon'], mun['lat'] = c.x.values, c.y.values
    mun['inc'] = mun['cases4'] / mun['pop'] * 1e5
    pts = gpd.GeoDataFrame(mun[['code']], geometry=gpd.points_from_xy(mun.lon, mun.lat), crs=4326)
    j = gpd.sjoin(pts, drs[['DRS_ID', 'DRS_NOME', 'geometry']], predicate='within', how='left').drop_duplicates('code')   # ST_Within
    mun = mun.merge(j[['code', 'DRS_ID', 'DRS_NOME']], on='code', how='left')
    return type('G', (), {'mun': mun, 'drs': drs, 'rras': rras, 'sp': mun.geometry.union_all(),
                          'pts': gpd.GeoDataFrame(mun, geometry=gpd.points_from_xy(mun.lon, mun.lat), crs=4326)})


# ---------------------------------------------------------------- drawing helpers
def canvas(n=1, w=6.6, h=5.8):
    fig, axes = plt.subplots(1, n, figsize=(w * n, h), facecolor=BG)
    axes = np.atleast_1d(axes)
    for ax in axes:
        ax.set_facecolor(BG); ax.set_axis_off(); ax.set_aspect('equal')
    return fig, axes


def title(ax, t, sub=None):
    ax.set_title(t, color=FG, fontsize=11, loc='left', pad=8)
    if sub: ax.text(0, -0.02, sub, transform=ax.transAxes, color=MUTED, fontsize=8, va='top')


def outline(ax, g, lw=0.7):
    g.drs.boundary.plot(ax=ax, color='#ffffff', linewidth=lw, alpha=0.35)


def legend_title(ax):
    if ax.get_legend(): ax.get_legend().get_title().set_color(FG)


def save(fig, slug):
    IMG.mkdir(parents=True, exist_ok=True)
    fig.savefig(IMG / f'{slug}.png', dpi=105, facecolor=BG, bbox_inches='tight', pad_inches=0.15)
    plt.close(fig)


# ---------------------------------------------------------------- ports (one per family of samples)
def port_choropleth(G):
    fig, axes = canvas(2)
    m = G.mun
    m.plot(ax=axes[0], column='inc', scheme='Quantiles', k=6, cmap='YlOrRd', linewidth=0.05, edgecolor=BG,
           legend=True, legend_kwds={'fontsize': 7, 'labelcolor': FG, 'frameon': False, 'loc': 'lower left', 'title': 'cases / 100k'})
    legend_title(axes[0])
    title(axes[0], 'Incidence, 6 quantile classes (sequential)', 'No natural centre: one direction, so a sequential ramp is honest')
    state = m['cases4'].sum() / m['pop'].sum() * 1e5
    ratio = np.log2((m['inc'] + 1) / (state + 1))
    lim = float(np.nanpercentile(np.abs(ratio), 97))
    m.assign(r=ratio).plot(ax=axes[1], column='r', cmap='RdBu_r', norm=mcolors.TwoSlopeNorm(0, -lim, lim), linewidth=0.05, edgecolor=BG)
    title(axes[1], 'Distance from the state rate (diverging)', f'Centre = state incidence {state:.1f}/100k; red above, blue below')
    for ax in axes: outline(ax, G)
    save(fig, 'choropleth')
    return {'municipalities': len(m), 'state_incidence_per_100k': round(state, 2), 'above_state_rate': int((m['inc'] > state).sum())}


def port_classes(G):
    fig, axes = canvas(4, w=4.4, h=4.2)
    out = {}
    for ax, (scheme, name) in zip(axes, [('EqualInterval', 'Equal interval'), ('Quantiles', 'Quantiles'),
                                         ('NaturalBreaks', 'Natural breaks (Fisher-Jenks)'), ('StdMean', 'Standard deviation')]):
        cls = getattr(mc, scheme)(G.mun['inc'], **({} if scheme == 'StdMean' else {'k': 5}))
        G.mun.plot(ax=ax, column='inc', scheme=scheme, **({} if scheme == 'StdMean' else {'k': 5}), cmap='viridis', linewidth=0.03, edgecolor=BG)
        title(ax, name); out[scheme] = [int(x) for x in np.bincount(cls.yb)]
    save(fig, 'classes')
    return {'municipalities_per_class': out}


def port_bubble(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    G.mun.boundary.plot(ax=ax, color='#ffffff', linewidth=0.1, alpha=0.2)
    p = G.pts.sort_values('cases4', ascending=False)
    sc = ax.scatter(p.lon, p.lat, s=np.sqrt(p.cases4.clip(lower=0)) * 9 + 2, c=p.inc, cmap='plasma', alpha=0.75, edgecolors='white', linewidths=0.3,
                    vmin=0, vmax=float(p.inc.quantile(0.98)))
    cb = fig.colorbar(sc, ax=ax, shrink=0.5, pad=0.01); cb.ax.tick_params(colors=MUTED, labelsize=7); cb.set_label('cases / 100k (4 wk)', color=MUTED, fontsize=8)
    title(ax, 'Bubble size = cases, colour = incidence', 'Data-driven bubbles: two properties, two visual channels')
    save(fig, 'bubble')
    top = p.iloc[0]
    return {'largest_bubble': top['name'], 'cases_4wk': int(top['cases4'])}


def port_heat(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    x0, y0, x1, y1 = G.sp.bounds
    nx, ny = 360, 280
    H, xe, ye = np.histogram2d(G.pts.lon, G.pts.lat, bins=[nx, ny], range=[[x0, x1], [y0, y1]], weights=G.pts.cases4)
    Z = gaussian_filter(H.T, sigma=7)
    X, Y = np.meshgrid((xe[:-1] + xe[1:]) / 2, (ye[:-1] + ye[1:]) / 2)
    Z = np.where(shapely.contains_xy(G.sp, X, Y), Z, np.nan)
    ax.imshow(Z, extent=[x0, x1, y0, y1], origin='lower', cmap='inferno', alpha=0.95, vmin=0)
    G.drs.boundary.plot(ax=ax, color='#ffffff', linewidth=0.5, alpha=0.4)
    title(ax, 'Weighted heat map of cases', 'Kernel density over municipality centroids, weight = cases in 4 weeks')
    save(fig, 'heat')
    return {'peak_density_cells': int(np.nanargmax(Z) % nx), 'total_cases_4wk': int(G.pts.cases4.sum())}


def hex_table(G, res):
    d = G.pts[['lon', 'lat', 'cases4', 'pop']].copy()
    d['cell'] = [h3.latlng_to_cell(y, x, res) for x, y in zip(d.lon, d.lat)]
    t = d.groupby('cell').agg(cases=('cases4', 'sum'), pop=('pop', 'sum'), n=('cell', 'size')).reset_index()
    t['inc'] = t.cases / t['pop'] * 1e5
    t['geometry'] = [Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(c)]) for c in t.cell]
    return gpd.GeoDataFrame(t, geometry='geometry', crs=4326)


def port_cluster(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    t = hex_table(G, 3)
    t.plot(ax=ax, column='inc', cmap='magma_r', linewidth=0.3, edgecolor=BG, legend=True,
           legend_kwds={'shrink': 0.5, 'label': 'avg incidence / 100k'})
    G.drs.boundary.plot(ax=ax, color='#ffffff', linewidth=0.4, alpha=0.35)
    for _, r in t.nlargest(8, 'cases').iterrows():
        c = r.geometry.centroid; ax.text(c.x, c.y, str(int(r.cases)), color='white', fontsize=7, ha='center', va='center')
    title(ax, 'Cluster aggregates on H3 cells (res 3)', 'Each cell sums cases and recomputes incidence from the summed population')
    save(fig, 'cluster')
    return {'cells': len(t), 'municipalities_per_cell_max': int(t.n.max())}


def port_grid(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    t = hex_table(G, 4)
    t.plot(ax=ax, column='cases', cmap='viridis', scheme='NaturalBreaks', k=6, linewidth=0.2, edgecolor=BG, legend=True,
           legend_kwds={'fontsize': 7, 'labelcolor': FG, 'frameon': False, 'loc': 'lower left', 'title': 'cases (4 wk)'})
    G.drs.boundary.plot(ax=ax, color='#ffffff', linewidth=0.4, alpha=0.3)
    legend_title(ax)
    title(ax, 'Data binning with H3 hexagons (res 4)', 'Same trick Uber uses: summarise per hexagon instead of per point')
    save(fig, 'grid')
    return {'hexagons': len(t), 'cases_in_densest_hexagon': int(t.cases.max())}


def port_voronoi(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    cells = shapely.voronoi_polygons(MultiPoint(list(zip(G.pts.lon, G.pts.lat))))
    v = gpd.GeoDataFrame(geometry=list(cells.geoms), crs=4326)
    v['geometry'] = v.geometry.intersection(G.sp)
    v = gpd.sjoin(v, G.pts[['name', 'inc', 'geometry']], predicate='contains', how='left')
    v.plot(ax=ax, column='inc', cmap='YlGnBu', linewidth=0.15, edgecolor=BG, scheme='Quantiles', k=6)
    ax.scatter(G.pts.lon, G.pts.lat, s=1.5, color='white', alpha=0.6)
    title(ax, 'Voronoi (Thiessen) cells clipped to the state', 'Each cell = area closer to one municipality seat than to any other')
    save(fig, 'voronoi')
    return {'cells': int(len(v)), 'clipped_area_km2': round(float(v.to_crs(31983).area.sum() / 1e6))}


def port_rings(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    d = np.array([GEOD.inv(CAPITAL[0], CAPITAL[1], x, y)[2] / 1000 for x, y in zip(G.pts.lon, G.pts.lat)])
    G.pts['km'] = d
    bins = [0, 50, 100, 200, 400, 2000]
    G.pts['ring'] = pd.cut(G.pts.km, bins, labels=['0-50', '50-100', '100-200', '200-400', '400+'])
    cmap = plt.get_cmap('cool')
    G.mun.assign(ring=G.pts['ring'].cat.codes.values).plot(ax=ax, column='ring', cmap='cool', linewidth=0.05, edgecolor=BG, alpha=0.9)
    cap = gpd.GeoSeries([Point(CAPITAL)], crs=4326).to_crs(31983)
    for r in (50, 100, 200, 400):
        gpd.GeoSeries([cap.iloc[0].buffer(r * 1000)], crs=31983).to_crs(4326).boundary.plot(ax=ax, color='white', linewidth=0.6, linestyle='--')
    ax.scatter(*CAPITAL, color='white', s=30, zorder=5)
    title(ax, 'Concentric distance rings from the capital', 'Buffers drawn in UTM metres, so every ring is a true circle on the ground')
    save(fig, 'rings')
    return {'municipalities_per_ring_km': {str(k): int(v) for k, v in G.pts.groupby('ring', observed=True).size().items()}}


def port_nearest(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    G.mun.boundary.plot(ax=ax, color='#ffffff', linewidth=0.1, alpha=0.2)
    top = G.pts[G.pts.cases4 >= 5].nlargest(1, 'inc').iloc[0]
    d = np.array([GEOD.inv(top.lon, top.lat, x, y)[2] / 1000 for x, y in zip(G.pts.lon, G.pts.lat)])
    near = G.pts.assign(km=d).sort_values('km').iloc[1:9]
    for _, r in near.iterrows():
        ax.plot([top.lon, r.lon], [top.lat, r.lat], color=ACC, linewidth=1.2, alpha=0.9)
        ax.annotate(r['name'], (r.lon, r.lat), color=FG, fontsize=7, xytext=(3, 3), textcoords='offset points')
    ax.scatter(near.lon, near.lat, s=25, color='white', zorder=4); ax.scatter(top.lon, top.lat, s=120, color='#fb7185', zorder=5)
    ax.set_xlim(top.lon - 1.1, top.lon + 1.1); ax.set_ylim(top.lat - 0.9, top.lat + 0.9)
    title(ax, f'8 nearest municipalities to {top["name"]}', f'{top["name"]} has the highest 4-week incidence (>=5 cases): {top.inc:.0f}/100k')
    save(fig, 'nearest')
    return {'focus': top['name'], 'nearest_km': [round(float(k), 1) for k in near.km]}


def port_hull(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    G.mun.plot(ax=ax, color='#1b2036', linewidth=0.05, edgecolor=BG)
    above = G.pts[G.pts.st == '2']
    n = 0
    for _, grp in above.groupby('DRS_ID'):
        if len(grp) >= 3:
            h = MultiPoint(list(zip(grp.lon, grp.lat))).convex_hull
            gpd.GeoSeries([h], crs=4326).plot(ax=ax, facecolor='#fb7185', alpha=0.18, edgecolor='#fb7185', linewidth=1)
            n += 1
    ax.scatter(above.lon, above.lat, s=8, color='#fb7185', alpha=0.9)
    outline(ax, G)
    title(ax, 'Convex hull of municipalities above the usual range, per DRS', 'The hull outlines where the excess is concentrated')
    save(fig, 'hull')
    return {'municipalities_above_usual': int(len(above)), 'hulls': n}


def port_merge(G):
    fig, axes = canvas(2)
    dis = G.mun.dissolve(by='DRS_ID', as_index=False)                                  # ST_Union_Aggr
    G.mun.plot(ax=axes[0], color='#1b2036', edgecolor='#394063', linewidth=0.12)
    title(axes[0], f'{len(G.mun)} municipalities')
    dis.plot(ax=axes[1], column='DRS_ID', cmap='tab20', linewidth=0.6, edgecolor=BG)
    dis['lp'] = dis.geometry.representative_point()                                    # ST_PointOnSurface
    for _, r in dis.iterrows():
        axes[1].annotate(r.DRS_NOME if isinstance(r.DRS_NOME, str) else '', (r.lp.x, r.lp.y), color='white', fontsize=6, ha='center')
    title(axes[1], f'Dissolved into {len(dis)} DRS, labels at a point on surface', 'Union of the municipalities that fall in each DRS')
    save(fig, 'merge')
    ref = G.drs.to_crs(31983).area.sum() / 1e6
    return {'drs': int(len(dis)), 'area_km2_dissolved': round(float(dis.to_crs(31983).area.sum() / 1e6)), 'area_km2_drs_file': round(float(ref))}


def port_simplify(G):
    fig, axes = canvas(3, w=4.8, h=4.6)
    x, y = CAPITAL
    out = {}
    for ax, tol in zip(axes, (0, 0.004, 0.02)):
        g = G.mun.copy()
        if tol: g['geometry'] = g.geometry.simplify(tol, preserve_topology=True)           # ST_SimplifyPreserveTopology
        g.plot(ax=ax, color='#1b2036', edgecolor=ACC, linewidth=0.3)
        ax.set_xlim(x - 0.6, x + 0.6); ax.set_ylim(y - 0.5, y + 0.5)
        size = len(g.to_json(drop_id=True)) / 1024
        title(ax, 'original' if not tol else f'tolerance {tol} deg', f'{size:,.0f} KB as GeoJSON, {shapely.get_num_coordinates(g.geometry.values).sum():,} vertices')
        out[str(tol)] = {'kb': round(size), 'vertices': int(shapely.get_num_coordinates(g.geometry.values).sum())}
    save(fig, 'simplify')
    return out


def port_flow(G):
    fig, (ax,) = canvas(1, w=8, h=6.4)
    G.mun.boundary.plot(ax=ax, color='#ffffff', linewidth=0.1, alpha=0.2)
    top = G.pts.nlargest(25, 'cases4')
    lw = np.sqrt(top.cases4.values); lw = 0.6 + 3.5 * lw / lw.max()
    for (_, r), w in zip(top.iterrows(), lw):
        t = np.linspace(0, 1, 24)
        mx, my = (CAPITAL[0] + r.lon) / 2, (CAPITAL[1] + r.lat) / 2 + 0.25 * abs(r.lon - CAPITAL[0])
        px = (1 - t) ** 2 * CAPITAL[0] + 2 * (1 - t) * t * mx + t ** 2 * r.lon
        py = (1 - t) ** 2 * CAPITAL[1] + 2 * (1 - t) * t * my + t ** 2 * r.lat
        ax.plot(px, py, color='#a78bfa', linewidth=w, alpha=0.55, solid_capstyle='round')
    ax.scatter(top.lon, top.lat, s=10, color='white', zorder=4); ax.scatter(*CAPITAL, s=60, color='#fb7185', zorder=5)
    title(ax, 'Curved flow lines from the capital', 'Width = cases in the destination municipality (25 largest). Illustrative geometry, not patient flows.')
    save(fig, 'flow')
    return {'lines': len(top), 'widest_destination': top.iloc[0]['name']}


def port_circle(G):
    fig, axes = canvas(2, w=6, h=5.6)
    lon, lat = CAPITAL
    naive = Point(lon, lat).buffer(100 / 111.32)                                      # "100 km" as degrees: wrong
    true = gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(31983).buffer(100_000).to_crs(4326).iloc[0]
    for ax, crs, name in zip(axes, (4326, 3857), ('EPSG:4326 (degrees)', 'EPSG:3857 (Web Mercator)')):
        G.drs.to_crs(crs).boundary.plot(ax=ax, color='#ffffff', linewidth=0.3, alpha=0.3)
        gpd.GeoSeries([naive], crs=4326).to_crs(crs).boundary.plot(ax=ax, color='#fb7185', linewidth=1.4)
        gpd.GeoSeries([true], crs=4326).to_crs(crs).boundary.plot(ax=ax, color=ACC, linewidth=1.4)
        title(ax, name, 'blue = true 100 km circle (UTM buffer), red = naive buffer in degrees')
    save(fig, 'circle')
    a_true = gpd.GeoSeries([true], crs=4326).to_crs(31983).area.iloc[0] / 1e6
    a_naive = gpd.GeoSeries([naive], crs=4326).to_crs(31983).area.iloc[0] / 1e6
    return {'true_area_km2': round(float(a_true)), 'naive_area_km2': round(float(a_naive)), 'error_pct': round(float((a_naive / a_true - 1) * 100), 1)}


PORTS = [port_choropleth, port_classes, port_bubble, port_heat, port_cluster, port_grid, port_voronoi, port_rings,
         port_nearest, port_hull, port_merge, port_simplify, port_flow, port_circle]

# Which Azure Maps sample each port re-does (ids from public/data/azmaps_samples.json)
SAMPLES = {
    'choropleth': ['demos-create-a-choropleth-map', 'polygons-extruded-choropleth-map'],
    'classes': ['demos-data-driven-styling'],
    'bubble': ['bubble-layer-bubble-layer-options', 'bubble-layer-data-driven-bubble-layer-styling'],
    'heat': ['heat-map-layer-weighted-heat-map-layer', 'heat-map-layer-simple-heat-map-layer', 'heat-map-layer-heat-map-layer-options'],
    'cluster': ['bubble-layer-cluster-aggregates', 'bubble-layer-cluster-aggregate-average-values', 'bubble-layer-point-clusters-in-bubble-layer'],
    'grid': ['polygons-gridded-data-source-options', 'polygons-extruded-gridded-data-source', 'spatial-math-data-binning-points-with-turfjs'],
    'voronoi': ['spatial-analysis-voronoi-diagram-analysis'],
    'rings': ['spatial-math-calculate-concentric-isochrones'],
    'nearest': ['spatial-analysis-calculate-nearest-locations', 'spatial-math-get-closest-point-to-position'],
    'hull': ['spatial-math-calculate-a-convex-hull', 'spatial-math-display-cluster-area-with-convex-hull'],
    'merge': ['spatial-math-merge-two-polygons-together', 'polygons-polygon-labels-calculated'],
    'simplify': ['geospatial-files-geojson-file-optimizer', 'geospatial-files-add-topojson-data-to-the-map', 'demos-large-geojson-files'],
    'flow': ['line-layer-data-driven-stroke-gradient', 'spatial-math-curved-lines'],
    'circle': ['polygons-mercator-projection-and-geospatial-circles', 'polygons-geospatially-accurate-circle'],
}

SEDONA = {
    'choropleth': "SELECT code, name, cases4 / pop * 1e5 AS inc,\n       NTILE(6) OVER (ORDER BY cases4 / pop) AS quantile_class, geom\nFROM silver_mun;",
    'classes': "-- quantiles and equal interval are plain SQL; natural breaks (Fisher-Jenks) has no Sedona function:\n-- collect the column and classify with mapclassify, or approximate with NTILE.\nSELECT code, cases4 / pop * 1e5 AS inc,\n       NTILE(5) OVER (ORDER BY cases4 / pop) AS quantile,\n       FLOOR(5 * (cases4 / pop - mn) / (mx - mn + 1e-9)) AS equal_interval\nFROM silver_mun CROSS JOIN (SELECT MIN(cases4 / pop) mn, MAX(cases4 / pop) mx FROM silver_mun);",
    'bubble': "SELECT name, centroid, cases4, cases4 / pop * 1e5 AS inc\nFROM silver_mun\nORDER BY cases4 DESC;   -- draw order: big bubbles first",
    'heat': "-- Sedona has no kernel density function: export weighted points, then smooth.\n-- At scale, bin first (H3), then smooth the bins.\nSELECT ST_X(centroid) AS lon, ST_Y(centroid) AS lat, cases4 AS weight FROM silver_mun;",
    'cluster': "SELECT cell, SUM(cases4) AS cases, SUM(pop) AS pop, COUNT(*) AS municipalities,\n       SUM(cases4) / SUM(pop) * 1e5 AS inc\nFROM (SELECT explode(ST_H3CellIDs(centroid, 3, false)) AS cell, cases4, pop FROM silver_mun)\nGROUP BY cell;",
    'grid': "SELECT cell, SUM(cases4) AS cases\nFROM (SELECT explode(ST_H3CellIDs(centroid, 4, false)) AS cell, cases4 FROM silver_mun)\nGROUP BY cell;   -- draw the hexagon with the h3 library (cell_to_boundary)",
    'voronoi': "WITH v AS (\n  SELECT explode(ST_Dump(ST_VoronoiPolygons(ST_Collect(collect_list(centroid))))) AS cell FROM silver_mun),\n sp AS (SELECT ST_Union_Aggr(geom) AS boundary FROM silver_mun)\nSELECT ST_Intersection(v.cell, sp.boundary) AS cell FROM v CROSS JOIN sp;",
    'rings': "SELECT m.name, ST_DistanceSphere(c.pt, m.centroid) / 1000 AS km,\n       CASE WHEN ST_DistanceSphere(c.pt, m.centroid) < 50000 THEN '0-50'\n            WHEN ST_DistanceSphere(c.pt, m.centroid) < 100000 THEN '50-100'\n            WHEN ST_DistanceSphere(c.pt, m.centroid) < 200000 THEN '100-200'\n            WHEN ST_DistanceSphere(c.pt, m.centroid) < 400000 THEN '200-400' ELSE '400+' END AS ring\nFROM silver_mun m CROSS JOIN (SELECT ST_Point(-46.6333, -23.5505) AS pt) c;",
    'nearest': "SELECT * FROM (\n  SELECT a.name, b.name AS neighbor, ST_DistanceSphere(a.centroid, b.centroid) / 1000 AS km,\n         ROW_NUMBER() OVER (PARTITION BY a.code ORDER BY ST_DistanceSphere(a.centroid, b.centroid)) AS rn\n  FROM silver_mun a JOIN silver_mun b ON a.code <> b.code)\nWHERE rn <= 8;",
    'hull': "SELECT drs_id, ST_ConvexHull(ST_Collect(collect_list(centroid))) AS hull, COUNT(*) AS n\nFROM silver_mun WHERE st = '2'\nGROUP BY drs_id HAVING COUNT(*) >= 3;",
    'merge': "SELECT drs_id, drs_nome, ST_Union_Aggr(geom) AS geom, ST_PointOnSurface(ST_Union_Aggr(geom)) AS label_pt\nFROM silver_mun_drs\nGROUP BY drs_id, drs_nome;",
    'simplify': "SELECT code, ST_NPoints(geom) AS vertices_before,\n       ST_NPoints(ST_SimplifyPreserveTopology(geom, 0.004)) AS vertices_after,\n       ST_AsGeoJSON(ST_ReducePrecision(ST_SimplifyPreserveTopology(geom, 0.004), 5)) AS geojson\nFROM silver_mun;",
    'flow': "SELECT b.name, b.cases4, ST_MakeLine(c.pt, b.centroid) AS line\nFROM (SELECT * FROM silver_mun ORDER BY cases4 DESC LIMIT 25) b\nCROSS JOIN (SELECT ST_Point(-46.6333, -23.5505) AS pt) c;   -- curve it client-side (Bezier)",
    'circle': "SELECT ST_Transform(\n         ST_Buffer(ST_Transform(ST_Point(-46.6333, -23.5505), 'EPSG:4326', 'EPSG:31983'), 100000),\n         'EPSG:31983', 'EPSG:4326') AS circle_100km;   -- buffer in metres, then back to lon/lat",
}

TEXT = {   # slug -> (title_pt, title_en, note_pt, note_en)
    'choropleth': ('Mapa coroplético', 'Choropleth map',
                   'O mesmo dado em duas paletas: sequencial para a incidência e divergente quando existe um centro (a taxa do estado).',
                   'The same data with two palettes: sequential for incidence, diverging when there is a natural centre (the state rate).'),
    'classes': ('Classificação estatística', 'Statistical classification',
                'Intervalo igual, quantis, quebras naturais e desvio padrão dão mapas diferentes para o mesmo dado: a escolha é metodológica.',
                'Equal interval, quantiles, natural breaks and standard deviation draw different maps from the same data: the choice is methodological.'),
    'bubble': ('Bolhas guiadas por dados', 'Data-driven bubbles',
               'Tamanho e cor carregam duas variáveis diferentes (casos e incidência).', 'Size and colour carry two different variables (cases and incidence).'),
    'heat': ('Mapa de calor ponderado', 'Weighted heat map',
             'Densidade de núcleo sobre os centroides, com peso igual aos casos. Em escala, agrupe em H3 antes de suavizar.',
             'Kernel density over centroids weighted by cases. At scale, bin into H3 first and smooth the bins.'),
    'cluster': ('Agregados em células H3', 'Aggregates on H3 cells',
                'A incidência de cada célula é recalculada pela soma dos casos sobre a soma da população, não pela média das taxas.',
                'Each cell recomputes incidence as summed cases over summed population, not as the average of rates.'),
    'grid': ('Agrupamento em hexágonos', 'Hexagon binning',
             'A discretização do espaço em hexágonos resume milhões de pontos sem rodar estatística ponto a ponto.',
             'Discretising space into hexagons summarises millions of points without point-by-point statistics.'),
    'voronoi': ('Diagrama de Voronoi', 'Voronoi diagram',
                'Cada célula é a área mais próxima de uma sede municipal do que de qualquer outra, recortada pela fronteira do estado.',
                'Each cell is the area closer to one municipal seat than to any other, clipped to the state boundary.'),
    'rings': ('Anéis de distância', 'Distance rings',
              'Buffers calculados em metros (UTM), por isso cada anel é um círculo real no terreno.',
              'Buffers computed in metres (UTM), so each ring is a true circle on the ground.'),
    'nearest': ('Vizinhos mais próximos', 'Nearest neighbours',
                'Distância esférica entre centroides e os 8 mais próximos do município de maior incidência.',
                'Spherical distance between centroids and the 8 closest to the highest-incidence municipality.'),
    'hull': ('Envoltória convexa', 'Convex hull',
             'Contorna onde se concentram os municípios acima do usual em cada DRS.', 'Outlines where the above-usual municipalities concentrate in each DRS.'),
    'merge': ('Dissolver polígonos', 'Merge polygons',
              'União dos municípios por DRS; a área dissolvida bate com o arquivo oficial de DRS.', 'Union of municipalities by DRS; the dissolved area matches the official DRS file.'),
    'simplify': ('Otimizar GeoJSON', 'GeoJSON optimizer',
                 'Simplificação preservando topologia: menos vértices e arquivo menor, com o desenho ainda legível.',
                 'Topology-preserving simplification: fewer vertices and a smaller file with the drawing still readable.'),
    'flow': ('Linhas de fluxo', 'Flow lines',
             'Linhas curvas com espessura guiada por dados. A geometria é ilustrativa, não são fluxos de pacientes.',
             'Curved lines with data-driven width. The geometry is illustrative, not patient flows.'),
    'circle': ('Círculo geodésico e CRS', 'Geodesic circle and CRS',
               'Um buffer de 100 km em graus erra a área; em UTM o círculo é correto. É a lição "confira o CRS antes de medir".',
               'A 100 km buffer in degrees gets the area wrong; in UTM the circle is right. The lesson: check the CRS before measuring.'),
}


def main():
    G = load()
    ported, ports = {}, []
    for fn in PORTS:
        slug = fn.__name__.removeprefix('port_')
        print('rendering', slug, flush=True)
        metrics = fn(G)
        for sid in SAMPLES[slug]: ported[sid] = slug
        t = TEXT[slug]
        ports.append({'slug': slug, 'title': {'pt': t[0], 'en': t[1]}, 'note': {'pt': t[2], 'en': t[3]}, 'img': f'/blog/img/{slug}.png',
                      'samples': SAMPLES[slug], 'sedona': SEDONA[slug], 'python': inspect.getsource(fn), 'metrics': metrics})
    raw = (GEO / 'municipios_sp.geojson').read_text(encoding='utf-8')
    rows = G.mun.sort_values('cases4', ascending=False).head(6)
    stages = {'bronze_snippet': raw[:240] + ' ...',
              'silver_rows': [{'code': r.code, 'name': r['name'], 'drs': r.DRS_NOME, 'pop': int(r['pop']), 'area_km2': round(float(r.area_km2), 1),
                               'cases4': int(r.cases4)} for _, r in rows.iterrows()],
              'counts': {'municipalities': int(len(G.mun)), 'drs': int(len(G.drs)), 'rras': int(len(G.rras))}}
    files = []
    for f in sorted(GEO.glob('*.*')):
        if f.name == 'manifest.json': continue
        n = len(json.loads(f.read_text(encoding='utf-8')).get('features', [])) if f.suffix == '.geojson' else None
        files.append({'file': f.name, 'kb': round(f.stat().st_size / 1024), 'features': n, 'format': f.suffix[1:]})
    (GEO / 'manifest.json').write_text(json.dumps(files, indent=1), encoding='utf-8')
    (ROOT / 'public/data/geo_ports.json').write_text(json.dumps({'week': WEEK, 'disease': DISEASE, 'stages': stages, 'ports': ports}, ensure_ascii=False, indent=1), encoding='utf-8')
    (ROOT / 'pipeline/geo/ported.json').write_text(json.dumps(ported, indent=1), encoding='utf-8')
    print(len(ports), 'ports,', len(ported), 'samples covered')


if __name__ == '__main__':
    main()
