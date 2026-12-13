/* Frise chronologique d'une vie (vue plein écran). Appel : openFrise(pid). */
(function () {
  const css = `
  #friseOv{position:fixed;inset:0;background:var(--bg,#f4f1ea);z-index:900;display:flex;flex-direction:column}
  #friseOv .fh{display:flex;align-items:center;gap:12px;padding:12px 18px;border-bottom:1px solid var(--line);background:#fffdf8}
  #friseOv .fh h2{font-size:17px;margin:0;font-weight:600}#friseOv .fh .sp{flex:1}
  #friseOv .fb{overflow:auto;padding:16px 22px 30px}
  #friseOv svg text{font-family:inherit}
  #friseOv .ft{width:100%;border-collapse:collapse;margin-top:18px;font-size:13.5px;background:#fff;border-radius:8px;overflow:hidden}
  #friseOv .ft td{padding:7px 10px;border-top:1px solid var(--line);vertical-align:top}
  #friseOv .ft tr.h td{color:var(--muted);font-style:italic}
  #friseOv .ft tr.fa td:nth-child(3){color:#7a5a2f}
  #friseOv .ft .age{color:var(--muted);white-space:nowrap}
  #friseOv .leg{display:flex;gap:16px;font-size:12.5px;color:var(--muted);margin:4px 0 8px;flex-wrap:wrap}
  #friseOv .leg i{display:inline-block;width:12px;height:12px;border-radius:3px;vertical-align:-2px;margin-right:5px}
  #friseOv a.pl{color:var(--accent);cursor:pointer}
  @media print{body>*:not(#friseOv){display:none!important}#friseOv{position:static}#friseOv .fh button,#friseOv .fh label{display:none}#friseOv .fb{overflow:visible}}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const C = { perso: '#2f5d50', famille: '#b07a2a', profession: '#5b7fa6', domicile: '#8a6fae', histoire: '#9a948a', guerre: '#c9a3a3' };
  const e = (s) => esc(s == null ? '' : String(s));

  window.closeFrise = () => { const o = document.getElementById('friseOv'); if (o) o.remove(); document.removeEventListener('keydown', escK, true); };
  function escK(ev) { if (ev.key === 'Escape') { ev.stopPropagation(); closeFrise(); } }

  window.openFrise = async function (pid) {
    if (!pid) return toast("Sélectionne d'abord une personne", true);
    let d;
    try { d = await call('frise', pid); } catch (err) { return toast(err.message || String(err), true); }
    closeFrise();
    const ov = document.createElement('div'); ov.id = 'friseOv';
    ov.innerHTML = `<div class="fh"><h2>Frise chronologique — ${e(d.personne.nom)}</h2>
      <span class="count">${d.personne.debut} – ${d.personne.vivant ? "aujourd'hui" : d.personne.fin}</span>
      <label style="display:flex;gap:6px;align-items:center;font-size:13px"><input type="checkbox" id="frH" checked style="width:auto"> Histoire de France</label>
      <span class="sp"></span><button id="frP">Imprimer</button><button id="frX">Fermer</button></div>
      <div class="fb"><div class="leg"><span><i style="background:${C.perso}"></i>Sa vie</span><span><i style="background:${C.famille}"></i>Famille</span>
      <span><i style="background:${C.profession}"></i>Professions</span><span><i style="background:${C.domicile}"></i>Domiciles</span>
      <span><i style="background:${C.guerre}"></i>Guerres et grands événements</span></div><div id="frS"></div><table class="ft" id="frT"></table></div>`;
    document.body.appendChild(ov);
    document.addEventListener('keydown', escK, true);
    $('#frX', ov).onclick = closeFrise;
    $('#frP', ov).onclick = () => window.print();
    const draw = () => { $('#frS', ov).innerHTML = svg(d, $('#frH', ov).checked, $('#frS', ov).clientWidth || 1200); table(d, $('#frH', ov).checked); bind(); };
    const bind = () => ov.querySelectorAll('[data-pid]').forEach(el => el.onclick = () => { closeFrise(); focusPerson(+el.dataset.pid); });
    $('#frH', ov).onchange = draw;
    window.addEventListener('resize', draw, { once: true });
    draw();
  };

  function lanes(items, x, w0) {
    // place les étiquettes sur des lignes successives pour éviter les chevauchements
    const ends = [];
    return items.map(it => {
      const x0 = x(it.annee), w = Math.min(260, (it.label.length * 6.4) + 14);
      let l = ends.findIndex(end => end < x0 - 4);
      if (l < 0) { l = ends.length; ends.push(0); }
      ends[l] = x0 + w;
      return { ...it, lane: l, x0, w };
    });
  }

  function svg(d, showH, W) {
    const P = d.personne, a0 = P.debut - 2, a1 = P.fin + 2;
    const L = 30, R = 30, x = (y) => L + (y - a0) / (a1 - a0) * (W - L - R);
    const perso = d.evenements.filter(v => v.categorie === 'perso').map(v => ({ ...v, label: `${v.titre}${v.age != null && v.titre !== 'Naissance' ? ' (' + v.age + ' ans)' : ''}` }));
    const fam = d.evenements.filter(v => v.categorie === 'famille').map(v => ({ ...v, label: v.titre }));
    const lp = lanes(perso, x), lf = lanes(fam, x);
    const nP = Math.max(1, ...lp.map(v => v.lane + 1)), nF = Math.max(0, ...lf.map(v => v.lane + 1));
    const LH = 22, top = 14;
    const yBar = top + nP * LH + 18;
    const yFam = yBar + 26;
    const yPer = yFam + nF * LH + 22;
    const types = ['profession', 'domicile'];
    const per = d.periodes;
    const rowsPer = [];
    per.forEach(pp => { let r = rowsPer.findIndex(row => row.t === pp.type && row.end <= pp.debut); if (r < 0) { rowsPer.push({ t: pp.type, end: 0 }); r = rowsPer.length - 1; } rowsPer[r].end = pp.fin; pp.row = r; });
    const yHist = yPer + rowsPer.length * 26 + (rowsPer.length ? 18 : 0);
    const hist = showH ? d.histoire : [];
    const hp = lanes(hist.map(h => ({ ...h, annee: h.debut, label: h.titre })), x);
    const nH = showH ? Math.max(1, ...hp.map(v => v.lane + 1)) : 0;
    const H = yHist + nH * LH + 40;
    let s = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg" style="background:#fffdf8;border:1px solid var(--line);border-radius:10px">`;
    // bandes des périodes historiques longues
    if (showH) hist.filter(h => h.fin > h.debut).forEach(h => {
      const guerre = /guerre|révolution/i.test(h.titre);
      s += `<rect x="${x(Math.max(h.debut, a0))}" y="0" width="${Math.max(2, x(Math.min(h.fin + 1, a1)) - x(Math.max(h.debut, a0)))}" height="${H - 26}" fill="${guerre ? C.guerre : '#e9e4d8'}" opacity="${guerre ? .28 : .35}"><title>${e(h.titre)} (${h.debut}-${h.fin})</title></rect>`;
    });
    // graduations
    const step = (a1 - a0) > 120 ? 20 : (a1 - a0) > 50 ? 10 : 5;
    for (let y = Math.ceil(a0 / step) * step; y <= a1; y += step) {
      s += `<line x1="${x(y)}" x2="${x(y)}" y1="${top - 6}" y2="${H - 26}" stroke="#e2ddd1" stroke-dasharray="2 4"/><text x="${x(y)}" y="${H - 9}" font-size="11.5" text-anchor="middle" fill="#8a8478">${y}</text>`;
    }
    // barre de vie
    s += `<rect x="${x(P.debut)}" y="${yBar - 7}" width="${Math.max(4, x(P.fin) - x(P.debut))}" height="14" rx="7" fill="${C.perso}" opacity=".9"/>`;
    if (P.vivant) s += `<text x="${x(P.fin) + 6}" y="${yBar + 4}" font-size="11" fill="${C.perso}">aujourd'hui</text>`;
    // âges sur la barre
    for (let ag = 10; P.debut + ag < P.fin; ag += 10) s += `<text x="${x(P.debut + ag)}" y="${yBar + 3.5}" font-size="9" fill="#fff" text-anchor="middle">${ag}</text>`;
    const mark = (v, yLabel, col, up) => {
      const xx = v.x0, ly = yLabel, droite = xx + v.w > W - 12;
      return `<g ${v.lien_id ? `data-pid="${v.lien_id}" style="cursor:pointer"` : ''}><line x1="${xx}" x2="${xx}" y1="${up ? ly + 4 : yBar + 7}" y2="${up ? yBar - 7 : ly - 12}" stroke="${col}" stroke-width="1" opacity=".55"/>
        <circle cx="${xx}" cy="${up ? yBar : yBar}" r="${up ? 5.5 : 4}" fill="#fff" stroke="${col}" stroke-width="2"/>
        <text x="${droite ? xx - 5 : xx + 5}" text-anchor="${droite ? 'end' : 'start'}" y="${ly}" font-size="12.5" fill="${col}" font-weight="${up ? 600 : 500}">${e(v.label)}<title>${e(v.date_aff)}${v.lieu ? ' · ' + e(v.lieu) : ''}${v.detail ? ' · ' + e(v.detail) : ''}</title></text></g>`;
    };
    lp.forEach(v => { s += mark(v, top + (nP - 1 - v.lane) * LH + 12, C.perso, true); });
    lf.forEach(v => { s += mark(v, yFam + v.lane * LH + 12, C.famille, false); });
    per.forEach(pp => {
      const yy = yPer + pp.row * 26, col = C[pp.type] || C.profession;
      const x1 = x(pp.debut), x2 = Math.max(x1 + 6, x(pp.fin));
      const lab = pp.titre + (pp.lieu ? ' · ' + pp.lieu : ''), dedans = (x2 - x1) > lab.length * 6.3 + 12;
      s += `<rect x="${x1}" y="${yy}" width="${x2 - x1}" height="18" rx="5" fill="${col}" opacity=".85"/><text x="${dedans ? x1 + 6 : x2 + 6}" y="${yy + 13}" font-size="11.5" fill="${dedans ? '#fff' : col}">${e(pp.titre)}${pp.lieu ? ' · ' + e(pp.lieu) : ''}<title>${pp.debut}${pp.fin_aff ? '-' + pp.fin_aff : ''}</title></text>`;
    });
    if (showH) hp.forEach(h => {
      const yy = yHist + h.lane * LH + 12;
      const dr = h.x0 + h.w > W - 12;
      s += `<circle cx="${h.x0}" cy="${yy - 4}" r="3" fill="${C.histoire}"/><text x="${dr ? h.x0 - 6 : h.x0 + 6}" text-anchor="${dr ? 'end' : 'start'}" y="${yy}" font-size="11.5" fill="#6f695e">${e(h.titre)}${h.age != null && h.age >= 0 && h.debut <= P.fin ? ' (' + h.age + ' ans)' : ''}<title>${h.debut}${h.fin > h.debut ? '-' + h.fin : ''}${h.detail ? ' · ' + e(h.detail) : ''}</title></text>`;
    });
    return s + '</svg>';
  }

  function table(d, showH) {
    const rows = d.evenements.map(v => ({ k: v.date, an: v.annee, date: v.date_aff, age: v.age, t: v.titre, det: [v.lieu, v.detail].filter(Boolean).join(' · '), cls: v.categorie === 'famille' ? 'fa' : '', pid: v.lien_id }))
      .concat(d.periodes.map(p => ({ k: String(p.debut), an: p.debut, date: p.debut + (p.fin_aff ? '–' + p.fin_aff : ''), age: p.age, t: (p.type === 'domicile' ? 'Domicile : ' : 'Profession : ') + p.titre, det: p.lieu, cls: '' })))
      .concat(showH ? d.histoire.map(h => ({ k: String(h.debut) + 'z', an: h.debut, date: h.debut + (h.fin > h.debut ? '–' + h.fin : ''), age: h.age != null && h.age >= 0 ? h.age : null, t: h.titre, det: h.detail, cls: 'h' })) : [])
      .sort((a, b) => a.k < b.k ? -1 : a.k > b.k ? 1 : 0);
    document.getElementById('frT').innerHTML = `<tr><td><b>Date</b></td><td><b>Âge</b></td><td><b>Événement</b></td><td><b>Détails</b></td></tr>` +
      rows.map(r => `<tr class="${r.cls}"><td style="white-space:nowrap">${e(r.date)}</td><td class="age">${r.age != null ? r.age + ' ans' : ''}</td>
        <td>${r.pid ? `<a class="pl" data-pid="${r.pid}">${e(r.t)}</a>` : e(r.t)}</td><td>${e(r.det)}</td></tr>`).join('');
  }
})();
