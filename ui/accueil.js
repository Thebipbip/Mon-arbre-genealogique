/* Page d'accueil, navigation précédent/suivant, raccourcis clavier, favoris, affiche grand format. */
(function () {
  const css = `
  #navbar{display:flex;gap:6px;align-items:center;padding:8px 14px 0}
  #navbar button{padding:4px 10px;font-size:13px}#navbar button:disabled{opacity:.35;cursor:default}
  .acc{max-width:980px;margin:0 auto;padding:10px 22px 30px}
  .acc h2{font-size:22px;font-weight:600;margin:8px 0 2px}.acc .sous{color:var(--muted);margin-bottom:16px}
  .acc .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:16px}
  .acc .kpi{background:var(--panel,#fffdf8);border:1px solid var(--line);border-radius:10px;padding:12px 14px;cursor:default}
  .acc .kpi.cl{cursor:pointer}.acc .kpi.cl:hover{border-color:var(--accent)}
  .acc .kpi b{display:block;font-size:24px;font-weight:600;color:var(--accent)}.acc .kpi span{color:var(--muted);font-size:12.5px}
  .acc .cols{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:900px){.acc .cols{grid-template-columns:1fr}}
  .acc .bloc{background:var(--panel,#fffdf8);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
  .acc .bloc h3{margin:0 0 8px;font-size:12px;text-transform:uppercase;letter-spacing:.6px;color:#7a5a2f;display:flex;justify-content:space-between}
  .acc .bloc h3 a{text-transform:none;letter-spacing:0;color:var(--accent);cursor:pointer;font-weight:400;font-size:12.5px}
  .acc .ln{display:flex;gap:8px;align-items:center;padding:4px 0;border-top:1px solid var(--line);font-size:13.5px}.acc .ln:first-of-type{border-top:0}
  .acc .ln a{color:var(--ink);cursor:pointer}.acc .ln a:hover{color:var(--accent)}.acc .ln .count{margin-left:auto}
  .acc .ln i.M,.acc .ln i.F,.acc .ln i.U{width:8px;height:8px;border-radius:50%;background:var(--homme,#4a76a8);flex:none}.acc .ln i.F{background:var(--femme,#b0657f)}.acc .ln i.U{background:#9a948a}
  .acc .jg{display:grid;grid-template-columns:150px 1fr 70px;gap:8px;align-items:center;font-size:13px;padding:3px 0}
  .acc .jg .bar{height:8px;border-radius:9px;background:var(--line);overflow:hidden}.acc .jg .bar i{display:block;height:100%;background:var(--accent)}
  .acc .vide{color:var(--muted);font-size:13px}
  .plist .grp{font-size:11px;text-transform:uppercase;letter-spacing:.6px;color:var(--muted);margin:6px 4px 2px}
  .star{font-size:15px;line-height:1;padding:3px 8px}
  .reperes{margin:6px 0 4px;padding:7px 10px;border:1px solid var(--line);border-radius:8px;font-size:13px;color:var(--muted)}
  .reperes b{color:var(--ink);font-weight:600}.reperes .al{color:var(--warn,#c0802a);margin-top:3px}
  #affPrev{width:100%;height:340px;border:1px solid var(--line);border-radius:8px;background:#fff;overflow:hidden;position:relative}
  #affPrev iframe{border:0;transform-origin:0 0;position:absolute;left:0;top:0}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const e = (s) => esc(s == null ? '' : String(s));

  // ------------------------------------------------------------ navigation
  const N = { hist: [], i: -1, saut: false };
  window.navNoter = function (id) {
    if (!id || N.saut) { N.saut = false; majNav(); return; }
    if (N.hist[N.i] === id) return majNav();
    N.hist = N.hist.slice(0, N.i + 1); N.hist.push(id);
    if (N.hist.length > 100) N.hist.shift();
    N.i = N.hist.length - 1; majNav();
  };
  function aller(d) {
    const j = N.i + d;
    if (j < 0 || j >= N.hist.length) return;
    N.i = j; N.saut = true; focusPerson(N.hist[j]);
  }
  function majNav() {
    const p = document.getElementById('navPrec'), s = document.getElementById('navSuiv');
    if (p) p.disabled = N.i <= 0; if (s) s.disabled = N.i < 0 || N.i >= N.hist.length - 1;
  }
  window.navPrecedent = () => aller(-1);
  window.navSuivant = () => aller(1);
  window.afficherAccueil = async function () {
    S.current = null; S.detail = null; S.props = {};
    renderFamily(); renderFiche(); if (window.renderProps) renderProps(); refreshList();
  };

  // ------------------------------------------------------------ raccourcis
  const enSaisie = (el) => el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);
  const surcouche = () => document.querySelector('.modal-bg, #acOv, #friseOv, #carteOv, #eventailOv, #actOv, #sosaOv');
  document.addEventListener('keydown', (ev) => {
    const ctrl = ev.ctrlKey || ev.metaKey, k = ev.key.toLowerCase();
    if (ctrl && !ev.altKey && k === 'f' && !document.querySelector('.modal-bg')) {
      ev.preventDefault(); const s = $('#search'); s.focus(); s.select(); return;
    }
    if (ctrl && !ev.altKey && !ev.shiftKey && k === 'n' && !surcouche()) { ev.preventDefault(); openPersonModal(); return; }
    if (surcouche() || enSaisie(document.activeElement)) return;
    if ((ev.altKey && ev.key === 'ArrowLeft') || (ctrl && ev.key === '[')) { ev.preventDefault(); aller(-1); }
    else if ((ev.altKey && ev.key === 'ArrowRight') || (ctrl && ev.key === ']')) { ev.preventDefault(); aller(1); }
    else if (ev.altKey && ev.key === 'Home') { ev.preventDefault(); afficherAccueil(); }
  });
  document.addEventListener('mouseup', (ev) => { if (ev.button === 3) { ev.preventDefault(); aller(-1); } else if (ev.button === 4) { ev.preventDefault(); aller(1); } });

  window.openRaccourcis = function () {
    const l = [['Ctrl + F', 'Rechercher une personne (nom, prénom ou n° Sosa)'], ['Ctrl + N', 'Nouvelle personne'],
      ['Ctrl + Z', 'Annuler la dernière action'], ['Ctrl + Y  ou  Ctrl + Maj + Z', 'Rétablir'],
      ['Alt + ←  /  Alt + →', 'Fiche précédente / suivante (aussi les boutons latéraux de la souris)'],
      ['Alt + Début', "Page d'accueil"], ['Échap', 'Fermer une fenêtre ou une page']];
    modal(`<h3>Raccourcis clavier</h3><table class="tbl" style="width:100%">${l.map(([a, b]) => `<tr><td style="white-space:nowrap"><b>${e(a)}</b></td><td>${e(b)}</td></tr>`).join('')}</table>
      <p class="count">Sur Mac, Cmd remplace Ctrl.</p><div class="actions"><button class="primary" onclick="closeModal()">OK</button></div>`);
  };

  // ------------------------------------------------------------ favoris
  window.basculerFavori = (pid) => guard(async () => {
    const r = await call('favori_basculer', pid);
    toast(r.favori ? 'Épinglée en haut de la liste' : 'Retirée des personnes épinglées');
    await refreshList(); if (S.current === pid) focusPerson(pid, false);
  });

  // ------------------------------------------------------------ accueil
  window.renderAccueil = async function (f) {
    f.innerHTML = '<div class="acc"><div class="loading">Chargement…</div></div>';
    let r;
    try { r = await call('accueil'); } catch (err) { f.innerHTML = `<div class="acc">${e(err.message)}</div>`; return; }
    if (S.current) return; // on a quitté l'accueil entre-temps
    const pers = (p, extra) => `<div class="ln"><i class="${p.sexe || 'U'}"></i><a data-id="${p.id}">${e(p.nom)}</a>${extra ? `<span class="count">${extra}</span>` : ''}</div>`;
    const kpi = (v, l, act) => `<div class="kpi ${act ? 'cl' : ''}" ${act ? `data-go="${act}"` : ''}><b>${v}</b><span>${l}</span></div>`;
    f.innerHTML = `<div class="acc">
      <h2>Bienvenue dans ton arbre</h2>
      <div class="sous">${r.periode ? `De ${r.periode[0]} à ${r.periode[1]}` : ''}${r.sauvegarde ? ` · dernière sauvegarde le ${e(r.sauvegarde)}` : ''}</div>
      <div class="kpis">
        ${kpi(r.personnes, 'personnes', 'tout')}
        ${kpi(r.pct_sources + ' %', `fiches avec au moins une source (${r.sourcees})`, 'sources')}
        ${kpi(r.actes, `actes à chercher${r.actes_mairie ? ` (dont ${r.actes_mairie} en mairie)` : ''}`, 'actes')}
        ${kpi(r.communes, 'communes de naissance', '')}
      </div>
      <div class="cols">
        <div class="bloc"><h3>Épinglées</h3>${r.favoris.map(p => pers(p)).join('') || '<div class="vide">Épingle les personnes sur lesquelles tu travailles avec ☆ sur leur fiche.</div>'}</div>
        <div class="bloc"><h3>Dernières fiches ajoutées</h3>${r.recents.map(p => pers(p)).join('') || '<div class="vide">Aucune fiche.</div>'}</div>
        <div class="bloc"><h3>Anniversaires des 7 jours <a data-go="anniv">tout voir</a></h3>${r.anniv.map(a => `<div class="ln"><a data-id="${a.person_id}">${e(a.titre)}</a><span class="count">${a.dans === 0 ? "aujourd'hui" : e(a.jour_aff)} · ${a.ans} ans</span></div>`).join('') || '<div class="vide">Aucun anniversaire cette semaine.</div>'}</div>
        <div class="bloc"><h3>Ascendance ${r.sosa ? 'de ' + e(r.sosa.racine.nom) : ''} ${r.sosa ? '<a data-go="sosa">liste Sosa</a>' : ''}</h3>
          ${r.sosa ? r.sosa.gens.map(g => `<div class="jg"><span>${e(g.nom)}</span><span class="bar"><i style="width:${g.pct}%"></i></span><span class="count">${g.trouves} / ${g.possibles}</span></div>`).join('') || '<div class="vide">Aucun ancêtre encore.</div>'
            : '<div class="vide">Choisis la personne n° 1 (« Définir comme Sosa 1 » sur sa fiche) pour suivre ici l\'avancement de chaque génération.</div>'}</div>
      </div>
      <p class="count" style="margin-top:14px">Astuce : Ctrl + F pour rechercher, Alt + ← / → pour revenir aux fiches précédentes. <a class="lnk" id="accRacc">Tous les raccourcis</a></p></div>`;
    f.querySelectorAll('[data-id]').forEach(a => a.onclick = () => focusPerson(+a.dataset.id));
    f.querySelectorAll('[data-go]').forEach(a => a.onclick = () => ({
      tout: () => { $('#search').value = ''; $('#search').focus(); }, sources: () => { $('#filtreSrc').value = 'aucune'; refreshList(); toast('Liste filtrée : fiches sans aucune source'); },
      actes: () => openActes(), anniv: () => openAnniversaires(), sosa: () => openSosa(),
    }[a.dataset.go] || (() => {}))());
    $('#accRacc', f).onclick = openRaccourcis;
  };

  // ------------------------------------------------------------ affiche
  window.openAffiche = async function (pid) {
    let rac = pid;
    try { const s = await call('sosa_liste'); if (s.racine && !pid) rac = s.racine.id; } catch (_) { /* */ }
    if (!rac) return toast("Sélectionne d'abord une personne", true);
    const p = (await call('get_person', rac)).fiche;
    const nom = `${p.prenoms || ''} ${(p.nom || '').toUpperCase()}`.trim();
    const m = modal(`<h3>Affiche grand format</h3>
      <p class="count">Un PDF d'une seule page au format choisi, à faire imprimer par un imprimeur (Saxoprint, photographe, reprographie…). Les cases vides montrent les ancêtres qui restent à trouver.</p>
      <div class="form">
        <div><label>Modèle</label><select id="afM"><option value="arbre">Arbre d'ascendance</option><option value="eventail">Éventail</option></select></div>
        <div><label>Générations</label><select id="afG"></select></div>
        <div><label>Format</label><select id="afF"><option value="A3">A3 (42 × 30 cm)</option><option value="A2" selected>A2 (59 × 42 cm)</option><option value="A1">A1 (84 × 59 cm)</option><option value="A0">A0 (119 × 84 cm)</option></select></div>
        <div><label>À partir de</label><input value="${e(nom)}" disabled></div>
        <div class="full"><label>Titre</label><input id="afT" value="Les ancêtres de ${e(nom)}"></div>
        <div class="full"><label>Sous-titre</label><input id="afS" placeholder="ex. Famille Lefebvre — Noël 2026"></div>
      </div>
      <div id="affPrev"></div><p class="count" id="afConseil"></p>
      <div class="actions"><button class="primary" id="afPdf">Exporter en PDF</button><button id="afAp">Aperçu dans le navigateur</button><span class="spacer"></span><button onclick="closeModal()">Fermer</button></div>`);
    m.style.width = 'min(860px, 96vw)';
    const majGens = () => {
      const max = $('#afM', m).value === 'arbre' ? 8 : 7, v = +$('#afG', m).value || 6;
      $('#afG', m).innerHTML = Array.from({ length: max - 2 }, (_, i) => i + 3).map(g => `<option value="${g}" ${g === Math.min(v, max) ? 'selected' : ''}>${g}</option>`).join('');
    };
    majGens();
    const opts = () => ({ modele: $('#afM', m).value, gens: +$('#afG', m).value, format: $('#afF', m).value, titre: $('#afT', m).value, sous_titre: $('#afS', m).value || `${$('#afG', m).value} générations` });
    let t = null;
    const apercu = () => { clearTimeout(t); t = setTimeout(async () => {
      const o = opts();
      const conseil = { A3: 5, A2: 6, A1: 7, A0: 8 }[o.format];
      $('#afConseil', m).textContent = o.gens > conseil ? `Conseil : au-delà de ${conseil} générations en ${o.format}, les noms deviennent petits ; prends un format plus grand.` : '';
      try {
        const r = await call('affiche_apercu', rac, o);
        const box = $('#affPrev', m); box.innerHTML = '';
        const fr = document.createElement('iframe'); box.appendChild(fr);
        const mm = { A3: [420, 297], A2: [594, 420], A1: [841, 594], A0: [1189, 841] }[o.format];
        const w = mm[0] * 3.78, h = mm[1] * 3.78, k = Math.min(box.clientWidth / w, box.clientHeight / h);
        fr.style.width = w + 'px'; fr.style.height = h + 'px'; fr.style.transform = `scale(${k})`;
        fr.style.left = ((box.clientWidth - w * k) / 2) + 'px';
        fr.srcdoc = r.html;
      } catch (err) { $('#affPrev', m).innerHTML = `<div class="count" style="padding:10px">${e(err.message)}</div>`; }
    }, 250); };
    $('#afM', m).onchange = () => { majGens(); apercu(); };
    ['#afG', '#afF'].forEach(s => $(s, m).onchange = apercu);
    ['#afT', '#afS'].forEach(s => $(s, m).oninput = apercu);
    $('#afPdf', m).onclick = () => guard(async () => { $('#afPdf', m).disabled = true; try { const r = await call('affiche_pdf', rac, opts()); if (!r.cancelled) toast('PDF enregistré : ' + r.path); } finally { $('#afPdf', m).disabled = false; } });
    $('#afAp', m).onclick = () => guard(async () => { await call('affiche_pdf', rac, { ...opts(), apercu: true }); toast('Aperçu ouvert dans le navigateur'); });
    apercu();
  };
})();
