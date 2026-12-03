"""Index every sample of Azure-Samples/AzureMapsCodeSamples (MIT) into public/data/azmaps_samples.json.
Only metadata is kept (title, description, keywords, GitHub link); the original code stays in the upstream repo.
Usage: python pipeline/geo/build_catalog.py --repo ../azmaps-samples"""
import argparse, html, json, pathlib, re, urllib.parse

ap = argparse.ArgumentParser()
ap.add_argument('--repo', default='../azmaps-samples')
ap.add_argument('--out', default='public/data/azmaps_samples.json')
ap.add_argument('--ported', default='pipeline/geo/ported.json', help='sample id -> port slug (written by render_samples.py)')
a = ap.parse_args()

root = pathlib.Path(a.repo) / 'Samples'
BASE = 'https://github.com/Azure-Samples/AzureMapsCodeSamples/tree/main/Samples/'
RAW = 'https://raw.githubusercontent.com/Azure-Samples/AzureMapsCodeSamples/main/Samples/'
ported = json.loads(pathlib.Path(a.ported).read_text(encoding='utf-8')) if pathlib.Path(a.ported).exists() else {}


def meta(txt, name):
    m = re.search(rf'<meta\s+name="{name}"\s+content="([^"]*)"', txt, re.I)
    return html.unescape(m.group(1)).strip() if m else ''


def kind_of(cat, title, desc, kw, feats):
    t = f'{title} {desc} {kw}'.lower()
    c = cat.lower()
    if c == '3d-layer': return 'ui'
    if c in ('rest services',): return 'rest'
    if c in ('tile layers', 'vector tiles', 'pmtiles', 'image layer', 'weather', 'traffic'): return 'tiles'
    if c in ('controls', 'popups', 'html markers', 'drawing tools module', 'device sensors', 'animations', 'third party map controls', 'map', 'tutorials') and not re.search(r'choropleth|heat ?map|cluster', t): return 'ui'
    if re.search(r'choropleth|thematic|data-driven polygon|color by value', t): return 'choropleth'
    if 'HeatMapLayer' in feats or 'heat map' in t or 'heatmap' in t: return 'heat'
    if re.search(r'cluster', t): return 'cluster'
    if re.search(r'h3|hexagon|hex bin|grid|aggregat', t): return 'grid'
    if c in ('spatial math', 'spatial analysis') or re.search(r'buffer|intersect|within|contains|distance|nearest|voronoi|convex|centroid|union|simplif', t): return 'spatial'
    if c in ('geospatial files', 'spatial io module') or re.search(r'geojson|kml|shapefile|wkt|gpx|csv|gml|geopackage|topojson|spatial io', t): return 'files'
    if 'LineLayer' in feats or re.search(r'\bline\b|route|flow|path', t): return 'line'
    if 'PolygonLayer' in feats or 'PolygonExtrusionLayer' in feats or 'polygon' in t: return 'polygon'
    if 'BubbleLayer' in feats or 'bubble' in t: return 'bubble'
    if c in ('symbol layer', 'html markers'): return 'points'
    if c == '3d-layer': return 'ui'
    return 'points' if re.search(r'point|marker|symbol|pin', t) else 'ui'


items = []
for h in sorted(root.rglob('*.html')):
    txt = h.read_text(encoding='utf-8-sig', errors='replace')
    rel = h.parent.relative_to(root).as_posix()
    parts = rel.split('/')
    title = re.sub(r'\s*-\s*Azure Maps Web SDK Samples\s*$', '', html.unescape((re.search(r'<title>(.*?)</title>', txt, re.S) or [0, h.stem])[1]).strip())
    feats = sorted(set(re.findall(r'atlas\.layer\.(\w+)', txt)))
    desc, kw = meta(txt, 'description'), meta(txt, 'keywords')
    cat = parts[0]
    kind = kind_of(cat, title, desc, kw, feats)
    sid = re.sub(r'[^a-z0-9]+', '-', rel.lower()).strip('-')
    shot = (h.parent / 'screenshot.jpg').exists()
    items.append({
        'id': sid, 'category': cat, 'sub': '/'.join(parts[1:-1]) if len(parts) > 2 else '', 'title': title,
        'description': desc, 'keywords': [k.strip() for k in kw.split(',') if k.strip()][:10],
        'layers': feats, 'kind': kind,
        'status': 'ported' if sid in ported else ('recipe' if kind in ('choropleth', 'heat', 'cluster', 'grid', 'spatial', 'files', 'line', 'polygon', 'bubble', 'points') else 'web'),
        'port': ported.get(sid, ''),
        'src': BASE + urllib.parse.quote(rel),
        'shot': RAW + urllib.parse.quote(rel) + '/screenshot.jpg' if shot else '',
    })

out = pathlib.Path(a.out)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps({'source': 'https://github.com/Azure-Samples/AzureMapsCodeSamples', 'license': 'MIT', 'count': len(items), 'items': items},
                          ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
from collections import Counter
print(len(items), 'samples ->', out, round(out.stat().st_size / 1e3), 'KB')
print(Counter(i['kind'] for i in items)); print(Counter(i['status'] for i in items)); print(Counter(i['category'] for i in items).most_common(30))
