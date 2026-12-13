/* Arbre complet interactif (zoom, déplacement, recherche). Appel : openArbreComplet(pid).
   Disposition calculée par ELK (Eclipse Layout Kernel, elkjs, licence EPL-2.0) : ui/vendor/elk. */
(function () {
  const st = document.createElement('style');
  st.textContent = `
  #acOv{position:fixed;inset:0;background:var(--bg,#f4f1ea);z-index:900;display:flex;flex-direction:column}
  #acOv .ah{display:flex;align-items:center;gap:10px;padding:10px 16px;border-bottom:1px solid var(--line);background:#fffdf8;flex-wrap:wrap}
  #acOv .ah h2{font-size:17px;margin:0;font-weight:600}#acOv .ah .sp{flex:1}
  #acOv .ah select,#acOv .ah input{width:auto}
  #acOv .ac-zone{flex:1;position:relative;overflow:hidden;cursor:grab}
  #acOv .ac-zone.drag{cursor:grabbing}
  #acOv svg{position:absolute;inset:0;width:100%;height:100%;user-select:none}
  #acOv .msg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--muted);font-size:15px}
  #acOv .zb{position:absolute;right:14px;bottom:14px;display:flex;flex-direction:column;gap:6px}
  #acOv .zb button{width:38px;height:38px;font-size:18px;padding:0}
  #acOv g.p{cursor:pointer} #acOv g.p:hover rect.b{stroke:var(--accent);stroke-width:2}
  #acOv g.p.cur rect.b{stroke:var(--accent);stroke-width:3}
  #acOv g.p.trouve rect.b{stroke:#c9a35b;stroke-width:3}
  #acOv .acl{position:absolute;left:14px;bottom:14px;font-size:12px;color:var(--muted);background:#fffdf8cc;padding:4px 8px;border-radius:6px}`;
  document.head.appendChild(st);
  const W = 196, H = 64;
  let elkPret = null;
  const chargerElk = () => elkPret || (elkPret = new Promise((ok, ko) => {
    if (window.ELK) return ok();
    const s = document.createElement('script'); s.src = 'vendor/elk/elk.bundled.js'; s.onload = ok; s.onerror = () => ko(new Error('Bibliothèque de disposition introuvable'));
    document.head.appendChild(s);
  }));

  window.closeArbreComplet = () => { const o = document.getElementById('acOv'); if (o) o.remove(); document.removeEventListener('keydown', escK, true); };
  function escK(e) { if (e.key === 'Escape' && !document.querySelector('.modal-back:not(.hidden)')) { e.stopPropagation(); closeArbreComplet(); } }

  window.openArbreComplet = async function (pid) {
    closeArbreComplet();
    const ov = document.createElement('div'); ov.id = 'acOv';
    ov.innerHTML = `<div class="ah"><h2>Arbre complet</h2>
      <select id="acMode"><option value="tout">Tout l'arbre</option><option value="lignee">Ancêtres et descendants de la personne choisie</option></select>
      <input id="acQ" placeholder="Trouver une personne…" style="min-width:220px"><span class="count" id="acN"></span>
      <span class="sp"></span><button id="acSvg">Enregistrer l'image (SVG)</button><button id="acX">Fermer</button></div>
      <div class="ac-zone"><div class="msg">Calcul de la disposition…</div></div>`;
    document.body.appendChild(ov);
    document.addEventListener('keydown', escK, true);
    $('#acX', ov).onclick = closeArbreComplet;
    const zone = $('.ac-zone', ov);
    let vue = { x: 0, y: 0, k: 1 }, svgEl = null, g = null, data = null, layout = null;
    const appliquer = () => { if (g) g.setAttribute('transform', `translate(${vue.x},${vue.y}) scale(${vue.k})`); };
    const ajuster = () => {
      if (!layout) return;
      const r = zone.getBoundingClientRect();
      const k = Math.min(1.2, Math.min((r.width - 40) / layout.width, (r.height - 40) / layout.height));
      vue = { k, x: (r.width - layout.width * k) / 2, y: (r.height - layout.height * k) / 2 }; appliquer();
    };
    const centrerSur = (id, k) => {
      const n = layout && layout.children.find(c => c.id === 'p' + id);
      if (!n) return;
      const r = zone.getBoundingClientRect();
      vue.k = k || Math.max(vue.k, 0.9);
      vue.x = r.width / 2 - (n.x + W / 2) * vue.k; vue.y = r.height / 2 - (n.y + H / 2) * vue.k; appliquer();
    };

    async function calculer() {
      zone.innerHTML = '<div class="msg">Calcul de la disposition…</div>';
      await new Promise(r => setTimeout(r, 30));
      try {
        await chargerElk();
        data = await call('arbre_complet', pid || null, $('#acMode', ov).value);
      } catch (e) { zone.innerHTML = `<div class="msg">${esc(e.message || String(e))}</div>`; return; }
      $('#acN', ov).textContent = `${data.personnes.length} personne(s)` + (data.personnes.length < data.total ? ` sur ${data.total}` : '');
      if (!data.personnes.length) { zone.innerHTML = '<div class="msg">Arbre vide.</div>'; return; }
      if (data.personnes.length > 2500 && $('#acMode', ov).value === 'tout')
        zone.innerHTML = `<div class="msg">Arbre très grand (${data.personnes.length} personnes) : la disposition peut prendre un moment…</div>`;
      await new Promise(r => setTimeout(r, 30));
      const children = data.personnes.map(p => ({ id: 'p' + p.id, width: W, height: H }))
        .concat(data.familles.map(f => ({ id: f.id, width: 6, height: 6 })));
      const edges = [];
      data.familles.forEach(f => {
        f.parents.forEach(p => edges.push({ id: `e${p}_${f.id}`, sources: ['p' + p], targets: [f.id] }));
        f.enfants.forEach(c => edges.push({ id: `e${f.id}_${c}`, sources: [f.id], targets: ['p' + c] }));
      });
      const elk = new ELK();
      try {
        layout = await elk.layout({ id: 'root', children, edges, layoutOptions: {
          'elk.algorithm': 'layered', 'elk.direction': 'DOWN', 'elk.edgeRouting': 'ORTHOGONAL',
          'elk.spacing.nodeNode': '22', 'elk.layered.spacing.nodeNodeBetweenLayers': '34',
          'elk.layered.spacing.edgeNodeBetweenLayers': '14', 'elk.layered.nodePlacement.strategy': 'NETWORK_SIMPLEX',
          'elk.layered.crossingMinimization.strategy': 'LAYER_SWEEP', 'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
          'elk.padding': '[top=30,left=30,bottom=30,right=30]' } });
      } catch (e) { zone.innerHTML = `<div class="msg">Disposition impossible : ${esc(e.message || String(e))}</div>`; return; }
      dessiner();
    }

    function dessiner() {
      const pers = Object.fromEntries(data.personnes.map(p => [p.id, p]));
      const pos = Object.fromEntries(layout.children.map(c => [c.id, c]));
      let s = `<svg xmlns="http://www.w3.org/2000/svg"><g id="acG">`;
      (layout.edges || []).forEach(e => (e.sections || []).forEach(sec => {
        const pts = [sec.startPoint, ...(sec.bendPoints || []), sec.endPoint];
        s += `<path d="M${pts.map(p => p.x + ',' + p.y).join(' L')}" fill="none" stroke="#b9b2a3" stroke-width="1.6"/>`;
      }));
      data.familles.forEach(f => { const n = pos[f.id]; if (n) s += `<circle cx="${n.x + 3}" cy="${n.y + 3}" r="4" fill="#b9b2a3"/>`; });
      data.personnes.forEach(p => {
        const n = pos['p' + p.id]; if (!n) return;
        const col = p.sexe === 'M' ? '#5b7fa6' : p.sexe === 'F' ? '#b5708a' : '#9a948a';
        const nom = (p.nom || '').toUpperCase(), pr = p.prenoms || '';
        const cut = (t, m) => t.length > m ? t.slice(0, m - 1) + '…' : t;
        s += `<g class="p${p.id === pid ? ' cur' : ''}" data-id="${p.id}" transform="translate(${n.x},${n.y})">
          <rect class="b" width="${W}" height="${H}" rx="8" fill="#fffdf8" stroke="#d9d2c3"/>
          <rect width="${W}" height="5" rx="2" fill="${col}"/>
          <text x="10" y="23" font-size="13" font-weight="600" fill="#2a2620">${esc(cut(nom, 22))}</text>
          <text x="10" y="39" font-size="12.5" fill="#2a2620">${esc(cut(pr, 26))}</text>
          <text x="10" y="55" font-size="11" fill="#8a8478">${esc(cut([p.dates, p.lieu].filter(Boolean).join(' · '), 30))}</text>
          ${p.insee ? `<text x="${W - 9}" y="20" font-size="9" text-anchor="end" fill="#2f5d50">INSEE</text>` : ''}
          <title>${esc(pr + ' ' + nom)}${p.dates ? ' (' + esc(p.dates) + ')' : ''}</title></g>`;
      });
      s += `</g></svg><div class="zb"><button id="zP" title="Zoomer">+</button><button id="zM" title="Dézoomer">−</button><button id="zF" title="Tout voir">⤢</button></div>
        <div class="acl">Molette : zoom · glisser : déplacer · clic : ouvrir la fiche</div>`;
      zone.innerHTML = s;
      svgEl = $('svg', zone); g = $('#acG', zone);
      layout.width = layout.width || 800; layout.height = layout.height || 600;
      if (pid && pos['p' + pid]) centrerSur(pid, 0.9); else ajuster();
      $('#zP', zone).onclick = () => zoomA(1.25); $('#zM', zone).onclick = () => zoomA(0.8); $('#zF', zone).onclick = ajuster;
      zone.querySelectorAll('g.p').forEach(el => el.addEventListener('click', (e) => { if (bouge) return; closeArbreComplet(); focusPerson(+el.dataset.id); }));
    }

    const zoomA = (f, cx, cy) => {
      const r = zone.getBoundingClientRect();
      cx = cx ?? r.width / 2; cy = cy ?? r.height / 2;
      const k = Math.min(3, Math.max(0.05, vue.k * f)); f = k / vue.k;
      vue.x = cx - (cx - vue.x) * f; vue.y = cy - (cy - vue.y) * f; vue.k = k; appliquer();
    };
    zone.addEventListener('wheel', (e) => { e.preventDefault(); const r = zone.getBoundingClientRect(); zoomA(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top); }, { passive: false });
    let dep = null, bouge = false;
    zone.addEventListener('mousedown', (e) => { if (e.button !== 0 || e.target.closest('.zb')) return; dep = { x: e.clientX, y: e.clientY, vx: vue.x, vy: vue.y }; bouge = false; zone.classList.add('drag'); });
    window.addEventListener('mousemove', (e) => { if (!dep) return; const dx = e.clientX - dep.x, dy = e.clientY - dep.y; if (Math.abs(dx) + Math.abs(dy) > 4) bouge = true; vue.x = dep.vx + dx; vue.y = dep.vy + dy; appliquer(); });
    window.addEventListener('mouseup', () => { dep = null; zone.classList.remove('drag'); setTimeout(() => { bouge = false; }, 0); });

    let tq;
    $('#acQ', ov).oninput = (e) => { clearTimeout(tq); tq = setTimeout(() => {
      const q = e.target.value.trim().toLowerCase(); zone.querySelectorAll('g.p.trouve').forEach(x => x.classList.remove('trouve'));
      if (!q || !data) return;
      const hits = data.personnes.filter(p => `${p.prenoms} ${p.nom} ${p.nom} ${p.prenoms}`.toLowerCase().includes(q));
      hits.forEach(p => { const el = zone.querySelector(`g.p[data-id="${p.id}"]`); if (el) el.classList.add('trouve'); });
      if (hits.length) centrerSur(hits[0].id);
      $('#acN', ov).textContent = `${hits.length} trouvée(s) sur ${data.personnes.length}`;
    }, 250); };
    $('#acMode', ov).onchange = calculer;
    $('#acSvg', ov).onclick = () => {
      if (!layout) return;
      const clone = g.cloneNode(true); clone.removeAttribute('transform');
      const txt = `<svg xmlns="http://www.w3.org/2000/svg" width="${layout.width}" height="${layout.height}" viewBox="0 0 ${layout.width} ${layout.height}" font-family="Segoe UI, Helvetica, Arial, sans-serif"><rect width="100%" height="100%" fill="#f4f1ea"/>${clone.innerHTML}</svg>`;
      guard(async () => { const r = await call('save_text_file', 'Arbre complet.svg', txt, 'Image SVG', 'svg'); if (r && !r.cancelled) toast('Image enregistrée'); });
    };
    if (!pid) $('#acMode', ov).querySelector('[value=lignee]').disabled = true;
    calculer();
  };
})();
