import { t, esc } from './blog.js';

// What each family of Azure Maps samples becomes in a geospatial data pipeline (pt, en, closest port)
const KIND = {
  choropleth: ['Classificar na Gold (NTILE ou mapclassify) e pintar polígonos; paleta divergente só se houver um centro.', 'Classify in Gold (NTILE or mapclassify) and fill polygons; diverging palette only if there is a centre.', 'choropleth'],
  heat: ['Agregar em H3, suavizar e desenhar a densidade; o Sedona não tem KDE nativo.', 'Aggregate into H3, smooth and draw the density; Sedona has no native KDE.', 'heat'],
  cluster: ['Agrupar com H3 (ST_H3CellIDs) e somar métricas por célula, em vez de clusters no navegador.', 'Group with H3 (ST_H3CellIDs) and sum metrics per cell, instead of browser-side clusters.', 'cluster'],
  grid: ['Discretizar o espaço em hexágonos ou grade e resumir por célula.', 'Discretise space into hexagons or a grid and summarise per cell.', 'grid'],
  spatial: ['Operações espaciais viram SQL: ST_Buffer, ST_ConvexHull, ST_Union_Aggr, ST_DistanceSphere, ST_VoronoiPolygons.', 'Spatial operations become SQL: ST_Buffer, ST_ConvexHull, ST_Union_Aggr, ST_DistanceSphere, ST_VoronoiPolygons.', 'rings'],
  files: ['Leitura e escrita de formatos (GeoJSON, KML, Shapefile, WKT, CSV) vira a camada Bronze; otimize na Silver (simplificar, reduzir precisão).', 'Reading and writing formats (GeoJSON, KML, Shapefile, WKT, CSV) becomes the Bronze layer; optimise in Silver (simplify, reduce precision).', 'simplify'],
  line: ['Linhas viram ST_MakeLine / rotas pré-calculadas; espessura e cor guiadas por dados.', 'Lines become ST_MakeLine / precomputed routes; data-driven width and colour.', 'flow'],
  polygon: ['Polígonos: validar, unir, rotular com ST_PointOnSurface e estilizar por atributo.', 'Polygons: validate, union, label with ST_PointOnSurface and style by attribute.', 'merge'],
  bubble: ['Pontos com tamanho e cor guiados por dados; ordene do maior ao menor.', 'Points with data-driven size and colour; draw biggest first.', 'bubble'],
  points: ['Pontos e símbolos: centroides na Silver, estilo por atributo no render.', 'Points and symbols: centroids in Silver, attribute-based style at render time.', 'bubble'],
  rest: ['Serviços REST (busca, rotas, clima): na arquitetura de dados viram ingestão para a Bronze; não são renderização de mapa.', 'REST services (search, routing, weather): in a data architecture they become ingestion into Bronze; they are not map rendering.', null],
  tiles: ['Camadas de tiles e imagem: é distribuição. Em Python, gere PNG/tiles ou use PMTiles a partir da Gold.', 'Tile and image layers are distribution. In Python, produce PNG/tiles or PMTiles from Gold.', null],
  ui: ['Interface do navegador (controles, popups, animações, desenho): não tem equivalente de tratamento de dados; em Python vira figura estática ou widget.', 'Browser UI (controls, popups, animations, drawing): no data-treatment equivalent; in Python it becomes a static figure or widget.', null],
};
const STATUS = { ported: ['Portado', 'Ported'], recipe: ['Receita', 'Recipe'], web: ['Só navegador', 'Web only'] };
const PAGE = 24;

async function init() {
  const root = document.getElementById('cat');
  let cat, ports;
  try {
    cat = await (await fetch('/data/azmaps_samples.json')).json();
    ports = (await (await fetch('/data/geo_ports.json')).json()).ports;
  } catch { root.textContent = 'Could not load the catalogue.'; return; }
  const items = cat.items, bySlug = Object.fromEntries(ports.map(p => [p.slug, p]));
  const cats = [...new Set(items.map(i => i.category))].sort();
  const state = { q: '', status: '', cat: '', shown: PAGE };
  const count = k => items.filter(i => i.status === k).length;

  root.innerHTML = `<div class="stats" id="stats"></div>
    <div class="search"><input id="q" type="search" placeholder="" aria-label="search" />
      <select id="st"><option value=""></option>${Object.keys(STATUS).map(k => `<option value="${k}"></option>`).join('')}</select></div>
    <div class="chips" id="chips"></div><div class="grid" id="grid"></div><button class="btn more" id="more"></button>
    <dialog id="dlg"><div class="in"><button class="btn x" id="dx"></button><div id="dbody"></div></div></dialog>`;
  const $ = id => document.getElementById(id);

  const filtered = () => items.filter(i => (!state.status || i.status === state.status) && (!state.cat || i.category === state.cat)
    && (!state.q || (i.title + ' ' + i.description + ' ' + i.keywords.join(' ') + ' ' + i.category).toLowerCase().includes(state.q)));

  function labels() {
    $('q').placeholder = t('Buscar nas 286 amostras…', `Search the ${items.length} samples…`);
    $('st').options[0].textContent = t('Todos os status', 'All statuses');
    [...$('st').options].slice(1).forEach(o => (o.textContent = t(...STATUS[o.value])));
    $('more').textContent = t('Mostrar mais', 'Show more'); $('dx').textContent = t('Fechar', 'Close');
    $('stats').innerHTML = [[items.length, 'amostras no repositório', 'samples in the repository'], [count('ported'), 'portadas para Python (14 portes)', 'ported to Python (14 ports)'],
      [count('recipe'), 'com receita de pipeline', 'with a pipeline recipe'], [count('web'), 'só do navegador (UI, tiles, REST)', 'browser-only (UI, tiles, REST)']]
      .map(([n, p, e]) => `<div><b>${n}</b><span>${esc(t(p, e))}</span></div>`).join('');
    $('chips').innerHTML = `<button class="tab" aria-selected="${!state.cat}" data-c="">${t('Todas', 'All')}</button>` +
      cats.map(c => `<button class="tab" aria-selected="${state.cat === c}" data-c="${esc(c)}">${esc(c)}</button>`).join('');
  }

  function grid() {
    const list = filtered();
    $('grid').innerHTML = list.slice(0, state.shown).map(i => `<article class="s-card"><span class="cat">${esc(i.category)}${i.sub ? ' · ' + esc(i.sub) : ''}</span>
      <h4>${esc(i.title)}</h4><span class="badge ${i.status}">${esc(t(...STATUS[i.status]))}</span><p>${esc(i.description)}</p>
      <div class="links"><a href="${esc(i.src)}" target="_blank" rel="noopener">${t('Código original', 'Original code')}</a>${i.shot ? `<a href="${esc(i.shot)}" target="_blank" rel="noopener">${t('Captura', 'Screenshot')}</a>` : ''}
      ${i.status !== 'web' ? `<button class="lk" data-id="${esc(i.id)}">${t('Ver em Python', 'See in Python')}</button>` : `<button class="lk" data-id="${esc(i.id)}">${t('Por que só navegador', 'Why browser-only')}</button>`}</div></article>`).join('')
      || `<p class="hint">${t('Nenhuma amostra encontrada.', 'No samples found.')}</p>`;
    $('more').hidden = list.length <= state.shown;
  }

  function detail(id) {
    const i = items.find(x => x.id === id), k = KIND[i.kind] || KIND.ui;
    const slug = i.port || k[2], p = slug && bySlug[slug];
    $('dbody').innerHTML = `<h3 style="margin-top:0">${esc(i.title)}</h3><p class="meta">${esc(i.category)} · <span class="badge ${i.status}">${esc(t(...STATUS[i.status]))}</span></p>
      <p>${esc(i.description)}</p><p><b>${t('No pipeline de dados', 'In the data pipeline')}:</b> ${esc(t(k[0], k[1]))}</p>
      ${p ? `<p class="meta">${i.port ? t('Esta amostra foi refeita em Python:', 'This sample was re-done in Python:') : t('Porte mais próximo:', 'Closest port:')} <b>${esc(t(p.title.pt, p.title.en))}</b>. ${esc(t(p.note.pt, p.note.en))}</p>
        <img src="${esc(p.img)}" alt="${esc(p.title.en)}" loading="lazy" />
        <p class="meta">${esc(JSON.stringify(p.metrics))}</p>
        <div class="two"><div><h3>Sedona SQL</h3><pre><code>${esc(p.sedona)}</code></pre></div><div><h3>Python</h3><pre><code>${esc(p.python)}</code></pre></div></div>` : ''}
      <p><a href="${esc(i.src)}" target="_blank" rel="noopener">${t('Código original no GitHub (MIT)', 'Original code on GitHub (MIT)')}</a></p>`;
    $('dlg').showModal();
  }

  const redraw = () => { labels(); grid(); };
  $('q').addEventListener('input', e => { state.q = e.target.value.trim().toLowerCase(); state.shown = PAGE; grid(); });
  $('st').addEventListener('change', e => { state.status = e.target.value; state.shown = PAGE; grid(); });
  $('chips').addEventListener('click', e => { const b = e.target.closest('.tab'); if (b) { state.cat = b.dataset.c; state.shown = PAGE; labels(); grid(); } });
  $('more').addEventListener('click', () => { state.shown += PAGE; grid(); });
  $('grid').addEventListener('click', e => { const b = e.target.closest('button[data-id]'); if (b) detail(b.dataset.id); });
  $('dx').addEventListener('click', () => $('dlg').close());
  $('dlg').addEventListener('click', e => { if (e.target === $('dlg')) $('dlg').close(); });
  document.addEventListener('blanglang', redraw);
  redraw();

  // gallery of the 14 ports
  const gal = document.getElementById('gallery');
  const drawGal = () => { gal.innerHTML = ports.map(p => `<article class="s-card"><img src="${esc(p.img)}" alt="" loading="lazy" style="border-radius:10px;border:1px solid var(--line)" />
    <h4>${esc(t(p.title.pt, p.title.en))}</h4><p>${esc(t(p.note.pt, p.note.en))}</p>
    <div class="links"><button class="lk" data-id="${esc(p.samples[0])}">${t('Ver código', 'See code')}</button><span class="meta">${p.samples.length} ${t('amostras', 'samples')}</span></div></article>`).join(''); };
  gal.addEventListener('click', e => { const b = e.target.closest('button[data-id]'); if (b) detail(b.dataset.id); });
  document.addEventListener('blanglang', drawGal); drawGal();
}
init();
