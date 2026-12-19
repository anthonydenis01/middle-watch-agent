// Tiny helpers shared by every page. The pages are static; the data is fetched at load so
// the daily job only has to write JSON, never rebuild the site.

export async function loadJSON(name) {
  const r = await fetch(`/data/${name}`, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return r.json();
}

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export function when(iso) {
  if (!iso) return 'n/a';
  const d = new Date(iso);
  return d.toISOString().replace('T', ' ').slice(0, 16) + ' UTC';
}

export const num = (v, digits = 0) => (v === null || v === undefined ? 'n/a' : Number(v).toFixed(digits));

export function asOf(brief) {
  return `Data as of ${when(brief.data_as_of)}. Brief generated ${when(brief.generated_at)}.`;
}

export function modeBanner(brief) {
  const el = document.getElementById('mode-banner');
  // Only the port watch pages read the replay; the inbox pages have their own labels.
  if (!el || el.dataset.show !== 'true' || brief.data_mode === 'live') return;
  el.hidden = false;
  el.textContent = `Historical replay: ${brief.data_mode.replace('historical replay: ', '')}, ` +
    `day ${brief.day}. Not live data. The live collector is not running yet.`;
}

// Draw one port as SVG from our own polygons and positions (no map tiles, no API key).
export function portMap(port, w = 320, h = 220) {
  const wb = port.watch;
  const x = (lon) => ((lon - wb.lon_min) / (wb.lon_max - wb.lon_min)) * w;
  const y = (lat) => h - ((lat - wb.lat_min) / (wb.lat_max - wb.lat_min)) * h;
  const poly = (rings, cls) => rings.map((r) =>
    `<polygon class="${cls}" points="${r.map(([lo, la]) => `${x(lo).toFixed(1)},${y(la).toFixed(1)}`).join(' ')}"/>`).join('');
  const ships = (port.at_anchor || []).map((s) =>
    `<circle cx="${x(s.lon).toFixed(1)}" cy="${y(s.lat).toFixed(1)}" r="${Math.min(9, 3 + s.hours_waited / 12).toFixed(1)}" class="ship"><title>${esc(s.name || s.mmsi)}: ${num(s.hours_waited, 1)} h at anchor</title></circle>`).join('');
  return `<svg class="map" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(port.name)}: anchorage, harbor and ships at anchor">
    <style>.anch{fill:#b4530922;stroke:#b45309}.harb{fill:#0a66c222;stroke:#0a66c2}.ship{fill:#cc1016;stroke:#ffffff}</style>
    ${poly(port.anchorage, 'anch')}${poly(port.harbor, 'harb')}${ships}
  </svg>`;
}
