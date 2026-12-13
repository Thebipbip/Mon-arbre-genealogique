/* Analyses de l'arbre : contrôle de cohérence, statistiques, calcul de parenté.
 *
 * Fonctions globales (à appeler depuis index.html) :
 *   openCoherence()          → modale : liste des alertes filtrable par gravité ;
 *                              clic sur une alerte → closeModal(); focusPerson(id)
 *   openStatistiques()       → grande modale : tuiles chiffrées et graphiques SVG
 *   openParente(pidDepart)   → modale : lien de parenté entre pidDepart (A) et une personne B
 *
 * Dépend des helpers globaux d'index.html : call, $, esc, modal, closeModal, guard,
 * focusPerson, toast, S. Appels Python : coherence, statistiques, parente, list_persons, get_person.
 * Le CSS est injecté par ce fichier (préfixe .an-).
 */
(function () {
  const css = `
  .modal.an-wide { width: 860px; }
  .modal.an-full { width: 1100px; max-width: 96vw; max-height: 94vh; }
  .an-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
  .an-head h3 { margin: 0; flex: 1; }
  .an-filters { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-bottom: 10px; }
  .an-filters button { border-radius: 99px; padding: 4px 12px; font-size: 12px; }
  .an-filters button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
  .an-filters input { flex: 1; min-width: 160px; }
  .an-list { display: flex; flex-direction: column; gap: 4px; max-height: 62vh; overflow: auto; }
  .an-al { display: grid; grid-template-columns: 92px 1fr; gap: 10px; align-items: baseline; padding: 7px 10px;
           border: 1px solid var(--line); border-left-width: 4px; border-radius: 8px; background: #fff; cursor: pointer; }
  .an-al:hover { background: var(--bg); }
  .an-al.erreur { border-left-color: var(--bad); } .an-al.attention { border-left-color: var(--warn); }
  .an-al.info { border-left-color: var(--line); }
  .an-badge { font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: .5px; }
  .an-badge.erreur { color: var(--bad); } .an-badge.attention { color: var(--warn); } .an-badge.info { color: var(--muted); }
  .an-al .n { font-weight: 600; } .an-al .m { color: var(--ink); }
  .an-empty { color: var(--muted); padding: 24px; text-align: center; }
  .an-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px; margin-bottom: 14px; }
  .an-tile { border: 1px solid var(--line); border-radius: 8px; background: #fff; padding: 10px 12px; }
  .an-tile .v { font-size: 22px; font-weight: 600; color: var(--accent); line-height: 1.2; }
  .an-tile .l { font-size: 12px; color: var(--muted); }
  .an-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 12px; }
  .an-card { border: 1px solid var(--line); border-radius: 8px; background: #fff; padding: 10px 12px; }
  .an-card h4 { margin: 0 0 8px; font-size: 13px; }
  .an-card .an-none { color: var(--muted); font-size: 12px; }
  .an-legend { font-size: 11px; color: var(--muted); display: flex; gap: 12px; margin-bottom: 4px; }
  .an-legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 4px; vertical-align: -1px; }
  svg.an-bars text { font: 11px "Segoe UI", -apple-system, system-ui, sans-serif; fill: var(--ink); }
  svg.an-bars text.v { fill: var(--muted); }
  .an-old { display: flex; flex-direction: column; gap: 2px; font-size: 12px; }
  .an-old a { cursor: pointer; color: var(--ink); display: flex; justify-content: space-between; padding: 2px 4px; border-radius: 4px; }
  .an-old a:hover { background: var(--bg); color: var(--accent); }
  .an-pick { display: grid; grid-template-columns: 1fr auto 1fr; gap: 10px; align-items: start; }
  .an-pcard { border: 1px solid var(--line); border-radius: 8px; padding: 8px 10px; background: #fff; min-height: 44px; }
  .an-pcard .t { font-size: 11px; text-transform: uppercase; letter-spacing: .6px; color: var(--muted); }
  .an-pcard .n { font-weight: 600; }
  .an-res { max-height: 180px; overflow: auto; margin-top: 4px; }
  .an-res div { padding: 4px 6px; border-radius: 6px; cursor: pointer; font-size: 13px; }
  .an-res div:hover { background: var(--accent-soft); }
  .an-res .d { color: var(--muted); font-size: 12px; margin-left: 6px; }
  .an-out { margin-top: 14px; }
  .an-lien { font-size: 18px; font-weight: 600; color: var(--accent); }
  .an-sub { color: var(--muted); font-size: 12px; margin: 2px 0 8px; }
  .an-path { position: relative; overflow: auto; max-height: 52vh; border: 1px solid var(--line); border-radius: 8px; background: var(--bg); padding: 6px; }
  .an-path .c { position: absolute; width: 150px; height: 46px; box-sizing: border-box; background: #fff; border: 1px solid var(--line);
                border-radius: 8px; padding: 4px 8px; font-size: 12px; cursor: pointer; border-top: 3px solid var(--line); }
  .an-path .c.M { border-top-color: var(--homme); } .an-path .c.F { border-top-color: var(--femme); }
  .an-path .c.end { box-shadow: 0 0 0 2px var(--accent); }
  .an-path .c.anc { background: var(--accent-soft); }
  .an-path .c b { display: block; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .an-path .c span { color: var(--muted); }
  .an-path svg { position: absolute; left: 0; top: 0; pointer-events: none; }
  .an-others { margin-top: 10px; font-size: 13px; }
  .an-others a { color: var(--accent); cursor: pointer; margin-left: 6px; font-size: 12px; }
  `;
  const st = document.createElement('style');
  st.id = 'analyses-css';
  st.textContent = css;
  document.head.appendChild(st);
})();

const AN_GRAV = { erreur: 'Erreur', attention: 'À vérifier', info: 'Info' };

function anModal(html, cls) {
  const m = modal(html);
  if (cls) m.classList.add(cls);
  return m;
}

// ------------------------------------------------------------------ cohérence
async function openCoherence() {
  const m = anModal(`<div class="an-head"><h3>Contrôle de cohérence</h3><button class="small" id="anClose">Fermer</button></div>
    <div class="an-empty">Analyse de l'arbre en cours…</div>`, 'an-wide');
  $('#anClose', m).onclick = closeModal;
  let alertes;
  try { alertes = await call('coherence'); } catch (e) { m.querySelector('.an-empty').textContent = e.message; return; }
  const n = { erreur: 0, attention: 0, info: 0 };
  alertes.forEach(a => n[a.gravite]++);
  let filtre = n.erreur || n.attention ? 'pb' : 'tout';
  m.innerHTML = `<div class="an-head"><h3>Contrôle de cohérence</h3><button class="small" id="anClose">Fermer</button></div>
    <div class="an-filters">
      <button data-f="tout">Tout (${alertes.length})</button>
      <button data-f="pb">Erreurs + à vérifier (${n.erreur + n.attention})</button>
      <button data-f="erreur">Erreurs (${n.erreur})</button>
      <button data-f="attention">À vérifier (${n.attention})</button>
      <button data-f="info">Infos (${n.info})</button>
      <input id="anQ" placeholder="Filtrer (nom, message)…">
    </div><div class="an-list"></div>`;
  $('#anClose', m).onclick = closeModal;
  const list = $('.an-list', m);
  const draw = () => {
    m.querySelectorAll('.an-filters button').forEach(b => b.classList.toggle('on', b.dataset.f === filtre));
    const q = $('#anQ', m).value.trim().toLowerCase();
    const vis = alertes.filter(a => (filtre === 'tout' || (filtre === 'pb' ? a.gravite !== 'info' : a.gravite === filtre))
      && (!q || (a.nom + ' ' + a.message).toLowerCase().includes(q)));
    list.innerHTML = vis.length ? vis.slice(0, 1500).map((a, i) => `<div class="an-al ${a.gravite}" data-i="${alertes.indexOf(a)}">
        <span class="an-badge ${a.gravite}">${AN_GRAV[a.gravite]}</span>
        <div style="flex:1"><span class="n">${esc(a.nom)}</span> — <span class="m">${esc(a.message)}</span></div>${a.autre_id && /^Doublon/.test(a.message) && window.openFusion ? `<button class="small" data-fu="${alertes.indexOf(a)}">Fusionner</button>` : ''}</div>`).join('')
      : `<div class="an-empty">${alertes.length ? 'Aucune alerte pour ce filtre.' : 'Aucune incohérence détectée. Bravo !'}</div>`;
  };
  m.querySelectorAll('.an-filters button').forEach(b => b.onclick = () => { filtre = b.dataset.f; draw(); });
  $('#anQ', m).oninput = draw;
  list.onclick = (e) => {
    const fu = e.target.closest('[data-fu]');
    if (fu) { const a = alertes[+fu.dataset.fu]; closeModal(); openFusion(a.autre_id, a.person_id); return; }
    const el = e.target.closest('.an-al');
    if (!el) return;
    const a = alertes[+el.dataset.i];
    closeModal();
    focusPerson(a.person_id);
  };
  draw();
}

// ------------------------------------------------------------------ statistiques
/* Barres horizontales en SVG. items : [{label, n}] ; opts : {fmt, max, series:[{key,color,label}], labelW} */
function anBars(items, opts = {}) {
  const series = opts.series || [{ key: 'n', color: 'var(--accent)' }];
  const vals = items.flatMap(it => series.map(s => +it[s.key] || 0));
  const max = opts.max || Math.max(1, ...vals);
  const W = 300, LW = opts.labelW || 110, VW = 52, bh = series.length > 1 ? 11 : 12, gap = series.length > 1 ? 2 : 0;
  const rowH = series.length * bh + (series.length - 1) * gap + (series.length > 1 ? 10 : 8);
  const fmt = opts.fmt || (v => v);
  if (!items.length) return '<div class="an-none">Pas assez de données.</div>';
  const H = items.length * rowH;
  let out = `<svg class="an-bars" viewBox="0 0 ${W} ${H}" width="100%" role="img">`;
  items.forEach((it, i) => {
    const y = i * rowH + 4;
    const lab = String(it.label ?? '');
    out += `<text x="${LW - 6}" y="${y + (rowH - 8) / 2 + 4}" text-anchor="end">${esc(lab.length > 18 ? lab.slice(0, 17) + '…' : lab)}<title>${esc(lab)}</title></text>`;
    series.forEach((s, k) => {
      const v = it[s.key];
      const yy = y + k * (bh + gap);
      const w = v ? Math.max(1, (W - LW - VW) * v / max) : 0;
      out += `<rect x="${LW}" y="${yy}" width="${w}" height="${bh}" rx="2" fill="${s.color}"><title>${esc(lab)} : ${v ?? '–'}</title></rect>`;
      out += `<text class="v" x="${LW + w + 4}" y="${yy + bh - 1}">${v == null ? '–' : esc(fmt(v))}</text>`;
    });
  });
  return out + '</svg>';
}

async function openStatistiques() {
  const m = anModal(`<div class="an-head"><h3>Statistiques de l'arbre</h3><button class="small" id="anClose">Fermer</button></div>
    <div class="an-empty">Calcul en cours…</div>`, 'an-full');
  $('#anClose', m).onclick = closeModal;
  let s;
  try { s = await call('statistiques'); } catch (e) { m.querySelector('.an-empty').textContent = e.message; return; }
  const f1 = v => (v == null ? '–' : String(v).replace('.', ','));
  const tile = (v, l) => `<div class="an-tile"><div class="v">${esc(v)}</div><div class="l">${esc(l)}</div></div>`;
  const card = (t, body) => `<div class="an-card"><h4>${esc(t)}</h4>${body}</div>`;
  const sexes = [{ key: 'hommes', color: 'var(--homme)', label: 'Hommes' }, { key: 'femmes', color: 'var(--femme)', label: 'Femmes' }];
  const legend = `<div class="an-legend"><span><i style="background:var(--homme)"></i>Hommes</span><span><i style="background:var(--femme)"></i>Femmes</span></div>`;
  const depNom = c => (typeof DEP_NOMS !== 'undefined' && DEP_NOMS[c]) ? `${c} – ${DEP_NOMS[c]}` : c;
  const ap = s.age_premier_enfant, am = s.age_mariage;
  m.innerHTML = `<div class="an-head"><h3>Statistiques de l'arbre</h3><button class="small" id="anClose">Fermer</button></div>
    <div class="an-tiles">
      ${tile(s.personnes.toLocaleString('fr-FR'), 'personnes')}
      ${tile(s.hommes, 'hommes')}${tile(s.femmes, 'femmes')}${tile(s.inconnu, 'sexe inconnu')}
      ${tile(s.generations, 'générations (ascendance max.)')}
      ${tile(s.couples, 'couples')}
      ${tile(f1(s.enfants_par_couple), 'enfants par couple (moy.)')}
      ${tile(f1(s.age_moyen_deces) + (s.age_moyen_deces != null ? ' ans' : ''), 'âge moyen au décès')}
      ${tile(f1(ap.pere) + ' / ' + f1(ap.mere), 'âge au 1er enfant (père / mère)')}
      ${tile(f1(am.homme) + ' / ' + f1(am.femme), 'âge au mariage (homme / femme)')}
    </div>
    <div class="an-grid">
      ${card('Complétude des fiches', anBars(s.completude.map(c => ({ label: c.label, n: c.pct })), { max: 100, fmt: v => v + ' %', labelW: 120 }))}
      ${card('Espérance de vie par siècle de naissance', s.esperance_vie.length ? legend + anBars(s.esperance_vie, { series: sexes, fmt: v => f1(v) + ' ans', labelW: 60 }) : anBars([]))}
      ${card('Naissances par décennie', anBars(s.naissances_decennie.map(d => ({ label: d.label, n: d.n })), { labelW: 60 }))}
      ${card('Mois de naissance', anBars(s.mois_naissance, { labelW: 50 }))}
      ${card('Mois de décès', anBars(s.mois_deces, { labelW: 50, series: [{ key: 'n', color: 'var(--muted)' }] }))}
      ${card('Noms les plus fréquents', anBars(s.top_noms))}
      ${card('Prénoms masculins', anBars(s.top_prenoms.M, { series: [{ key: 'n', color: 'var(--homme)' }] }))}
      ${card('Prénoms féminins', anBars(s.top_prenoms.F, { series: [{ key: 'n', color: 'var(--femme)' }] }))}
      ${card('Professions', anBars(s.top_professions, { labelW: 130 }))}
      ${card('Communes de naissance', anBars(s.top_communes, { labelW: 130 }))}
      ${card('Départements de naissance', anBars(s.top_departements.map(d => ({ label: depNom(d.label), n: d.n })), { labelW: 130 }))}
      ${card('Personnes les plus âgées', s.plus_ages.length ? `<div class="an-old">${s.plus_ages.map(p =>
        `<a data-id="${p.id}"><span>${esc(p.prenoms || '')} ${esc(p.nom || '')} <span style="color:var(--muted)">${esc(p.dates || '')}</span></span><b>${p.age} ans</b></a>`).join('')}</div>`
        : '<div class="an-none">Pas assez de données.</div>')}
    </div>`;
  $('#anClose', m).onclick = closeModal;
  m.querySelectorAll('.an-old a').forEach(a => a.onclick = () => { closeModal(); focusPerson(+a.dataset.id); });
}

// ------------------------------------------------------------------ parenté
async function openParente(pidDepart) {
  pidDepart = pidDepart || (typeof S !== 'undefined' ? S.current : null);
  if (!pidDepart) { toast('Sélectionne d\'abord une personne', true); return; }
  const st = { a: +pidDepart, b: null, noms: {} };
  const m = anModal(`<div class="an-head"><h3>Calcul de parenté</h3><button class="small" id="anClose">Fermer</button></div>
    <div class="an-pick">
      <div class="an-pcard"><div class="t">Personne A</div><div class="n" id="anA">…</div></div>
      <button class="small" id="anSwap" title="Inverser A et B" style="margin-top:12px">⇄</button>
      <div class="an-pcard"><div class="t">Personne B</div><div class="n" id="anB" style="display:none"></div>
        <input id="anQ" placeholder="Rechercher une personne de l'arbre…" style="width:100%;box-sizing:border-box;margin-top:4px">
        <div class="an-res" id="anRes"></div></div>
    </div><div class="an-out" id="anOut"></div>`, 'an-wide');
  $('#anClose', m).onclick = closeModal;
  const label = p => `${p.prenoms || ''} ${p.nom || ''}`.trim() || `Personne n°${p.id}`;
  const showA = async () => {
    if (!st.noms[st.a]) {
      try { const d = await call('get_person', st.a); st.noms[st.a] = { id: st.a, ...d.fiche, dates: '' }; }
      catch (e) { st.noms[st.a] = { id: st.a, nom: '?' }; }
    }
    $('#anA', m).textContent = label(st.noms[st.a]);
  };
  const showB = () => {
    const el = $('#anB', m);
    if (st.b) { el.style.display = ''; el.innerHTML = `${esc(label(st.noms[st.b]))} <a class="lnk" id="anChg">changer</a>`;
      $('#anQ', m).style.display = 'none'; $('#anRes', m).innerHTML = '';
      $('#anChg', m).onclick = () => { st.b = null; showB(); $('#anOut', m).innerHTML = ''; $('#anQ', m).focus(); };
    } else { el.style.display = 'none'; $('#anQ', m).style.display = ''; }
  };
  let timer = null, seq = 0;
  $('#anQ', m).oninput = (e) => {
    clearTimeout(timer);
    const q = e.target.value.trim();
    timer = setTimeout(() => guard(async () => {
      const my = ++seq;
      if (q.length < 2) { $('#anRes', m).innerHTML = ''; return; }
      const res = (await call('list_persons', q)).filter(p => p.id !== st.a).slice(0, 40);
      if (my !== seq) return;
      res.forEach(p => st.noms[p.id] = p);
      $('#anRes', m).innerHTML = res.length ? res.map(p => `<div data-id="${p.id}">${esc(label(p))}<span class="d">${esc(p.dates || '')}</span></div>`).join('')
        : '<div style="color:var(--muted);cursor:default">Aucun résultat</div>';
    }), 200);
  };
  $('#anRes', m).onclick = (e) => {
    const d = e.target.closest('[data-id]');
    if (!d) return;
    st.b = +d.dataset.id; showB(); compute();
  };
  $('#anSwap', m).onclick = () => { if (!st.b) return; [st.a, st.b] = [st.b, st.a]; showA(); showB(); compute(); };

  async function compute() {
    const out = $('#anOut', m);
    out.innerHTML = '<div class="an-empty">Calcul…</div>';
    let r;
    try { r = await call('parente', st.a, st.b); } catch (e) { out.innerHTML = `<div class="an-empty">${esc(e.message)}</div>`; return; }
    Object.entries(r.personnes || {}).forEach(([id, p]) => { if (p) st.noms[id] = p; });
    if (!r.lien) { out.innerHTML = `<div class="an-lien" style="color:var(--muted)">${esc(r.phrase)}</div>`; return; }
    const anc = (r.ancetre_commun || []).map(i => label(st.noms[i] || { id: i })).join(' et ');
    const sub = [];
    if (r.degre_civil != null) sub.push(`parenté au ${r.degre_civil}${r.degre_civil === 1 ? 'er' : 'e'} degré (droit civil)`);
    if (r.type === 'alliance') sub.push('lien par alliance');
    if (anc && r.type === 'sang' && r.generations[0] && r.generations[1]) sub.push(`ancêtre${r.ancetre_commun.length > 1 ? 's' : ''} commun${r.ancetre_commun.length > 1 ? 's' : ''} : ${anc}`);
    if (r.consanguinite) sub.push('plusieurs lignes de parenté (consanguinité)');
    out.innerHTML = `<div class="an-lien">${esc(r.lien.charAt(0).toUpperCase() + r.lien.slice(1))}</div>
      <div>${esc(r.phrase)}</div><div class="an-sub">${esc(sub.join(' · '))}</div>
      <div class="an-path" id="anPath"></div>
      ${r.autres && r.autres.length ? `<div class="an-others"><b>Autres liens :</b> ${r.autres.map((o, i) =>
        `<div>• ${esc(o.lien)}${o.degre_civil != null ? ` (${o.degre_civil}e degré)` : ''}<a data-i="${i}">voir le chemin</a></div>`).join('')}</div>` : ''}`;
    drawPath($('#anPath', out), r.chemin, r.ancetre_commun || [], r.etapes || []);
    out.querySelectorAll('.an-others a').forEach(a => a.onclick = () => {
      const o = r.autres[+a.dataset.i];
      drawPath($('#anPath', out), o.chemin, o.ancetre_commun || [], o.etapes || []);
    });
  }

  /* Chemin en petits cartons : la hauteur suit la génération (ancêtre commun en haut),
     branche de A à gauche, branche de B à droite, conjoints côte à côte (trait pointillé). */
  function drawPath(box, chemin, ancs, etapes) {
    const W = 150, H = 46, DX = 180, DY = 64, PAD = 10;
    const lvl = [0], col = [0];
    for (let i = 1; i < chemin.length; i++) {
      const e = etapes[i - 1];
      lvl.push(lvl[i - 1] + (e === 'up' ? 1 : e === 'down' ? -1 : 0));
      let c = col[i - 1];
      if (e === 'side') c += 1;
      else if (e === 'down' && etapes[i - 2] === 'up') { col[i - 1] += 0.5; c += 1; }  // sommet : entre les deux branches
      col.push(c);
    }
    const top = Math.max(...lvl), bottom = Math.min(...lvl);
    const pos = chemin.map((id, i) => ({ x: PAD + col[i] * DX, y: PAD + (top - lvl[i]) * DY }));
    const width = PAD * 2 + Math.max(...col) * DX + W, height = PAD * 2 + (top - bottom) * DY + H;
    let svg = `<svg width="${width}" height="${height}">`;
    for (let i = 1; i < chemin.length; i++) {
      const a = pos[i - 1], b = pos[i], side = etapes[i - 1] === 'side';
      svg += `<line x1="${a.x + W / 2}" y1="${a.y + H / 2}" x2="${b.x + W / 2}" y2="${b.y + H / 2}" stroke="${side ? 'var(--femme)' : 'var(--accent)'}" stroke-width="2" ${side ? 'stroke-dasharray="5 4"' : ''}/>`;
    }
    svg += '</svg>';
    box.style.height = (height + 12) + 'px';
    box.innerHTML = `<div style="position:relative;width:${width}px;height:${height}px;margin:0 auto">` + svg + chemin.map((id, i) => {
      const p = st.noms[id] || { id };
      const cls = ['c', p.sexe || '', (i === 0 || i === chemin.length - 1) ? 'end' : '', ancs.includes(id) ? 'anc' : ''].join(' ');
      return `<div class="${cls}" data-id="${id}" style="left:${pos[i].x}px;top:${pos[i].y}px" title="${esc(label(p))}">
        <b>${esc(label(p))}</b><span>${esc(p.dates || '')}${i === 0 ? ' · A' : i === chemin.length - 1 ? ' · B' : ''}</span></div>`;
    }).join('') + '</div>';
    box.querySelectorAll('.c').forEach(c => c.onclick = () => { closeModal(); focusPerson(+c.dataset.id); });
  }
  showA(); showB();
  $('#anQ', m).focus();
}

