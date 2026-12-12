/* Carte des lieux de l'arbre (Leaflet, hors CDN : ui/vendor/leaflet/).
 *
 * Fonction globale :
 *   openCarte(pid)  – ouvre la carte plein écran centrée sur la personne pid (ou S.current) ;
 *                     Échap ou « Fermer » pour revenir à l'appli.
 * Appels Python attendus (Api) :
 *   carte_points(filtre, annee_min, annee_max) -> {points, non_localises:{n, lieux}, a_geocoder, annees}
 *   carte_geocoder()                          -> {faits, total, hors_ligne}   (appelé en boucle)
 *   carte_trajectoire(pid)                    -> [{type, annee, lieu, lat, lon}]
 * Dépend des helpers globaux de index.html : call, esc, toast, focusPerson, S.
 */
(function () {
  const TYPES = {
    naissance: ['Naissance', '#3f8f5b'], bapteme: ['Baptême', '#8fbf6a'],
    mariage: ['Mariage', '#d0648f'], deces: ['Décès', '#8a8580'], inhumation: ['Inhumation', '#5d5852'],
    domicile: ['Domicile', '#4a76a8'], profession: ['Profession', '#c8913a'],
  };
  // Contour simplifié de la France métropolitaine (lon, lat) : fond hors ligne.
  const FRANCE = [[[2.54,51.09],[3.15,50.79],[3.67,50.47],[4.23,50.07],[4.80,50.15],[4.85,49.79],[5.47,49.50],
    [6.36,49.46],[6.73,49.16],[7.45,49.17],[8.23,48.96],[7.80,48.51],[7.58,48.12],[7.57,47.58],[6.97,47.49],
    [6.94,47.29],[6.10,46.60],[6.15,46.25],[5.97,46.21],[6.80,46.43],[6.78,46.15],[7.04,45.93],[6.80,45.70],
    [7.11,45.21],[6.63,45.11],[6.99,44.69],[6.85,44.53],[7.66,44.18],[7.52,43.78],[7.00,43.55],[6.60,43.16],
    [5.90,43.08],[5.35,43.21],[4.85,43.36],[4.20,43.46],[3.20,43.25],[3.05,42.93],[3.17,42.43],[2.65,42.34],
    [1.73,42.50],[0.67,42.84],[-0.31,42.84],[-1.44,43.05],[-1.78,43.37],[-1.45,43.66],[-1.25,44.66],
    [-1.16,45.50],[-1.05,46.00],[-2.10,46.85],[-2.55,47.29],[-3.40,47.70],[-4.37,47.80],[-4.73,48.04],
    [-4.77,48.52],[-4.00,48.72],[-3.00,48.83],[-2.00,48.62],[-1.37,48.65],[-1.58,49.20],[-1.94,49.72],
    [-1.26,49.69],[-1.12,49.36],[0.07,49.43],[0.20,49.70],[1.10,49.95],[1.60,50.22],[1.58,50.86],[1.92,50.99],
    [2.54,51.09]], [[9.40,43.00],[9.56,42.15],[9.20,41.37],[8.60,41.70],[8.70,42.60],[9.40,43.00]]];

  const CSS = `
  #carteOv { position: fixed; inset: 0; z-index: 900; background: var(--bg, #f4f1ea); display: flex; flex-direction: column; }
  #carteOv .cbar { display: flex; align-items: center; gap: 10px; padding: 8px 14px; border-bottom: 1px solid var(--line, #e2dccf);
    background: var(--panel, #fffdf9); flex-wrap: wrap; }
  #carteOv .cbar h2 { font-size: 16px; margin: 0 8px 0 0; } #carteOv .cbar .sp { flex: 1; }
  #carteOv input, #carteOv select { width: auto; } #carteOv input[type=checkbox] { margin: 0; padding: 0; flex: none; }
  #carteOv .cbar select { max-width: 340px; }
  #carteOv .cbar input[type=number] { width: 84px; } #carteOv .cbar label { font-size: 13px; color: var(--muted, #77726a); }
  #carteOv .cmain { flex: 1; display: flex; min-height: 0; }
  #carteOv .cside { width: 250px; padding: 12px 14px; border-right: 1px solid var(--line, #e2dccf); background: var(--panel, #fffdf9);
    overflow: auto; font-size: 13px; }
  #carteOv .cside h4 { margin: 12px 0 6px; font-size: 13px; } #carteOv .cside h4:first-child { margin-top: 0; }
  #carteOv .ctype { display: flex; align-items: center; gap: 7px; margin: 3px 0; cursor: pointer; }
  #carteOv .ctype .pt { width: 11px; height: 11px; border-radius: 50%; display: inline-block; border: 1px solid rgba(0,0,0,.2); }
  #carteOv .ctype .n { margin-left: auto; color: var(--muted, #77726a); }
  #carteOv .cmap { flex: 1; position: relative; background: #e9eef0; }
  #carteOv #carteMap { position: absolute; inset: 0; background: #e6ecee; }
  #carteOv .cmsg { position: absolute; z-index: 1000; left: 50%; top: 14px; transform: translateX(-50%); background: var(--panel, #fffdf9);
    border: 1px solid var(--line, #e2dccf); border-radius: 8px; padding: 7px 14px; box-shadow: 0 2px 10px rgba(0,0,0,.12); font-size: 13px; }
  #carteOv .cmsg:empty { display: none; }
  #carteOv .cnl { color: var(--bad, #a33); cursor: pointer; text-decoration: underline dotted; }
  #carteOv .cnl-list { margin: 6px 0 0; padding-left: 16px; color: var(--muted, #77726a); max-height: 220px; overflow: auto; }
  #carteOv .chint { color: var(--muted, #77726a); font-size: 12px; margin-top: 10px; line-height: 1.35; }
  #carteOv .chorsligne { position: absolute; z-index: 1000; right: 10px; bottom: 26px; font-size: 12px; color: var(--muted, #77726a);
    background: rgba(255,253,249,.9); border-radius: 6px; padding: 3px 8px; }
  .carte-pop { font: 13px/1.35 "Segoe UI", -apple-system, system-ui, sans-serif; max-height: 260px; overflow: auto; min-width: 190px; }
  .carte-pop b.t { display: block; font-size: 14px; margin-bottom: 4px; }
  #carteOv .leaflet-container .carte-pop a, .carte-pop a { color: var(--accent, #2f5d50); cursor: pointer; text-decoration: none; font-weight: 600; }
  .carte-pop a:hover { text-decoration: underline; }
  .carte-pop .ev { margin: 2px 0; } .carte-pop .ty { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 5px; }
  .carte-pop .m { color: #77726a; }
  .carte-fleche { width: 0; height: 0; }
  .carte-fleche div { width: 0; height: 0; border-left: 8px solid transparent; border-right: 8px solid transparent;
    border-bottom: 17px solid #2f5d50; transform-origin: 8px 9px; margin: -9px 0 0 -8px; filter: drop-shadow(0 0 1.5px #fff); }
  .carte-etape { background: #2f5d50; color: #fff; border-radius: 50%; width: 18px !important; height: 18px !important;
    font: 600 11px/18px system-ui, sans-serif; text-align: center; border: 2px solid #fff; box-shadow: 0 1px 3px rgba(0,0,0,.3); }
  `;

  let leafletP = null;
  function ensureLeaflet() {
    if (window.L && window.L.map) return Promise.resolve();
    if (leafletP) return leafletP;
    leafletP = new Promise((ok, ko) => {
      if (!document.querySelector('link[href$="leaflet/leaflet.css"]')) {
        const l = document.createElement('link');
        l.rel = 'stylesheet'; l.href = 'vendor/leaflet/leaflet.css';
        document.head.appendChild(l);
      }
      const s = document.createElement('script');
      s.src = 'vendor/leaflet/leaflet.js';
      s.onload = () => ok(); s.onerror = () => { leafletP = null; ko(new Error('Leaflet introuvable (ui/vendor/leaflet)')); };
      document.head.appendChild(s);
    });
    return leafletP;
  }
  function injectCss() {
    if (document.getElementById('carteCss')) return;
    const st = document.createElement('style'); st.id = 'carteCss'; st.textContent = CSS;
    document.head.appendChild(st);
  }

  const C = { pid: null, map: null, layer: null, traj: null, data: null, types: new Set(Object.keys(TYPES)), fit: true, keyH: null };
  const e_ = (s) => (typeof esc === 'function' ? esc(s) : String(s ?? ''));

  function closeCarte() {
    const ov = document.getElementById('carteOv');
    if (C.map) { C.map.remove(); C.map = null; }
    if (ov) ov.remove();
    if (C.keyH) { document.removeEventListener('keydown', C.keyH, true); C.keyH = null; }
  }

  async function openCarte(pid) {
    pid = pid || (typeof S !== 'undefined' && S.current) || null;
    injectCss();
    closeCarte();
    C.pid = pid; C.fit = true;
    const nomP = (typeof S !== 'undefined' && S.detail && S.detail.fiche && S.detail.fiche.id == pid)
      ? `${S.detail.fiche.prenoms || ''} ${S.detail.fiche.nom || ''}`.trim() : 'cette personne';
    const ov = document.createElement('div');
    ov.id = 'carteOv';
    ov.innerHTML = `
      <div class="cbar">
        <h2>Carte des lieux</h2>
        <select id="cFiltre">
          <option value="tout">Tout l'arbre</option>
          ${pid ? `<option value="ascendance:${pid}">Ascendance de ${e_(nomP)}</option>
          <option value="descendance:${pid}">Descendance de ${e_(nomP)}</option>
          <option value="personne:${pid}">${e_(nomP)} seulement</option>` : ''}
        </select>
        <label>de</label><input type="number" id="cMin" placeholder="année" min="1000" max="2100">
        <label>à</label><input type="number" id="cMax" placeholder="année" min="1000" max="2100">
        <button id="cPer">Toutes les dates</button>
        <span class="sp"></span>
        <button id="cClose">Fermer</button>
      </div>
      <div class="cmain">
        <div class="cside">
          <h4>Évènements</h4><div id="cTypes"></div>
          ${pid ? `<h4>Trajectoire</h4><label class="ctype"><input type="checkbox" id="cTraj" checked> Parcours de ${e_(nomP)}</label>` : ''}
          <h4>Lieux</h4><div id="cStats"></div>
          <div class="chint">Un cercle par commune : sa taille dépend du nombre d'évènements. Clique sur un cercle puis sur un nom pour ouvrir sa fiche.</div>
        </div>
        <div class="cmap"><div id="carteMap"></div><div class="cmsg" id="cMsg"></div></div>
      </div>`;
    document.body.appendChild(ov);
    C.keyH = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); closeCarte(); } };
    document.addEventListener('keydown', C.keyH, true);
    ov.querySelector('#cClose').onclick = closeCarte;
    const sel = ov.querySelector('#cFiltre');
    sel.value = pid ? `ascendance:${pid}` : 'tout';
    sel.onchange = () => { C.fit = true; reload(); };
    let t;
    const onPer = () => { clearTimeout(t); t = setTimeout(reload, 350); };
    ov.querySelector('#cMin').oninput = onPer; ov.querySelector('#cMax').oninput = onPer;
    ov.querySelector('#cPer').onclick = () => { ov.querySelector('#cMin').value = ''; ov.querySelector('#cMax').value = ''; reload(); };
    if (pid) ov.querySelector('#cTraj').onchange = draw;
    renderTypes();
    msg('Chargement de la carte…');
    try { await ensureLeaflet(); } catch (e) { msg(e.message); return; }
    initMap();
    await reload(true);
  }

  function msg(s) { const m = document.getElementById('cMsg'); if (m) m.textContent = s || ''; }

  function initMap() {
    const map = L.map('carteMap', { zoomControl: true, preferCanvas: false, minZoom: 3, maxZoom: 16 });
    C.map = map;
    // fond de secours (sous les tuiles) : contour de la France + grille
    map.createPane('fond'); map.getPane('fond').style.zIndex = 150;
    const grille = [];
    for (let lon = -10; lon <= 15; lon += 1) grille.push([[35, lon], [56, lon]]);
    for (let lat = 35; lat <= 56; lat += 1) grille.push([[lat, -10], [lat, 15]]);
    L.polyline(grille, { pane: 'fond', color: '#cfd9dc', weight: 0.7, interactive: false }).addTo(map);
    L.polygon(FRANCE.map(r => r.map(([lo, la]) => [la, lo])), {
      pane: 'fond', color: '#b9b2a4', weight: 1.2, fillColor: '#fbf8f1', fillOpacity: 1, interactive: false,
    }).addTo(map);
    let ok = false, erreurs = 0;
    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    });
    tiles.on('tileload', () => { ok = true; const n = document.querySelector('#carteOv .chorsligne'); if (n) n.remove(); });
    tiles.on('tileerror', () => {
      erreurs++;
      if (!ok && erreurs === 1 && !document.querySelector('#carteOv .chorsligne')) {
        const n = document.createElement('div'); n.className = 'chorsligne';
        n.textContent = 'Fond de carte indisponible (hors ligne) : contour simplifié';
        document.querySelector('#carteOv .cmap').appendChild(n);
      }
    });
    tiles.addTo(map);
    map.setView([50.4, 2.2], 7);
    C.layer = L.layerGroup().addTo(map);
    C.traj = L.layerGroup().addTo(map);
    map.getContainer().addEventListener('click', (ev) => {
      const a = ev.target.closest('a[data-id]');
      if (!a) return;
      ev.preventDefault();
      const id = +a.dataset.id;
      closeCarte();
      if (typeof focusPerson === 'function') focusPerson(id);
    });
  }

  function renderTypes(counts = {}) {
    const box = document.getElementById('cTypes');
    if (!box) return;
    box.innerHTML = Object.entries(TYPES).map(([k, [lab, col]]) =>
      `<label class="ctype"><input type="checkbox" data-t="${k}" ${C.types.has(k) ? 'checked' : ''}>
        <span class="pt" style="background:${col}"></span>${lab}<span class="n">${counts[k] || 0}</span></label>`).join('');
    box.querySelectorAll('input').forEach(i => i.onchange = () => {
      i.checked ? C.types.add(i.dataset.t) : C.types.delete(i.dataset.t); draw();
    });
  }

  async function geocodeAll(total0) {
    let r = { faits: 0, total: total0 };
    for (let i = 0; i < 500; i++) {
      msg(`Localisation des communes… ${r.faits}/${r.total}`);
      r = await call('carte_geocoder');
      if (!document.getElementById('carteOv')) return;
      if (r.hors_ligne) { toast('Pas de connexion : certaines communes ne sont pas encore localisées', true); break; }
      if (r.faits >= r.total) break;
    }
    msg('');
  }

  async function reload(first = false) {
    const ov = document.getElementById('carteOv');
    if (!ov || !C.map) return;
    const f = ov.querySelector('#cFiltre').value;
    const mi = ov.querySelector('#cMin').value, ma = ov.querySelector('#cMax').value;
    try {
      let d = await call('carte_points', f, mi ? +mi : null, ma ? +ma : null);
      if (first && d.a_geocoder > 0) {
        await geocodeAll(d.a_geocoder);
        if (!document.getElementById('carteOv')) return;
        d = await call('carte_points', f, mi ? +mi : null, ma ? +ma : null);
      }
      if (first && d.annees) {
        ov.querySelector('#cMin').placeholder = d.annees[0];
        ov.querySelector('#cMax').placeholder = d.annees[1];
      }
      C.data = d;
      C.trajData = (C.pid && ov.querySelector('#cTraj')) ? await call('carte_trajectoire', C.pid) : [];
      draw();
      msg(d.points.length ? '' : 'Aucun lieu localisé pour ce choix');
    } catch (e) { msg(e.message); }
  }

  function draw() {
    if (!C.map || !C.data) return;
    C.layer.clearLayers(); C.traj.clearLayers();
    const counts = {};
    C.data.points.forEach(p => counts[p.type] = (counts[p.type] || 0) + 1);
    renderTypes(counts);
    const groups = new Map();
    for (const p of C.data.points) {
      if (!C.types.has(p.type)) continue;
      const k = p.lat.toFixed(4) + ',' + p.lon.toFixed(4);
      if (!groups.has(k)) groups.set(k, { lat: p.lat, lon: p.lon, lieu: p.lieu, evs: [] });
      groups.get(k).evs.push(p);
    }
    const bounds = [];
    for (const g of groups.values()) {
      const byType = {};
      g.evs.forEach(e => byType[e.type] = (byType[e.type] || 0) + 1);
      const dom = Object.entries(byType).sort((a, b) => b[1] - a[1])[0][0];
      const n = g.evs.length;
      const col = TYPES[dom][1];
      const multi = Object.keys(byType).length > 1;
      const m = L.circleMarker([g.lat, g.lon], {
        radius: 5 + 3.2 * Math.sqrt(n), color: multi ? '#2b2a27' : col, weight: multi ? 1.5 : 1,
        fillColor: col, fillOpacity: 0.72, opacity: 0.85,
      });
      m.bindTooltip(`${e_(g.lieu)} : ${n} évènement${n > 1 ? 's' : ''}`);
      m.bindPopup(() => popup(g), { maxWidth: 320 });
      m.addTo(C.layer);
      bounds.push([g.lat, g.lon]);
    }
    // trajectoire
    const ov = document.getElementById('carteOv');
    const tr = (C.trajData || []).filter(p => C.types.has(p.type));
    if (ov && ov.querySelector('#cTraj') && ov.querySelector('#cTraj').checked && tr.length) {
      const ll = tr.map(p => [p.lat, p.lon]);
      L.polyline(ll, { color: '#2f5d50', weight: 3, opacity: 0.85, dashArray: '6 5', interactive: false }).addTo(C.traj);
      const merc = (lat) => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360));
      for (let i = 0; i + 1 < ll.length; i++) {
        const [a, b] = [ll[i], ll[i + 1]];
        if (a[0] === b[0] && a[1] === b[1]) continue;
        const ang = Math.atan2(b[1] - a[1], (merc(b[0]) - merc(a[0])) * 180 / Math.PI) * 180 / Math.PI;
        L.marker([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], {
          interactive: false,
          icon: L.divIcon({ className: 'carte-fleche', html: `<div style="transform:rotate(${ang}deg)"></div>`, iconSize: [0, 0] }),
        }).addTo(C.traj);
      }
      const vus = new Map();
      tr.forEach((p, i) => {
        const k = p.lat.toFixed(4) + ',' + p.lon.toFixed(4);
        if (!vus.has(k)) vus.set(k, { p, n: [] });
        vus.get(k).n.push(i + 1);
      });
      for (const { p, n } of vus.values()) {
        L.marker([p.lat, p.lon], {
          icon: L.divIcon({ className: 'carte-etape', html: n.join(','), iconSize: [18, 18], iconAnchor: [9, 26] }),
          title: tr.filter((_, i) => n.includes(i + 1)).map(x => `${TYPES[x.type][0]} ${x.annee || ''} – ${x.lieu}`).join('\n'),
        }).addTo(C.traj);
        bounds.push([p.lat, p.lon]);
      }
    }
    if (C.fit && bounds.length) {
      C.map.fitBounds(bounds, { padding: [40, 40], maxZoom: 11 });
      C.fit = false;
    }
    stats();
  }

  function popup(g) {
    const byP = new Map();
    for (const e of g.evs) {
      if (!byP.has(e.person_id)) byP.set(e.person_id, { nom: e.nom, evs: [] });
      byP.get(e.person_id).evs.push(e);
    }
    const rows = [...byP.entries()].sort((a, b) => a[1].nom.localeCompare(b[1].nom)).map(([id, x]) =>
      `<div class="ev"><a data-id="${id}">${e_(x.nom)}</a><br>${x.evs.map(e =>
        `<span class="ty" style="background:${TYPES[e.type][1]}"></span>${TYPES[e.type][0]}${e.annee ? ' ' + e.annee : ''}` +
        (e.conjoint ? ` <span class="m">avec ${e_(e.conjoint)}</span>` : '') +
        (e.valeur ? ` <span class="m">(${e_(e.valeur)})</span>` : '')).join('<br>')}</div>`).join('');
    return `<div class="carte-pop"><b class="t">${e_(g.lieu)}</b>${rows}</div>`;
  }

  function stats() {
    const box = document.getElementById('cStats');
    if (!box || !C.data) return;
    const communes = new Set(C.data.points.map(p => p.lat.toFixed(4) + ',' + p.lon.toFixed(4))).size;
    const nl = C.data.non_localises;
    box.innerHTML = `<div>${communes} commune${communes > 1 ? 's' : ''} · ${C.data.points.length} évènement${C.data.points.length > 1 ? 's' : ''}</div>` +
      (nl.n ? `<div style="margin-top:4px"><span class="cnl" id="cNl">${nl.lieux.length} lieu${nl.lieux.length > 1 ? 'x' : ''} non localisé${nl.lieux.length > 1 ? 's' : ''}</span>
        <ul class="cnl-list" id="cNlList" hidden>${nl.lieux.map(l => `<li>${e_(l.lieu)}${l.n > 1 ? ` (${l.n})` : ''}</li>`).join('')}</ul>
        <div class="chint" id="cNlHint" hidden>Lieux à l'étranger, communes introuvables ou en attente de connexion.</div></div>` : '');
    const a = box.querySelector('#cNl');
    if (a) a.onclick = () => { const l = box.querySelector('#cNlList'); l.hidden = !l.hidden; box.querySelector('#cNlHint').hidden = l.hidden; };
  }

  window.openCarte = openCarte;
  window.closeCarte = closeCarte;
})();
