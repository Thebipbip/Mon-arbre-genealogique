/* Saisie rapide d'un acte par IA + export du site web. */
(function () {
  const CH = { nom: 'nom', prenoms: 'prénoms', sexe: 'sexe', naiss_date: 'naissance', naiss_lieu: 'lieu de naissance', bapt_date: 'baptême',
    bapt_lieu: 'lieu de baptême', deces_date: 'décès', deces_lieu: 'lieu de décès', inhum_date: 'inhumation', inhum_lieu: 'lieu d\'inhumation' };
  const TYPES = { naissance: 'Acte de naissance', bapteme: 'Acte de baptême', mariage: 'Acte de mariage', deces: 'Acte de décès', inhumation: 'Acte de sépulture' };
  const dt = (v) => /^\d{4}(-\d\d){0,2}$/.test(v || '') ? v.split('-').reverse().join('/') : v;
  const ACTIONS = { creer: 'Créer une fiche', completer: 'Compléter la fiche existante', lier: 'Relier sans rien modifier', temoin: 'Ajouter comme témoin / parrain', ignorer: 'Ignorer' };

  window.openSaisieActe = async function (sujetId) {
    const ia = await call('ia_etat').catch(() => ({ active: false }));
    const docs = (sujetId && S.detail && S.detail.fiche.id === sujetId ? S.detail.medias : []) || [];
    const m = modal(`<h3>Saisie rapide d'un acte</h3>
      ${ia.active ? '' : '<div class="note" style="border-color:#c66">Ajoute d\'abord ta clé Gemini dans les Réglages.</div>'}
      <p class="count">Colle la transcription de l'acte, ou donne une image / un PDF. L'IA repère les personnes ; avant toute création, le logiciel cherche celles qui sont déjà dans l'arbre et propose de ne compléter que ce qui manque. Rien n'est modifié avant ta validation.</p>
      <textarea class="ocr-t" id="saT" style="height:110px" placeholder="Ex. : L'an mil sept cent soixante sept, le huit mars, a été baptisé Jean Louis, fils de Pierre Lefebvre, laboureur, et de Marie Anne Dubois…"></textarea>
      <div class="actions" style="margin:6px 0"><button id="saImg">Choisir une image ou un PDF…</button>
        ${docs.length ? `<select id="saDoc"><option value="">…ou un document de la fiche</option>${docs.map(x => `<option value="${x.id}">${esc(x.titre || 'document')}</option>`).join('')}</select>` : ''}
        <span class="count" id="saFich"></span></div>
      <div class="actions"><button class="primary" id="saGo">Analyser l'acte</button><span class="spacer"></span><button onclick="closeModal()">Annuler</button></div>
      <p class="count">Avec une image, elle est envoyée à Google (Gemini) pour la lecture.</p><div id="saRes"></div>`);
    m.style.width = 'min(980px, 96vw)';
    let fichier = null;
    $('#saImg', m).onclick = () => pickFile('image/*,.pdf', (b64, ext, name) => { fichier = { b64, ext }; $('#saFich', m).textContent = name || 'fichier choisi'; if ($('#saDoc', m)) $('#saDoc', m).value = ''; });
    $('#saGo', m).onclick = async () => {
      if (!ia.active) return toast('Ajoute d\'abord ta clé Gemini dans les Réglages', true);
      const doc = $('#saDoc', m) ? $('#saDoc', m).value : '';
      $('#saGo', m).disabled = true; $('#saRes', m).innerHTML = '<div class="loading">Lecture de l\'acte par l\'IA… (10 à 60 secondes)</div>';
      try {
        const r = await call('saisie_analyser', $('#saT', m).value, doc ? +doc : null, sujetId, fichier && fichier.b64, fichier && fichier.ext);
        afficher(m, r, !!fichier, doc ? +doc : null);
      } catch (e) { $('#saRes', m).innerHTML = `<div class="note" style="border-color:#c66">${esc(e.message)}</div>`; }
      $('#saGo', m).disabled = false;
    };
  };

  function afficher(m, r, fichier, docId) {
    const a = r.acte || {};
    const ligne = (l, k) => {
      const opts = Object.entries(ACTIONS).filter(([v]) => (v !== 'completer' && v !== 'lier') || l.candidats.length);
      const cand = l.candidats.map(c => `<option value="${c.id}" ${c.id === l.choix ? 'selected' : ''}>${esc(c.nom)} ${c.dates ? '(' + esc(c.dates) + ')' : ''} · ${c.famille ? 'parent déjà relié' : c.score >= 75 ? 'très probable' : 'possible'}</option>`).join('');
      const x = l.personne;
      return `<tr data-k="${k}"><td><b>${esc(l.role_aff)}</b></td>
        <td><b>${esc([x.prenoms, x.nom].filter(Boolean).join(' '))}</b><div class="count">${esc([x.age && x.age + ' ans', x.profession, x.domicile, x.lien, x.decede && 'décédé(e)'].filter(Boolean).join(' · '))}</div></td>
        <td><select class="saA">${opts.map(([v, t]) => `<option value="${v}" ${v === l.action ? 'selected' : ''}>${t}</option>`).join('')}</select>
          ${l.candidats.length ? `<select class="saC" style="margin-top:4px">${l.action === 'creer' || !l.choix ? '<option value="">— choisir la fiche —</option>' : ''}${cand}</select>` : ''}
          <div class="saX count" style="margin-top:4px"></div></td></tr>`;
    };
    $('#saRes', m).innerHTML = `<div class="note"><b>${esc(TYPES[a.type_acte] || 'Acte')}</b> ${esc([a.date_acte, a.lieu].filter(Boolean).join(' · '))}${a.date_evenement ? ' · événement le ' + esc(a.date_evenement) : ''}${a.type_acte === 'mariage' ? '<br>La date et le lieu du mariage seront ajoutés à l\'union s\'ils manquent.' : ''}</div>
      <table class="tbl" style="width:100%"><tr><th>Rôle</th><th>Dans l'acte</th><th>Action</th></tr>${r.lignes.map(ligne).join('')}</table>
      <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="saSrc" checked style="width:auto"> Ajouter une source « ${esc(TYPES[a.type_acte] || 'Acte')} »${r.transcription || $('#saT', m).value.trim() ? ' avec le texte de l\'acte' : ''}</label>
      ${fichier ? '<label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="saJoin" checked style="width:auto"> Joindre l\'image de l\'acte à la fiche</label>' : ''}
      <div class="actions" style="margin-top:10px"><button class="primary" id="saOk">Valider</button><span class="count">Annulable avec « Annuler ».</span></div>`;
    const maj = (tr) => {
      const l = r.lignes[+tr.dataset.k], act = $('.saA', tr).value, sel = $('.saC', tr);
      if (sel) sel.style.display = (act === 'completer' || act === 'lier' || act === 'temoin') ? '' : 'none';
      const cid = sel && sel.value ? +sel.value : null, c = l.candidats.find(c => c.id === cid);
      const zone = $('.saX', tr);
      if (act === 'creer') zone.innerHTML = 'Nouvelle fiche : ' + esc(Object.entries(l.infos).map(([k, v]) => `${CH[k] || k} ${dt(v)}`).join(', '));
      else if (act === 'completer' && c) {
        const comp = Object.entries(c.complements || {});
        zone.innerHTML = comp.length ? 'Champs vides qui seront remplis : ' + comp.map(([k, v]) => `<label style="display:inline-flex;gap:4px;margin-right:8px"><input type="checkbox" class="saG" value="${k}" checked style="width:auto">${esc(CH[k] || k)} : ${esc(dt(v))}</label>`).join('') : "Identité déjà renseignée : rien n'est écrasé, la fiche est seulement reliée.";
      } else if (act === 'completer' || act === 'lier') zone.textContent = 'Choisis la fiche correspondante.';
      else if (act === 'temoin') zone.textContent = c ? 'Témoin relié à la fiche de ' + c.nom : 'Témoin enregistré sur la fiche de la personne principale.';
      else zone.textContent = '';
      const x = l.personne, ev = [x.profession && 'profession « ' + x.profession + ' »', x.domicile && 'domicile « ' + x.domicile + ' »'].filter(Boolean);
      if (ev.length && (act === 'creer' || act === 'completer' || act === 'lier') && r.annee) zone.innerHTML += `<br>+ ${esc(ev.join(' et '))} en ${r.annee} (ajouté s'il n'existe pas déjà)`;
    };
    m.querySelectorAll('tr[data-k]').forEach(tr => { maj(tr); $('.saA', tr).onchange = () => maj(tr); if ($('.saC', tr)) $('.saC', tr).onchange = () => maj(tr); });
    $('#saOk', m).onclick = () => guard(async () => {
      const lignes = [];
      for (const tr of m.querySelectorAll('tr[data-k]')) {
        const l = r.lignes[+tr.dataset.k], act = $('.saA', tr).value, sel = $('.saC', tr), choix = sel && sel.value ? +sel.value : null;
        if ((act === 'completer' || act === 'lier') && !choix) throw new Error(`${l.role_aff} : choisis la fiche à compléter ou « Créer une fiche »`);
        lignes.push({ ...l, action: act, choix: act === 'temoin' ? choix : (act === 'creer' ? null : choix), garder: [...tr.querySelectorAll('.saG:checked')].map(i => i.value) });
      }
      const texte = r.transcription || $('#saT', m).value.trim();
      const plan = { acte: r.acte, lignes, joindre: !!($('#saJoin', m) && $('#saJoin', m).checked),
        source: $('#saSrc', m).checked ? { titre: [TYPES[r.acte.type_acte] || 'Acte', r.acte.lieu, r.acte.date_acte].filter(Boolean).join(' — '), notes: texte, media_id: docId } : null };
      const b = await call('saisie_appliquer', plan);
      closeModal();
      toast(`${b.crees} fiche(s) créée(s), ${b.completes} complétée(s), ${b.liens} lien(s), ${b.temoins} témoin(s)`);
      await refreshAll(); if (b.sujet) focusPerson(b.sujet, false);
    });
  }

  window.openSiteWeb = function () {
    const p = S.detail && S.detail.fiche;
    const m = modal(`<h3>Créer le site web de l'arbre</h3>
      <p class="count">Un dossier avec une page <b>index.html</b> à ouvrir dans n'importe quel navigateur (ordinateur, téléphone), plus un fichier .zip à envoyer à la famille. Le site est en lecture seule et fonctionne sans Internet ; tu peux aussi le déposer chez un hébergeur de pages.</p>
      <div class="form"><label>Titre</label><input id="swT" value="${esc(S.status && S.status.reglages && S.status.reglages.titre_site || 'Notre arbre généalogique')}"></div>
      <label style="display:flex;gap:8px;align-items:center;margin-top:8px"><input type="checkbox" id="swN" checked style="width:auto"> Inclure les notes</label>
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="swS" checked style="width:auto"> Inclure les sources</label>
      <label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="swV" style="width:auto"> Masquer les personnes probablement vivantes (sans décès, nées il y a moins de 100 ans)</label>
      ${p ? `<label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="swR" checked style="width:auto"> Point de départ : ${esc(p.prenoms + ' ' + p.nom)}</label>` : ''}
      <div class="actions" style="margin-top:12px"><button class="primary" id="swGo">Choisir le dossier et créer</button><span class="spacer"></span><button onclick="closeModal()">Annuler</button></div><div id="swRes"></div>`);
    $('#swGo', m).onclick = () => guard(async () => {
      $('#swGo', m).disabled = true;
      try {
        const r = await call('export_site', { titre: $('#swT', m).value, notes: $('#swN', m).checked, sources: $('#swS', m).checked, masquer_vivants: $('#swV', m).checked, racine: p && $('#swR', m) && $('#swR', m).checked ? p.id : null });
        if (r.cancelled) return;
        call('set_setting', 'titre_site', $('#swT', m).value).catch(() => {});
        $('#swRes', m).innerHTML = `<div class="note">Site créé : ${r.personnes} personnes${r.masquees ? `, ${r.masquees} masquée(s)` : ''}, ${r.photos} photo(s).<br>Dossier : ${esc(r.dossier)}<br>À envoyer : ${esc(r.zip)}</div>`;
      } finally { $('#swGo', m).disabled = false; }
    });
  };
})();
