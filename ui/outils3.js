/* Glisser-déposer de fichiers, recherche avancée, statistiques par branche, lecture de texte (OCR). */
(function () {
  const st = document.createElement('style');
  st.textContent = `
  .dd-cible{outline:3px dashed var(--accent)!important;outline-offset:-3px;background:rgba(47,93,80,.06)!important}
  #ddInfo{position:fixed;left:50%;top:14px;transform:translateX(-50%);background:var(--accent);color:#fff;padding:8px 16px;border-radius:999px;z-index:1200;font-size:14px;pointer-events:none;box-shadow:0 4px 14px rgba(0,0,0,.2)}
  .ra-g{display:grid;grid-template-columns:repeat(4,1fr);gap:8px 12px}.ra-g label{font-size:12px;color:var(--muted)}
  .ra-t{width:100%;border-collapse:collapse;font-size:13px;margin-top:8px}.ra-t td,.ra-t th{padding:5px 8px;border-top:1px solid var(--line);text-align:left}
  .ra-t tr{cursor:pointer}.ra-t tr:hover td{background:var(--bg)}
  .br-g{display:grid;gap:12px}.br-c{border:1px solid var(--line);border-radius:10px;padding:12px;background:#fffdf8}
  .br-c h4{margin:0 0 2px}.br-k{display:flex;gap:14px;flex-wrap:wrap;margin:8px 0}.br-k div{font-size:12px;color:var(--muted)}.br-k b{display:block;font-size:18px;color:var(--fg,#2a2620)}
  .br-l{font-size:12.5px;margin:6px 0 2px;color:var(--muted);text-transform:uppercase;letter-spacing:.4px}
  .br-b{display:flex;align-items:center;gap:6px;font-size:12.5px;margin:2px 0}.br-b span.t{width:46%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .br-b i{height:9px;background:var(--accent);border-radius:3px;opacity:.75;display:inline-block}
  .ocr-t{width:100%;min-height:300px;font-family:ui-monospace,Menlo,Consolas,monospace;font-size:13px}`;
  document.head.appendChild(st);
  const nm = (p) => `${p.prenoms || ''} ${p.nom || ''}`.trim();

  // ------------------------------------------------------------ glisser-déposer
  let cible = null, info = null;
  const personneSous = (el) => {
    const box = el && el.closest && el.closest('.pbox[data-id], #acOv g.p[data-id]');
    if (box && box.dataset.id) return { id: +box.dataset.id, el: box };
    if (el && el.closest && el.closest('#paneFiche') && S.current) return { id: S.current, el: el.closest('#paneFiche') };
    return null;
  };
  const nomDe = (id) => {
    if (S.detail && S.detail.fiche && S.detail.fiche.id === id) return nm(S.detail.fiche);
    const b = document.querySelector(`.pbox[data-id="${id}"]`);
    return b ? (b.querySelector('.pr') ? b.querySelector('.pr').textContent + ' ' + b.querySelector('.nm').textContent : 'cette personne') : 'cette personne';
  };
  const nettoyer = () => { if (cible) cible.el.classList.remove('dd-cible'); cible = null; if (info) { info.remove(); info = null; } };
  const avecFichiers = (e) => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
  window.addEventListener('dragover', (e) => {
    if (!avecFichiers(e)) return;
    e.preventDefault();
    const c = personneSous(e.target);
    if (!c || !cible || c.el !== cible.el) {
      nettoyer();
      if (c) { cible = c; c.el.classList.add('dd-cible'); info = document.createElement('div'); info.id = 'ddInfo'; info.textContent = `Déposer pour ajouter à ${nomDe(c.id)}`; document.body.appendChild(info); }
    }
    e.dataTransfer.dropEffect = c ? 'copy' : 'none';
  });
  window.addEventListener('dragleave', (e) => { if (!e.relatedTarget) nettoyer(); });
  window.addEventListener('drop', (e) => {
    if (!avecFichiers(e)) return;
    e.preventDefault();
    const c = personneSous(e.target); nettoyer();
    if (!c) return toast('Dépose les fichiers sur une fiche ou sur une personne de la vue famille', true);
    const files = Array.from(e.dataTransfer.files || []).filter(f => /\.(jpe?g|png|gif|webp|bmp|tiff?|pdf)$/i.test(f.name));
    if (!files.length) return toast('Seules les images et les PDF peuvent être ajoutés', true);
    const imgs = files.filter(f => !/\.pdf$/i.test(f.name)).length;
    const m = modal(`<h3>Ajouter ${files.length} fichier(s) à ${esc(nomDe(c.id))}</h3>
      <div class="count" style="margin-bottom:8px">${files.map(f => esc(f.name)).join('<br>')}</div>
      <label>Les images sont :</label>
      <select id="ddK"><option value="photo">des photos</option><option value="document">des documents (actes scannés…)</option></select>
      <p class="count">Les PDF sont toujours ajoutés comme documents.</p>
      <div class="actions"><button class="primary" id="ok">Ajouter</button><button onclick="closeModal()">Annuler</button></div>`);
    if (!imgs) $('#ddK', m).parentElement && ($('#ddK', m).disabled = true);
    $('#ok', m).onclick = () => guard(async () => {
      $('#ok', m).disabled = true; $('#ok', m).textContent = 'Ajout…';
      const k = $('#ddK', m).value;
      let n = 0;
      for (const f of files) {
        const b64 = await new Promise((ok, ko) => { const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1]); r.onerror = ko; r.readAsDataURL(f); });
        const ext = '.' + f.name.split('.').pop().toLowerCase();
        await call('add_media', c.id, ext === '.pdf' ? 'document' : k, b64, ext, f.name.replace(/\.[^.]+$/, ''));
        n++;
      }
      closeModal(); toast(`${n} fichier(s) ajouté(s)`); focusPerson(c.id, false);
    });
  });

  // ------------------------------------------------------------ recherche avancée
  window.openRecherche = function () {
    const m = modal(`<h3>Recherche avancée</h3>
      <div class="ra-g">
        <div><label>Nom</label><input id="ra_nom"></div><div><label>Prénom</label><input id="ra_prenom"></div>
        <div><label>Sexe</label><select id="ra_sexe"><option value="">Tous</option><option value="M">Hommes</option><option value="F">Femmes</option></select></div>
        <div><label>Profession</label><input id="ra_profession" placeholder="ex. marin"></div>
        <div><label>Né(e) après (année)</label><input id="ra_ne_min" inputmode="numeric"></div><div><label>Né(e) avant</label><input id="ra_ne_max" inputmode="numeric"></div>
        <div><label>Décédé(e) après</label><input id="ra_mort_min" inputmode="numeric"></div><div><label>Décédé(e) avant</label><input id="ra_mort_max" inputmode="numeric"></div>
        <div><label>Commune</label><input id="ra_lieu" placeholder="ex. Montreuil"></div>
        <div><label>Pour</label><select id="ra_lieu_type"><option value="tout">tout événement</option><option value="naissance">la naissance</option><option value="bapteme">le baptême</option><option value="mariage">le mariage</option><option value="deces">le décès</option><option value="inhumation">l'inhumation</option><option value="domicile">un domicile ou une profession</option></select></div>
        <div><label>Département</label><input id="ra_dep" placeholder="ex. 62"></div>
        <div><label>Sources</label><select id="ra_sources"><option value="">Peu importe</option><option value="aucune">Sans aucune source</option><option value="incomplet">Une information non sourcée</option></select></div>
        <div><label>Photo</label><select id="ra_photo"><option value="">Peu importe</option><option value="oui">Avec photo</option><option value="non">Sans photo</option></select></div>
        <div><label>INSEE</label><select id="ra_insee"><option value="">Peu importe</option><option value="oui">Liée au fichier INSEE</option><option value="non">Non liée</option></select></div>
      </div>
      <div class="actions"><button class="primary" id="raGo">Rechercher</button><button id="raCsv">Exporter en tableau (CSV)</button><button id="raRaz">Effacer</button><span class="spacer"></span><button onclick="closeModal()">Fermer</button></div>
      <div id="raR"></div>`);
    m.style.width = 'min(980px, 96vw)';
    const champs = ['nom', 'prenom', 'sexe', 'profession', 'ne_min', 'ne_max', 'mort_min', 'mort_max', 'lieu', 'lieu_type', 'dep', 'sources', 'photo', 'insee'];
    const crit = () => Object.fromEntries(champs.map(k => [k, $('#ra_' + k, m).value]));
    if (window._raDernier) champs.forEach(k => { if (_raDernier[k] != null) $('#ra_' + k, m).value = _raDernier[k]; });
    const go = () => guard(async () => {
      const c = crit(); window._raDernier = c;
      const r = await call('recherche_avancee', c);
      $('#raR', m).innerHTML = `<div class="count" style="margin-top:8px">${r.total} personne(s)${r.total > r.resultats.length ? ' — ' + r.resultats.length + ' affichées' : ''}</div>
        <table class="ra-t"><tr><th>Nom</th><th>Prénoms</th><th>Naissance</th><th>Décès</th><th>Lieu</th><th>Professions</th></tr>
        ${r.resultats.map(x => `<tr data-id="${x.id}"><td>${esc(x.nom)}</td><td>${esc(x.prenoms)}</td><td>${x.naissance || ''}</td><td>${x.deces || ''}</td><td>${esc(x.lieu)}</td><td>${esc(x.professions)}</td></tr>`).join('')}</table>`;
      $('#raR', m).querySelectorAll('tr[data-id]').forEach(tr => tr.onclick = () => { closeModal(); focusPerson(+tr.dataset.id); });
    });
    $('#raGo', m).onclick = go;
    m.querySelectorAll('input').forEach(i => i.addEventListener('keydown', e => { if (e.key === 'Enter') go(); }));
    $('#raCsv', m).onclick = () => guard(async () => { const r = await call('recherche_csv', crit()); if (r && !r.cancelled) toast('Tableau enregistré'); });
    $('#raRaz', m).onclick = () => { champs.forEach(k => { const el = $('#ra_' + k, m); el.value = el.tagName === 'SELECT' ? el.options[0].value : ''; }); $('#raR', m).innerHTML = ''; window._raDernier = null; };
    if (window._raDernier) go();
  };

  // ------------------------------------------------------------ statistiques par branche
  window.openBranches = async function (pid, niveau) {
    niveau = niveau || 2;
    let r;
    try { r = await call('stats_branches', pid, niveau); } catch (e) { return toast(e.message || String(e), true); }
    const barres = (titre, l) => l && l.length ? `<div class="br-l">${titre}</div>` + l.map(x => `<div class="br-b"><span class="t" title="${esc(x.label)}">${esc(x.label)}</span><i style="width:${Math.max(4, 120 * x.n / l[0].n)}px"></i><span class="count">${x.n}</span></div>`).join('') : '';
    const m = modal(`<div style="display:flex;align-items:center;gap:10px"><h3 style="margin:0;flex:1">Statistiques par branche — ${esc(r.personne.nom)}</h3>
      <button class="chip ${niveau === 2 ? 'on' : ''}" data-n="2">2 branches (parents)</button><button class="chip ${niveau === 4 ? 'on' : ''}" data-n="4">4 branches (grands-parents)</button><button class="small" onclick="closeModal()">Fermer</button></div>
      <div class="br-g" style="grid-template-columns:repeat(${niveau},1fr);margin-top:12px">
      ${r.branches.map(b => `<div class="br-c"><h4>${esc(b.libelle)}</h4>${b.racine ? `<a class="lnk" data-goto="${b.racine.id}" style="margin:0">${esc(b.racine.nom)}</a>
        <div class="br-k"><div><b>${b.n}</b>personnes</div><div><b>${b.generations}</b>générations</div>${b.periode ? `<div><b>${b.periode[0]}</b>plus ancienne naissance</div>` : ''}${b.esperance ? `<div><b>${b.esperance} ans</b>âge moyen au décès</div>` : ''}<div><b>${b.sources_pct} %</b>avec source</div></div>
        ${barres('Départements d\'origine', b.departements)}${barres('Communes', b.communes)}${barres('Noms', b.noms)}${barres('Professions', b.professions)}
        ${b.plus_ancien ? `<div class="br-l">Ancêtre le plus ancien</div><a class="lnk" style="margin:0" data-goto="${b.plus_ancien.id}">${esc(b.plus_ancien.nom)}</a> <span class="count">${b.plus_ancien.annee || ''}</span>` : ''}`
        : '<p class="count">Branche non renseignée.</p>'}</div>`).join('')}</div>`);
    m.style.width = niveau === 4 ? 'min(1200px, 97vw)' : 'min(820px, 95vw)';
    m.querySelectorAll('[data-n]').forEach(b => b.onclick = () => { closeModal(); openBranches(pid, +b.dataset.n); });
    m.querySelectorAll('[data-goto]').forEach(a => a.onclick = () => { closeModal(); focusPerson(+a.dataset.goto); });
  };

  // ------------------------------------------------------------ OCR
  window.openOCR = async function (mid, pid) {
    const md = (S.detail && S.detail.medias || []).find(x => x.id === mid) || {};
    const m = modal(`<h3>Lire le texte — ${esc(md.titre || 'document')}</h3>
      <p class="count" id="ocrInfo">Lecture en cours… (quelques secondes par page)</p>
      <textarea class="ocr-t" id="ocrT" placeholder="Le texte reconnu apparaîtra ici. Tu peux le corriger avant de l'enregistrer.">${esc(md.notes || '')}</textarea>
      <div class="actions" style="margin:6px 0"><button id="ocrIA">Transcrire avec l'IA (Gemini)</button><button id="ocrLoc">Lecture rapide hors ligne</button></div>
      <div id="ocrX"></div>
      <div class="actions"><button class="primary" id="ocrSave">Enregistrer la transcription</button><button id="ocrSrc">Créer une source avec ce texte</button><button id="ocrCopy">Copier</button><span class="spacer"></span><button onclick="closeModal()">Fermer</button></div>
      <p class="count">« Transcrire avec l'IA » : pour les actes manuscrits (clé Gemini à ajouter dans les Réglages ; l'image est envoyée à Google). « Lecture rapide hors ligne » : pour le texte imprimé ou tapé à la machine. Dans les deux cas, relis avant d'enregistrer.</p>`);
    m.style.width = 'min(860px, 95vw)';
    $('#ocrCopy', m).onclick = () => navigator.clipboard && navigator.clipboard.writeText($('#ocrT', m).value).then(() => toast('Copié'));
    $('#ocrSave', m).onclick = () => guard(async () => { await call('save_transcription', mid, $('#ocrT', m).value); toast('Transcription enregistrée'); closeModal(); focusPerson(pid, false); });
    $('#ocrSrc', m).onclick = () => { const t = $('#ocrT', m).value; closeModal(); openCitationModal(S.detail.fiche, S.detail, { titre: md.titre || 'Document', notes: t, media_id: mid }); };
    const ia = await call('ia_etat').catch(() => ({ active: false }));
    if (!ia.active) { $('#ocrIA', m).title = 'Ajoute ta clé Gemini dans les Réglages'; }
    $('#ocrIA', m).onclick = async () => {
      if (!ia.active) return toast('Ajoute d\'abord ta clé Gemini dans les Réglages', true);
      $('#ocrInfo', m).textContent = 'Transcription par l\'IA en cours… (10 à 60 secondes)';
      $('#ocrIA', m).disabled = true;
      try {
        const r = await call('ia_transcrire', mid);
        const deja = $('#ocrT', m).value.trim();
        if (deja && !confirm('Remplacer la transcription actuelle par celle de l\'IA ?')) { $('#ocrIA', m).disabled = false; return; }
        $('#ocrT', m).value = r.transcription || '';
        $('#ocrInfo', m).textContent = `Transcrit par ${r.modele}. Les mots incertains sont marqués [?]. Relis et corrige avant d'enregistrer.` + (r.remarques ? ' Remarques : ' + r.remarques : '');
        const ps = (r.personnes || []);
        const tem = ps.filter(x => /parrain|marraine|témoin|temoin|déclarant|declarant|officiant/i.test(x.role || ''));
        $('#ocrX', m).innerHTML = ps.length ? `<div class="note"><b>Informations lues</b> — ${esc([r.type_acte, r.date_acte, r.lieu].filter(Boolean).join(' · '))}<br>
          ${ps.map(x => `${esc(x.role || '')} : <b>${esc([x.prenoms, x.nom].filter(Boolean).join(' '))}</b>${[x.age && x.age + ' ans', x.profession, x.domicile, x.lien].filter(Boolean).map(v => ' · ' + esc(v)).join('')}`).join('<br>')}
          ${tem.length ? `<div class="actions" style="margin-top:6px"><select id="ocrCh"><option value="bapteme">sur l'acte de baptême</option><option value="naissance">sur l'acte de naissance</option><option value="mariage">sur l'acte de mariage</option><option value="deces">sur l'acte de décès</option><option value="inhumation">sur l'acte de sépulture</option></select><button id="ocrTem">Ajouter ${tem.length} parrain(s), marraine(s) ou témoin(s) à la fiche</button></div>` : ''}</div>` : '';
        const ch = $('#ocrCh', m);
        if (ch) {
          const t = (r.type_acte || '').toLowerCase();
          ch.value = /mariage/.test(t) ? 'mariage' : /décès|deces/.test(t) ? 'deces' : /sépulture|sepulture|inhum/.test(t) ? 'inhumation' : /naissance/.test(t) ? 'naissance' : 'bapteme';
          $('#ocrTem', m).onclick = () => guard(async () => { const q = await call('ajouter_temoins_ia', pid, ch.value, tem); toast(q.ajoutes + ' ajouté(s) à la fiche (à vérifier)'); $('#ocrTem', m).disabled = true; });
        }
      } catch (e) { $('#ocrInfo', m).textContent = 'Transcription par IA impossible : ' + (e.message || e); }
      $('#ocrIA', m).disabled = false;
    };
    $('#ocrLoc', m).onclick = () => lireLocal();
    if (md.notes) { $('#ocrInfo', m).textContent = 'Transcription enregistrée. Tu peux la relancer avec l\'IA ou la lecture rapide.'; return; }
    if (ia.active && md.type === 'document') { $('#ocrInfo', m).textContent = 'Document manuscrit ? Utilise « Transcrire avec l\'IA ». Texte imprimé ? « Lecture rapide hors ligne ».'; return; }
    lireLocal();
    async function lireLocal() {
    $('#ocrInfo', m).textContent = 'Lecture en cours… (quelques secondes par page)';
    try {
      const r = await call('ocr_media', mid);
      const deja = $('#ocrT', m).value.trim();
      if (deja && r.texte && deja !== r.texte.trim()) {
        $('#ocrInfo', m).innerHTML = `Texte lu (${esc(r.moteur)}). Une transcription existait déjà : <a class="lnk" id="ocrRep">la remplacer par le texte lu</a>`;
        $('#ocrRep', m).onclick = () => { $('#ocrT', m).value = r.texte; };
      } else {
        $('#ocrT', m).value = r.texte || deja;
        $('#ocrInfo', m).textContent = r.texte ? `Texte lu avec ${r.moteur}${r.pages ? ' — ' + r.pages + ' page(s)' : ''}. Relis et corrige avant d'enregistrer.` : 'Aucun texte reconnu sur ce document.';
      }
    } catch (e) {
      $('#ocrInfo', m).textContent = 'Lecture automatique impossible : ' + (e.message || e) + '. Tu peux taper la transcription toi-même.';
    }
    }
  };

  // ------------------------------------------------------------ anniversaires
  const ICO = { naissance: '🎂', mariage: '💍', deces: '🕯️' };
  window.openAnniversaires = async function (jours) {
    jours = jours || 7;
    const l = await call('anniversaires', jours).catch(() => []);
    const m = modal(`<div style="display:flex;align-items:center;gap:10px"><h3 style="margin:0;flex:1">Anniversaires de l'arbre</h3>
      ${[[1, "Aujourd'hui"], [7, '7 jours'], [31, '31 jours']].map(([j, t]) => `<button class="chip ${j === jours ? 'on' : ''}" data-j="${j}">${t}</button>`).join('')}<button class="small" onclick="closeModal()">Fermer</button></div>
      <div style="margin-top:10px">${l.map(x => `<div class="ta-it"><span class="ta-st">${x.dans === 0 ? "aujourd'hui" : x.jour_aff}</span>
        <span class="tt">${ICO[x.type] || ''} <a class="lnk" style="margin:0" data-goto="${x.person_id}">${esc(x.titre)}</a>
        <br><span class="count">il y a ${x.ans} ans${x.rond ? ' 🎉' : ''} — ${x.annee}${x.lieu ? ' · ' + esc(x.lieu) : ''}</span></span></div>`).join('') || '<p class="count">Aucun anniversaire sur cette période (seules les dates complètes, au jour près, sont prises en compte).</p>'}</div>`);
    m.style.width = 'min(640px, 94vw)';
    m.querySelectorAll('[data-j]').forEach(b => b.onclick = () => { closeModal(); openAnniversaires(+b.dataset.j); });
    m.querySelectorAll('[data-goto]').forEach(a => a.onclick = () => { closeModal(); focusPerson(+a.dataset.goto); });
  };
  window.annivDuJour = async function () {
    const l = await call('anniversaires', 1).catch(() => []);
    if (!l.length) return;
    const x = l[0];
    const b = document.createElement('div');
    b.className = 'toast'; b.style.cssText = 'cursor:pointer;max-width:520px;bottom:100px';
    b.innerHTML = `${ICO[x.type] || ''} Aujourd'hui, il y a ${x.ans} ans : ${esc(x.titre.charAt(0).toLowerCase() + x.titre.slice(1))}${l.length > 1 ? ` (+${l.length - 1} autre${l.length > 2 ? 's' : ''})` : ''}`;
    b.onclick = () => { b.remove(); openAnniversaires(1); };
    document.body.appendChild(b);
    setTimeout(() => b.remove(), 12000);
  };
})();
