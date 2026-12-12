/* Vue « éventail » de l'ascendance (roue Sosa).
 *
 * Fonction globale :
 *   openEventail(pid) – overlay plein écran : 3 à 7 générations, demi-cercle ou cercle complet,
 *                       coloration par lignée ou par génération ; molette = zoom, glisser = déplacer,
 *                       clic sur une case = ouvre la fiche (focusPerson) ; Échap ou « Fermer ».
 * Appel Python attendu : eventail_svg(pid, gens, demi, coloration) -> chaîne SVG.
 * Impression / PDF (si l'intégration est faite) : print_tree / export_pdf avec
 *   kind = 'eventail' | 'eventail360' (+ suffixe '-gen' pour la coloration par génération).
 */
(function () {
  const CSS = `
  #eventOv { position: fixed; inset: 0; z-index: 900; background: var(--bg, #f4f1ea); display: flex; flex-direction: column; }
  #eventOv .ebar { display: flex; align-items: center; gap: 10px; padding: 8px 14px; border-bottom: 1px solid var(--line, #e2dccf);
    background: var(--panel, #fffdf9); flex-wrap: wrap; }
  #eventOv .ebar h2 { font-size: 16px; margin: 0 8px 0 0; } #eventOv .ebar .sp { flex: 1; }
  #eventOv input, #eventOv select { width: auto; }
  #eventOv .ebar label { font-size: 13px; color: var(--muted, #77726a); }
  #eventOv .seg { display: inline-flex; border: 1px solid var(--line, #e2dccf); border-radius: 8px; overflow: hidden; }
  #eventOv .seg button { border: 0; border-radius: 0; padding: 5px 10px; background: var(--panel, #fffdf9); }
  #eventOv .seg button + button { border-left: 1px solid var(--line, #e2dccf); }
  #eventOv .seg button.on { background: var(--accent, #2f5d50); color: #fff; }
  #eventOv .estage { flex: 1; position: relative; overflow: hidden; cursor: grab; background: #fff; }
  #eventOv .estage.drag { cursor: grabbing; }
  #eventOv .estage svg { position: absolute; inset: 0; width: 100%; height: 100%; user-select: none; }
  #eventOv .ehint { position: absolute; left: 12px; bottom: 10px; font-size: 12px; color: var(--muted, #77726a);
    background: rgba(255,253,249,.9); padding: 3px 8px; border-radius: 6px; pointer-events: none; }
  #eventOv .ezoom { position: absolute; right: 12px; bottom: 10px; display: flex; gap: 4px; }
  #eventOv .ezoom button { width: 32px; padding: 4px 0; }
  `;
  const E = { pid: null, gens: 5, demi: true, col: 'lignee', vb: null, vb0: null, keyH: null };

  function injectCss() {
    if (document.getElementById('eventCss')) return;
    const st = document.createElement('style'); st.id = 'eventCss'; st.textContent = CSS;
    document.head.appendChild(st);
  }
  function closeEventail() {
    const ov = document.getElementById('eventOv');
    if (ov) ov.remove();
    if (E.keyH) { document.removeEventListener('keydown', E.keyH, true); E.keyH = null; }
  }
  const seg = (id, opts, val) => `<span class="seg" id="${id}">${opts.map(([v, l]) =>
    `<button data-v="${v}" class="${String(v) === String(val) ? 'on' : ''}">${l}</button>`).join('')}</span>`;

  async function openEventail(pid) {
    pid = pid || (typeof S !== 'undefined' && S.current);
    if (!pid) { if (typeof toast === 'function') toast("Sélectionne d'abord une personne", true); return; }
    injectCss(); closeEventail();
    E.pid = pid;
    const ov = document.createElement('div');
    ov.id = 'eventOv';
    ov.innerHTML = `
      <div class="ebar">
        <h2>Éventail généalogique</h2>
        <label>Générations</label>${seg('eGens', [3, 4, 5, 6, 7].map(g => [g, g]), E.gens)}
        ${seg('eForme', [[1, 'Demi-cercle'], [0, 'Cercle']], E.demi ? 1 : 0)}
        <label>Couleurs</label>${seg('eCol', [['lignee', 'Par lignée'], ['generation', 'Par génération']], E.col)}
        <span class="sp"></span>
        <button id="ePrint" title="Aperçu imprimable dans le navigateur">Imprimer</button>
        <button id="ePdf">PDF</button>
        <button id="eClose">Fermer</button>
      </div>
      <div class="estage" id="eStage"><div class="ehint">Molette : zoom · glisser : déplacer · clic sur une case : ouvrir la fiche</div>
        <div class="ezoom"><button id="eZin">+</button><button id="eZout">−</button><button id="eZ0" title="Vue entière">⤢</button></div></div>`;
    document.body.appendChild(ov);
    E.keyH = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); closeEventail(); } };
    document.addEventListener('keydown', E.keyH, true);
    ov.querySelector('#eClose').onclick = closeEventail;
    const bindSeg = (id, fn) => ov.querySelectorAll(`#${id} button`).forEach(b => b.onclick = () => {
      ov.querySelectorAll(`#${id} button`).forEach(x => x.classList.toggle('on', x === b)); fn(b.dataset.v); render();
    });
    bindSeg('eGens', v => E.gens = +v);
    bindSeg('eForme', v => E.demi = v === '1');
    bindSeg('eCol', v => E.col = v);
    const kind = () => (E.demi ? 'eventail' : 'eventail360') + (E.col === 'generation' ? '-gen' : '');
    const fmt = () => (E.gens >= 6 ? 'A3' : 'A4');
    ov.querySelector('#ePrint').onclick = () => guard(async () => {
      await call('print_tree', E.pid, kind(), E.gens, fmt()); toast('Aperçu ouvert dans le navigateur');
    });
    ov.querySelector('#ePdf').onclick = () => guard(async () => {
      const b = ov.querySelector('#ePdf'); b.disabled = true; b.textContent = 'Création…';
      try {
        const r = await call('export_pdf', E.pid, kind(), E.gens, fmt());
        if (r && !r.cancelled) toast('PDF enregistré : ' + r.path);
      } finally { b.disabled = false; b.textContent = 'PDF'; }
    });
    ov.querySelector('#eZin').onclick = () => zoomAt(0.8);
    ov.querySelector('#eZout').onclick = () => zoomAt(1.25);
    ov.querySelector('#eZ0').onclick = () => { E.vb = E.vb0.slice(); applyVb(); };
    bindStage(ov.querySelector('#eStage'));
    await render();
  }

  async function render() {
    const st = document.getElementById('eStage');
    if (!st) return;
    let svg;
    try { svg = await call('eventail_svg', E.pid, E.gens, E.demi, E.col); }
    catch (e) { toast(e.message, true); return; }
    st.querySelectorAll('svg').forEach(s => s.remove());
    st.insertAdjacentHTML('afterbegin', svg);
    const el = st.querySelector('svg');
    el.setAttribute('preserveAspectRatio', 'xMidYMid meet');
    E.vb0 = el.getAttribute('viewBox').split(/\s+/).map(Number);
    E.vb = E.vb0.slice();
    applyVb();
  }
  function applyVb() {
    const el = document.querySelector('#eStage svg');
    if (el) el.setAttribute('viewBox', E.vb.map(v => v.toFixed(1)).join(' '));
  }
  // coordonnées écran → coordonnées SVG
  function toSvg(cx, cy) {
    const el = document.querySelector('#eStage svg');
    const pt = el.createSVGPoint(); pt.x = cx; pt.y = cy;
    return pt.matrixTransform(el.getScreenCTM().inverse());
  }
  function zoomAt(f, cx, cy) {
    const el = document.querySelector('#eStage svg');
    if (!el) return;
    const r = el.getBoundingClientRect();
    const p = toSvg(cx ?? r.left + r.width / 2, cy ?? r.top + r.height / 2);
    const w = E.vb[2] * f, h = E.vb[3] * f;
    if (w < E.vb0[2] / 12 || w > E.vb0[2] * 3) return;
    E.vb = [p.x - (p.x - E.vb[0]) * f, p.y - (p.y - E.vb[1]) * f, w, h];
    applyVb();
  }
  function bindStage(st) {
    st.addEventListener('wheel', (ev) => { ev.preventDefault(); zoomAt(ev.deltaY > 0 ? 1.15 : 1 / 1.15, ev.clientX, ev.clientY); }, { passive: false });
    let drag = null;
    st.addEventListener('mousedown', (ev) => {
      if (ev.button !== 0 || ev.target.closest('.ezoom')) return;
      drag = { x: ev.clientX, y: ev.clientY, vb: E.vb.slice(), moved: false };
      st.classList.add('drag');
    });
    window.addEventListener('mousemove', (ev) => {
      if (!drag || !document.getElementById('eventOv')) return;
      const el = st.querySelector('svg'); if (!el) return;
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
      const k = el.getScreenCTM().a; // pixels par unité SVG
      E.vb = [drag.vb[0] - dx / k, drag.vb[1] - dy / k, drag.vb[2], drag.vb[3]];
      applyVb();
    });
    window.addEventListener('mouseup', (ev) => {
      if (!drag) return;
      const d = drag; drag = null; st.classList.remove('drag');
      if (d.moved) return;
      const g = ev.target.closest && ev.target.closest('g.case[data-id]');
      if (g) { closeEventail(); if (typeof focusPerson === 'function') focusPerson(+g.dataset.id); }
    });
  }

  window.openEventail = openEventail;
  window.closeEventail = closeEventail;
})();
