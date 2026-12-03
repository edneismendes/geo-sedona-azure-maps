// Shared by every blog page: language toggle (shares the "lang" key with the portfolio).
const LANGS = ['en', 'pt', 'es'];

export function lang() {
  try { const s = localStorage.getItem('lang'); if (LANGS.includes(s)) return s; } catch {}
  const n = (navigator.language || 'en').slice(0, 2).toLowerCase();
  return LANGS.includes(n) ? n : 'en';
}

export function setLang(l) {
  document.documentElement.dataset.l = l;
  document.documentElement.lang = l === 'pt' ? 'pt-BR' : 'en';   // posts exist in Portuguese and English; Spanish readers get English
  try { localStorage.setItem('lang', l); } catch {}
  document.querySelectorAll('.lang button').forEach(b => b.setAttribute('aria-pressed', String(b.dataset.lang === l)));
  document.dispatchEvent(new CustomEvent('blanglang', { detail: l }));
}

export const t = (pt, en) => (document.documentElement.dataset.l === 'pt' ? pt : en);
export const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

document.querySelectorAll('.lang button').forEach(b => b.addEventListener('click', () => setLang(b.dataset.lang)));
setLang(lang());
