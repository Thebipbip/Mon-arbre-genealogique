/* Fusion de doublons et liste « à faire ». */
(function () {
  const st = document.createElement('style');
  st.textContent = `
  .fu-t{width:100%;border-collapse:collapse;font-size:13.5px;margin:8px 0}
  .fu-t td,.fu-t th{padding:6px 8px;border-top:1px solid var(--line);text-align:left;vertical-align:top}
  .fu-t th{font-weight:600;background:var(--bg)} .fu-t tr.same td{color:var(--muted)}
  .fu-t label{display:flex;gap:6px;align-items:flex-start;cursor:pointer} .fu-t input{width:auto;margin-top:2px}
  .fu-k{display:flex;gap:10px;margin:8px 0}.fu-k label{flex:1;border:1px solid var(--line);border-radius:8px;padding:8px 10px;cursor:pointer;display:flex;gap:8px}
  .fu-k input{width:auto}
  .ta-f{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0 10px}
  .ta-it{display:flex;gap:10px;align-items:center;padding:8px 6px;border-top:1px solid var(--line)}
  .ta-it .tt{flex:1}.ta-it .tt b{font-weight:600}.ta-it.trouve .tt b,.ta-it.abandon .tt b{text-decoration:line-through;color:var(--muted)}
  .ta-st{font-size:11.5px;padding:2px 8px;border-radius:999px;background:var(--bg);white-space:nowrap}
  .ta-st.demande{background:#f3e5c8}.ta-st.trouve{background:#d9eadf}.ta-st.abandon{background:#eee}
  .ta-prio{color:#b07a2a}`;
  document.head.appendChild(st);
  const STAT = { a_faire: 'À faire', demande: 'Demandé / en attente', trouve: 'Trouvé', abandon: 'Abandonné' };
  window.STATUTS_TACHE = STAT;
  const nm = (p) => `${p.prenoms || ''} ${p.nom || ''}`.trim();

  // ------------------------------------------------------------ fusion
  window.choisirPourFusion = async function (pid) {
    const m = modal(`<h3>Fusionner avec une autre fiche</h3>
      <p class="count">Choisis la fiche qui décrit la même personne (doublon).</p>
      <input id="fuQ" placeholder="Rechercher…"><div class="plist" id="fuL" style="margin-top:6px"></div>
      <div class="actions"><button onclick="closeModal()">Annuler</button></div>`);
    const fill = async () => {
      const list = (await call('list_persons', $('#fuQ', m).value)).filter(x => x.id !== pid).slice(0, 40);
      $('#fuL', m).innerHTML = list.map(x => `<div class="item ${x.sexe}" data-id="${x.id}"><div class="n">${esc(x.nom)} ${esc(x.prenoms)}</div><div class="d">${esc([x.dates, x.lieu].filter(Boolean).join(' · '))}</div></div>`).join('') || '<div class="count">Aucune personne.</div>';
      $('#fuL', m).querySelectorAll('.item').forEach(el => el.onclick = () => openFusion(pid, +el.dataset.id));
    };
    let t; $('#fuQ', m).oninput = () => { clearTimeout(t); t = setTimeout(fill, 150); };
    const cur = S.detail && S.detail.fiche; if (cur) $('#fuQ', m).value = cur.nom || '';
    fill();
  };

  window.openFusion = async function (a, b) {
    let c;
    try { c = await call('comparer', a, b); } catch (e) { return toast(e.message || String(e), true); }
    const poids = (l) => l.parents + l.enfants + l.conjoints + l.sources + l.medias + (l.insee ? 3 : 0);
    let garder = poids(c.liens_a) >= poids(c.liens_b) ? 'a' : 'b';
    const lienTxt = (l) => [`${l.parents} parent(s)`, `${l.conjoints} conjoint(s)`, `${l.enfants} enfant(s)`, `${l.sources} source(s)`, `${l.medias} photo(s)/doc(s)`, l.insee ? 'lié INSEE' : ''].filter(Boolean).join(' · ');
    const m = modal(`<h3>Fusionner deux fiches</h3>
      <p class="count">Les liens (parents, conjoints, enfants, sources, photos, témoins, tâches) des deux fiches sont tous conservés. Pour chaque information différente, choisis la bonne valeur.</p>
      ${c.conflit_parents.length ? `<div class="note">Attention : les deux fiches ont un ${c.conflit_parents.join(' et une ')} différent(e). Celui de la fiche gardée sera conservé ; vérifie ensuite.</div>` : ''}
      <div class="fu-k">
        <label><input type="radio" name="fuG" value="a" ${garder === 'a' ? 'checked' : ''}><span><b>Garder la fiche A</b><br><span class="count">${esc(nm(c.a))} ${esc(c.a.dates)}<br>${esc(lienTxt(c.liens_a))}</span></span></label>
        <label><input type="radio" name="fuG" value="b" ${garder === 'b' ? 'checked' : ''}><span><b>Garder la fiche B</b><br><span class="count">${esc(nm(c.b))} ${esc(c.b.dates)}<br>${esc(lienTxt(c.liens_b))}</span></span></label>
      </div>
      <table class="fu-t"><tr><th></th><th>Fiche A</th><th>Fiche B</th></tr>
      ${c.champs.filter(r => r.a || r.b).map(r => r.different ? `<tr><td>${esc(r.libelle)}</td>
        <td><label><input type="radio" name="fu_${r.champ}" value="a" ${r.choix === 'a' ? 'checked' : ''}>${esc(r.a) || '<i class="count">vide</i>'}</label></td>
        <td><label><input type="radio" name="fu_${r.champ}" value="b" ${r.choix === 'b' ? 'checked' : ''}>${esc(r.b) || '<i class="count">vide</i>'}</label></td></tr>`
        : `<tr class="same"><td>${esc(r.libelle)}</td><td colspan="2">${esc(r.a)}</td></tr>`).join('')}</table>
      <div class="actions"><button class="primary" id="fuOk">Fusionner</button><button onclick="closeModal()">Annuler</button></div>
      <p class="count">Tu peux annuler la fusion ensuite avec ↶ Annuler (Ctrl+Z).</p>`);
    m.querySelectorAll('[name=fuG]').forEach(r => r.onchange = () => { garder = r.value; });
    $('#fuOk', m).onclick = () => guard(async () => {
      const choix = {};
      c.champs.forEach(r => {
        const el = m.querySelector(`[name=fu_${r.champ}]:checked`);
        const v = el ? el.value : 'a';
        // 'a' = valeur de la fiche gardée ; 'b' = valeur de l'autre fiche
        choix[r.champ] = (v === garder) ? 'a' : 'b';
      });
      const [g, s] = garder === 'a' ? [a, b] : [b, a];
      const r = await call('fusionner', g, s, choix);
      closeModal(); toast('Fiches fusionnées'); S.props = {};
      if (window.refreshStatus) await refreshStatus();
      await focusPerson(r.id);
    });
  };

  // ------------------------------------------------------------ tâches
  window.openTacheModal = function (t, apres) {
    const m = modal(`<h3>${t.id ? 'Modifier la tâche' : 'Ajouter à ma liste « à faire »'}</h3>
      ${t.personne ? `<p class="count">Pour ${esc(nm(t.personne))}</p>` : ''}
      <div class="form">
        <div class="full"><label>À faire</label><input id="ta_t" value="${esc(t.titre || '')}" placeholder="ex. Demander l'acte de mariage à la mairie d'Étaples"></div>
        <div><label>Statut</label><select id="ta_s">${Object.entries(STAT).map(([k, v]) => `<option value="${k}" ${(t.statut || 'a_faire') === k ? 'selected' : ''}>${v}</option>`).join('')}</select></div>
        <div><label style="display:flex;gap:6px;align-items:center;margin-top:24px"><input type="checkbox" id="ta_p" style="width:auto" ${t.priorite ? 'checked' : ''}> Prioritaire</label></div>
        <div class="full"><label>Notes</label><textarea id="ta_n" rows="3" placeholder="Date de la demande, adresse, coût, réponse…">${esc(t.notes || '')}</textarea></div>
      </div>
      <div class="actions"><button class="primary" id="ok">Enregistrer</button>${t.id ? '<button class="danger" id="del">Supprimer</button>' : ''}<button id="cancel">Annuler</button></div>`);
    $('#cancel', m).onclick = closeModal;
    if (t.id) $('#del', m).onclick = () => guard(async () => { await call('delete_tache', t.id); closeModal(); apres && apres(); });
    $('#ok', m).onclick = () => guard(async () => {
      await call('save_tache', { id: t.id || null, person_id: t.person_id || (t.personne && t.personne.id) || null, titre: $('#ta_t', m).value,
        champ: t.champ || '', statut: $('#ta_s', m).value, priorite: $('#ta_p', m).checked ? 1 : 0, notes: $('#ta_n', m).value });
      closeModal(); toast('Liste « à faire » mise à jour'); apres && apres();
    });
  };

  window.tacheLigne = (t, avecPersonne) => `<div class="ta-it ${t.statut}">
      <span class="ta-st ${t.statut}">${esc(STAT[t.statut] || t.statut)}</span>
      <span class="tt">${t.priorite ? '<span class="ta-prio">★</span> ' : ''}<b>${esc(t.titre)}</b>
        ${avecPersonne && t.personne ? ` · <a class="lnk" data-goto="${t.personne.id}">${esc(nm(t.personne))}</a>` : ''}
        ${t.notes ? `<br><span class="count">${esc(t.notes)}</span>` : ''}</span>
      <button class="small" data-tache="${t.id}">Modifier</button></div>`;

  window.openListeAFaire = async function () {
    let filtre = 'ouvertes';
    const m = modal(`<div style="display:flex;align-items:center;gap:10px"><h3 style="margin:0;flex:1">Liste « à faire »</h3><button class="small" id="taNew">+ tâche générale</button><button class="small" onclick="closeModal()">Fermer</button></div>
      <div class="ta-f">${[['ouvertes', 'En cours'], ['a_faire', 'À faire'], ['demande', 'Demandé'], ['trouve', 'Trouvé'], ['abandon', 'Abandonné'], ['tout', 'Tout']].map(([k, l]) => `<button class="chip" data-f="${k}">${l}</button>`).join('')}</div>
      <div id="taL"></div>`);
    m.style.width = 'min(820px, 94vw)';
    const draw = async () => {
      const all = await call('taches', '');
      const vis = all.filter(t => filtre === 'tout' || (filtre === 'ouvertes' ? ['a_faire', 'demande'].includes(t.statut) : t.statut === filtre));
      m.querySelectorAll('[data-f]').forEach(b => b.classList.toggle('on', b.dataset.f === filtre));
      $('#taL', m).innerHTML = vis.map(t => tacheLigne(t, true)).join('') || '<div class="count">Rien ici. Ajoute des tâches depuis une fiche ou depuis « Chercher l\'acte ».</div>';
      $('#taL', m).querySelectorAll('[data-goto]').forEach(a => a.onclick = () => { closeModal(); focusPerson(+a.dataset.goto); });
      $('#taL', m).querySelectorAll('[data-tache]').forEach(b => b.onclick = () => openTacheModal(all.find(x => x.id === +b.dataset.tache), () => openListeAFaire()));
    };
    m.querySelectorAll('[data-f]').forEach(b => b.onclick = () => { filtre = b.dataset.f; draw(); });
    $('#taNew', m).onclick = () => openTacheModal({}, () => openListeAFaire());
    draw();
  };
})();
