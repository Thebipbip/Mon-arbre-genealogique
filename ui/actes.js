/* Actes à chercher : page plein écran, classée par département et commune, export PDF. */
(function () {
  const css = `
  #actOv{position:fixed;inset:0;background:var(--bg,#f4f1ea);z-index:40;display:flex;flex-direction:column}
  #actOv .fh{display:flex;align-items:center;gap:10px;padding:12px 18px;border-bottom:1px solid var(--line);background:var(--panel,#fffdf8);flex-wrap:wrap}
  #actOv .fh h2{font-size:17px;margin:0;font-weight:600}#actOv .fh .sp{flex:1}#actOv select{width:auto}
  #actOv .fb{overflow:auto;padding:12px 22px 30px}
  #actOv .resume{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:6px}
  #actOv .resume a{border:1px solid var(--line);border-radius:99px;padding:3px 10px;font-size:12.5px;cursor:pointer;background:var(--panel,#fff)}
  #actOv .resume a.on{background:var(--accent);color:#fff;border-color:var(--accent)}
  #actOv h3.dp{margin:18px 0 4px;font-size:16px;border-bottom:2px solid var(--accent);padding-bottom:4px;display:flex;gap:10px;align-items:baseline}
  #actOv h4.cm{margin:12px 0 4px;color:#7a5a2f;font-size:13.5px;text-transform:none;letter-spacing:0}
  #actOv table{width:100%;border-collapse:collapse;font-size:13.5px;background:var(--panel,#fff);border-radius:8px;overflow:hidden}
  #actOv td{padding:6px 10px;border-top:1px solid var(--line);vertical-align:top}
  #actOv td.an{white-space:nowrap;width:95px}#actOv td.cs{color:var(--muted);font-size:12.5px;width:40%}
  #actOv td.bt{width:1%;white-space:nowrap}#actOv a.pl{color:var(--accent);cursor:pointer}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const e = (s) => esc(s == null ? '' : String(s));
  const F = { dep: '', type: '', ou: '' };

  window.closeActes = () => { const o = document.getElementById('actOv'); if (o) o.remove(); document.removeEventListener('keydown', escK, true); };
  function escK(ev) { if (ev.key === 'Escape' && !document.querySelector('.modal-bg')) { ev.stopPropagation(); closeActes(); } }

  window.openActes = async function () {
    closeActes();
    const ov = document.createElement('div'); ov.id = 'actOv';
    ov.innerHTML = `<div class="fh"><h2>Actes à chercher</h2><span class="count" id="acN"></span><span class="sp"></span>
      <select id="acD"><option value="">Tous les départements</option></select>
      <select id="acT"><option value="">Tous les actes</option></select>
      <button id="acFdr" title="Actes regroupés par lieu, avec mairie, archives, horaires">Feuille de route terrain</button><button id="acPdf" class="primary">Exporter en PDF</button><button id="acImp">Imprimer</button><button id="acX">Fermer</button></div>
      <div class="fb"><p class="count">Événements renseignés dans l'arbre mais sans source, classés par département, commune et date, avec l'endroit où trouver l'acte. Une fois l'acte trouvé, ajoute la source sur la fiche : il disparaît de la liste.</p>
      <div class="resume" id="acR"></div><div id="acL"><div class="loading">Chargement…</div></div></div>`;
    document.body.appendChild(ov);
    document.addEventListener('keydown', escK, true);
    $('#acX', ov).onclick = closeActes;
    $('#acPdf', ov).onclick = () => guard(async () => { const r = await call('actes_pdf', F); if (!r.cancelled) toast('PDF enregistré : ' + r.path); });
    $('#acFdr', ov).onclick = () => guard(async () => {
      $('#acFdr', ov).disabled = true; toast('Recherche des coordonnées des mairies et archives…');
      try { const r = await call('terrain_feuille', F); if (!r.cancelled) toast(`Feuille de route enregistrée (${r.lieux} lieu(x)) : ${r.path}`); }
      finally { $('#acFdr', ov).disabled = false; }
    });
    $('#acImp', ov).onclick = () => guard(async () => { await call('actes_imprimer', F); toast('Aperçu ouvert dans le navigateur'); });
    $('#acD', ov).onchange = () => { F.dep = $('#acD', ov).value; charger(ov); };
    $('#acT', ov).onchange = () => { F.type = $('#acT', ov).value; charger(ov); };
    charger(ov, true);
    // après « Chercher » › « J'ai trouvé l'acte » ou « + source », la liste se met à jour
    const mo = new MutationObserver(() => { if (!document.getElementById('actOv')) return mo.disconnect(); if (!$('#modalRoot').innerHTML) charger(ov); });
    mo.observe($('#modalRoot'), { childList: true });
  };

  const contact = (titre, c) => !c ? '' : `<div class="note" style="margin:8px 0"><b>${e(titre)}</b> — ${e(c.nom || '')}<br>
      ${e([c.adresse, c.code_postal, c.ville].filter(Boolean).join(' '))}
      ${c.telephone ? `<br>Tél. <a href="tel:${e(c.telephone.replace(/\s/g, ''))}">${e(c.telephone)}</a>` : ''}
      ${c.courriel ? `<br><a href="mailto:${e(c.courriel)}">${e(c.courriel)}</a>` : ''}
      ${c.site ? `<br><a class="pl" data-url="${e(c.site)}">${e(c.site)}</a>` : ''}
      ${(c.horaires || []).length ? `<br>Horaires : ${c.horaires.map(e).join(' ; ')}` : ''}
      ${c.fiche ? `<br><a class="pl" data-url="${e(c.fiche)}">Fiche FranceArchives</a>` : ''}
      <br><span class="count">Source : ${e(c.source || '')}</span></div>`;

  async function ficheTerrain(code, commune, dep) {
    const m = modal(`<h3>Où chercher à ${e(commune)} (${e(dep)})</h3><div id="ftR"><div class="loading">Recherche dans l'annuaire de l'administration et l'annuaire des archives…</div></div>
      <div class="actions"><span class="spacer"></span><button onclick="closeModal()">Fermer</button></div>`);
    m.style.width = 'min(680px, 96vw)';
    try {
      const f = await call('terrain_fiche', code, commune, dep);
      $('#ftR', m).innerHTML = (f.mairie ? contact('Mairie (état civil)', f.mairie) : `<p class="count">${e(f.erreur_mairie || 'Mairie non trouvée dans l\'annuaire (commune fusionnée ou ancienne ?).')}</p>`)
        + contact('Archives communales', f.archives_communales) + contact('Archives départementales', f.archives_departementales)
        + `<ul class="count">${f.conseils.map(x => `<li>${e(x)}</li>`).join('')}</ul><p class="count">Coordonnées issues des annuaires publics, mises en cache 30 jours : vérifiez par téléphone avant de vous déplacer.</p>`;
      m.querySelectorAll('[data-url]').forEach(a => a.onclick = () => call('open_url', a.dataset.url).catch(() => window.open(a.dataset.url)));
    } catch (err) { $('#ftR', m).innerHTML = `<p>${e(err.message)}</p>`; }
  }

  async function courrierMairie(item) {
    const m = modal(`<h3>Demande d'acte à la mairie</h3>
      <div class="form"><div class="full"><label>Votre lien avec la personne (facultatif)</label><input id="crL" placeholder="ex. petit-fils, arrière-petite-fille"></div></div>
      <textarea id="crT" class="ocr-t" style="height:280px"></textarea><p class="count" id="crN"></p>
      <div class="actions"><button class="primary" id="crC">Copier le texte</button><button id="crM">Ouvrir dans la messagerie</button><span class="spacer"></span><button onclick="closeModal()">Fermer</button></div>`);
    m.style.width = 'min(720px, 96vw)';
    let r = null;
    const maj = async () => { try { r = await call('terrain_courrier', item, $('#crL', m).value); $('#crT', m).value = r.texte; $('#crN', m).textContent = r.note + (r.courriel ? ' Courriel de la mairie : ' + r.courriel : ''); } catch (err) { toast(err.message, true); } };
    let t = null; $('#crL', m).oninput = () => { clearTimeout(t); t = setTimeout(maj, 400); };
    $('#crC', m).onclick = async () => { try { await navigator.clipboard.writeText($('#crT', m).value); toast('Texte copié'); } catch (_) { $('#crT', m).select(); document.execCommand('copy'); toast('Texte copié'); } };
    $('#crM', m).onclick = () => { const url = `mailto:${encodeURIComponent((r && r.courriel) || '')}?subject=${encodeURIComponent((r && r.objet) || 'Demande d\'acte')}&body=${encodeURIComponent($('#crT', m).value.split('\n').slice(2).join('\n'))}`; call('open_url', url).catch(err => toast(err.message, true)); };
    maj();
  }

  async function charger(ov, init) {
    let r;
    try { r = await call('actes_a_chercher', F); } catch (err) { return toast(err.message, true); }
    if (init) {
      $('#acD', ov).innerHTML += r.choix_deps.map(([c, n]) => `<option value="${e(c)}">${e(n)} (${e(c)})</option>`).join('');
      $('#acT', ov).innerHTML += Object.entries(r.types).map(([k, v]) => `<option value="${k}">${e(v)}</option>`).join('');
      $('#acD', ov).value = F.dep; $('#acT', ov).value = F.type;
    }
    $('#acN', ov).textContent = `${r.total} acte(s)` + (r.total !== r.total_tous ? ` sur ${r.total_tous}` : '');
    $('#acR', ov).innerHTML = Object.entries(r.ou).filter(([k]) => r.par_ou[k] || F.ou === k)
      .map(([k, v]) => `<a data-ou="${k}" class="${F.ou === k ? 'on' : ''}">${e(v)} · ${r.par_ou[k]}</a>`).join('');
    ov.querySelectorAll('[data-ou]').forEach(a => a.onclick = () => { F.ou = F.ou === a.dataset.ou ? '' : a.dataset.ou; charger(ov); });
    $('#acL', ov).innerHTML = r.departements.map(d => `<h3 class="dp">${e(d.nom)} <span class="count">${d.nb} acte(s)</span>
        ${d.archives ? `<a class="pl" data-url="${e(d.archives)}" style="font-size:12.5px;font-weight:400">archives en ligne</a>` : ''}</h3>
      ${d.communes.map(c => `<h4 class="cm">${e(c.commune)} ${c.commune === 'Commune non précisée' ? '' : `<button class="small" data-ou="${e(c.commune)}" data-dep="${e(d.dep)}" data-code="${e((c.items.find(i => i.code) || {}).code || '')}">Où chercher ?</button>`}</h4><table>${c.items.map(i => `<tr>
        <td class="an">${e(i.date || '?')}</td><td><b>${e(i.champ === 'mariage' ? i.libelle : i.type)}</b><br><a class="pl" data-id="${i.pid}">${e(i.personne)}</a></td>
        <td class="cs">${e(i.conseil)}</td>
        <td class="bt"><button class="small" data-ch="${i.pid}" data-champ="${i.champ}" data-conj="${i.conjoint || ''}">Chercher</button>
        <button class="small" data-src="${i.pid}" data-champ="${i.champ}">+ source</button>${i.ou === 'mairie' ? `<button class="small" data-courrier='${e(JSON.stringify(i))}'>Courrier</button>` : ''}</td></tr>`).join('')}</table>`).join('')}`).join('')
      || '<p>Aucun acte à chercher : tout est sourcé.</p>';
    ov.querySelectorAll('h4 [data-ou]').forEach(b => b.onclick = () => ficheTerrain(b.dataset.code, b.dataset.ou, b.dataset.dep));
    ov.querySelectorAll('[data-courrier]').forEach(b => b.onclick = () => courrierMairie(JSON.parse(b.dataset.courrier)));
    ov.querySelectorAll('[data-url]').forEach(a => a.onclick = () => call('open_url', a.dataset.url).catch(() => window.open(a.dataset.url)));
    ov.querySelectorAll('a[data-id]').forEach(a => a.onclick = () => { closeActes(); focusPerson(+a.dataset.id, false); });
    ov.querySelectorAll('[data-ch]').forEach(b => b.onclick = () => guard(async () => {
      const d = await call('get_person', +b.dataset.ch); openChercherActe(d.fiche, b.dataset.champ, b.dataset.conj ? +b.dataset.conj : null, d);
    }));
    ov.querySelectorAll('[data-src]').forEach(b => b.onclick = () => guard(async () => {
      const d = await call('get_person', +b.dataset.src);
      openCitationModal(d.fiche, d, { champ: b.dataset.champ }, () => {});
    }));
  }
})();
