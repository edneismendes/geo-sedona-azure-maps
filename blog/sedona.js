import './blog.js';
import { t, esc } from './blog.js';

const STAGES = [
  { id: 'bronze', name: 'Bronze',
    checks: [['Arquivos exatamente como publicados, sem edição', 'Files exactly as published, never edited'],
             ['Geometria lida com ST_GeomFromGeoJSON (leitor "geojson" do Sedona)', 'Geometry parsed with ST_GeomFromGeoJSON (Sedona "geojson" reader)'],
             ['Sem filtros: o que chegou fica guardado e reprocessável', 'No filters: what arrived stays stored and replayable']],
    sql: `sedona.read.format("geojson")
      .option("multiLine", "true")
      .load(f"{BASE}/municipios_sp.geojson")
      .createOrReplaceTempView("bronze_mun")` },
  { id: 'silver', name: 'Silver',
    checks: [['Geometria válida (ST_MakeValid)', 'Valid geometry (ST_MakeValid)'],
             ['Área em km² medida em SIRGAS 2000 / UTM 23S (EPSG:31983)', 'Area in km² measured in SIRGAS 2000 / UTM 23S (EPSG:31983)'],
             ['Centroide calculado em CRS projetado e devolvido a lon/lat', 'Centroid computed in a projected CRS and returned to lon/lat'],
             ['DRS atribuída por junção espacial (ST_Within)', 'DRS assigned by spatial join (ST_Within)']],
    sql: `SELECT b.code, t.name, t.pop, t.cases4,
       ST_MakeValid(b.geometry) AS geom,
       ST_Area(ST_Transform(ST_MakeValid(b.geometry),
               'EPSG:4326', 'EPSG:31983')) / 1e6 AS area_km2,
       ST_Transform(ST_Centroid(ST_Transform(ST_MakeValid(b.geometry),
               'EPSG:4326', 'EPSG:31983')), 'EPSG:31983', 'EPSG:4326') AS centroid
FROM bronze_mun b JOIN sinan_tab t ON ...;

SELECT m.*, d.properties.DRS_NOME AS drs_nome
FROM silver_mun_base m
LEFT JOIN bronze_drs d ON ST_Within(m.centroid, d.geometry);` },
  { id: 'gold', name: 'Gold',
    checks: [['Uma consulta por visual: H3, união, envoltória, distância, classes', 'One query per visual: H3, union, hull, distance, classes'],
             ['Incidência recalculada pela soma de casos sobre a soma da população', 'Incidence recomputed as summed cases over summed population'],
             ['Pronto para renderizar em Python, exportar GeoJSON ou gerar tiles', 'Ready to render in Python, export GeoJSON or build tiles']],
    sql: `SELECT cell, SUM(cases4) AS cases, SUM(pop) AS pop,
       SUM(cases4) / SUM(pop) * 1e5 AS inc
FROM (SELECT explode(ST_H3CellIDs(centroid, 3, false)) AS cell,
             cases4, pop FROM silver_mun)
GROUP BY cell;` },
];

async function stages() {
  const tabs = document.getElementById('stageTabs'), body = document.getElementById('stageBody');
  let data = {};
  try { data = await (await fetch('/data/geo_ports.json')).json(); } catch {}
  const st = data.stages || { silver_rows: [], bronze_snippet: '' };
  let cur = 'bronze';

  const draw = () => {
    tabs.innerHTML = STAGES.map(s => `<button class="tab" role="tab" aria-selected="${s.id === cur}" data-id="${s.id}">${s.name}</button>`).join('');
    const s = STAGES.find(x => x.id === cur);
    const right = cur === 'bronze'
      ? `<pre><code>${esc(st.bronze_snippet || '')}</code></pre>`
      : cur === 'silver'
        ? `<table><thead><tr><th>code</th><th>name</th><th>DRS</th><th class="n">pop</th><th class="n">km²</th><th class="n">cases 4wk</th></tr></thead><tbody>${
            (st.silver_rows || []).map(r => `<tr><td>${esc(r.code)}</td><td>${esc(r.name)}</td><td>${esc(r.drs || '')}</td><td class="n">${r.pop.toLocaleString()}</td><td class="n">${r.area_km2.toLocaleString()}</td><td class="n">${r.cases4.toLocaleString()}</td></tr>`).join('')}</tbody></table>
            <p class="hint">${t('6 municípios com mais casos em 4 semanas (semana epidemiológica 12).', 'The 6 municipalities with the most cases in 4 weeks (epidemiological week 12).')}</p>`
        : `<img src="/blog/img/cluster.png" alt="H3 aggregates map" loading="lazy" />`;
    body.innerHTML = `<div><ul class="check">${s.checks.map(c => `<li>${esc(t(c[0], c[1]))}</li>`).join('')}</ul><pre><code>${esc(s.sql)}</code></pre></div><div>${right}</div>`;
  };
  tabs.addEventListener('click', e => { const b = e.target.closest('.tab'); if (b) { cur = b.dataset.id; draw(); } });
  document.addEventListener('blanglang', draw);
  draw();
}

async function downloads() {
  const box = document.getElementById('dl');
  let files = [];
  try { files = await (await fetch('/data/geo/manifest.json')).json(); } catch {}
  const names = { drs_sp: 'DRS', municipios_sp: 'Municípios / Municipalities', regioes_saude_sp: 'Regiões de saúde / Health regions', rras_sp: 'RRAS' };
  box.innerHTML = files.map(f => {
    const base = f.file.replace(/\.(geo|topo)json$/, '');
    return `<div class="row"><div><b>${esc(f.file)}</b><small>${esc(names[base] || base)} · ${f.format.toUpperCase()} · ${f.kb.toLocaleString()} KB${f.features ? ` · ${f.features} features` : ''}</small></div>
      <div><a href="/data/geo/${esc(f.file)}" download>${t('Baixar', 'Download')}</a><button class="btn" data-url="/data/geo/${esc(f.file)}">${t('Copiar URL', 'Copy URL')}</button></div></div>`;
  }).join('');
}
document.getElementById('dl').addEventListener('click', async e => {
  const b = e.target.closest('button[data-url]'); if (!b) return;
  try { await navigator.clipboard.writeText(location.origin + b.dataset.url); b.textContent = t('Copiado', 'Copied'); setTimeout(() => (b.textContent = t('Copiar URL', 'Copy URL')), 1500); } catch {}
});
document.addEventListener('blanglang', downloads);
stages(); downloads();
