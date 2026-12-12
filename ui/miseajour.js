/* Mises à jour automatiques : vérification, téléchargement, installation. */
(function () {
  const css = `.maj-notes{max-height:260px;overflow:auto;background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px 12px;font-size:13px;white-space:pre-wrap;margin:8px 0 12px}
  .maj-bar{height:8px;background:var(--bg);border-radius:4px;overflow:hidden;margin:10px 0}.maj-bar>div{height:100%;background:var(--accent);width:0;transition:width .3s}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);

  const notesTxt = (n) => (n || '').replace(/\r/g, '').replace(/^#+\s*/gm, '').replace(/\*\*/g, '').trim() || 'Pas de détail pour cette version.';

  window.verifierMiseAJour = async function (manuel) {
    let r;
    try { r = await call('check_update', !!manuel); }
    catch (e) { if (manuel) modal(`<h3>Mise à jour</h3><p>Impossible de vérifier pour le moment (pas d'accès à Internet ?).</p><p class="count">${esc(e.message || e)}</p><div class="actions"><button onclick="closeModal()">Fermer</button></div>`); return; }
    if (!r.disponible) {
      if (manuel) modal(`<h3>Mise à jour</h3><p>Tu as la dernière version (${esc(r.actuelle)}).</p><div class="actions"><button onclick="closeModal()">Fermer</button></div>`);
      return;
    }
    const m = modal(`<h3>Nouvelle version ${esc(r.version)} disponible</h3>
      <p class="count">Version installée : ${esc(r.actuelle)}${r.date ? ' · publiée le ' + esc(r.date.split('-').reverse().join('/')) : ''}</p>
      <div class="maj-notes">${esc(notesTxt(r.notes))}</div>
      ${r.installable ? '<p class="count">Ton arbre est sauvegardé avant l\'installation. L\'application se ferme puis redémarre toute seule.</p>'
        : '<p class="count">Installation automatique impossible ici (application lancée depuis les sources) : télécharge la nouvelle version sur la page GitHub.</p>'}
      <div id="majProg" class="hidden"><div class="maj-bar"><div></div></div><p class="count" id="majTxt"></p></div>
      <div class="actions">
        ${r.installable ? '<button class="primary" id="majGo">Installer maintenant</button>' : '<button class="primary" id="majPage">Ouvrir la page de téléchargement</button>'}
        <button id="majLater">Plus tard</button><div class="spacer"></div><button id="majSkip">Ignorer cette version</button>
      </div>`);
    $('#majLater', m).onclick = closeModal;
    $('#majSkip', m).onclick = () => guard(async () => { await call('ignore_update', r.version); closeModal(); });
    const pg = $('#majPage', m); if (pg) pg.onclick = () => call('open_url', r.page);
    const go = $('#majGo', m);
    if (go) go.onclick = () => guard(async () => {
      go.disabled = true; $('#majLater', m).disabled = true; $('#majSkip', m).disabled = true;
      $('#majProg', m).classList.remove('hidden');
      await call('start_update');
      for (;;) {
        await new Promise(res => setTimeout(res, 500));
        const e = await call('update_status');
        const pct = e.total ? Math.round(100 * e.fait / e.total) : 0;
        $('.maj-bar>div', m).style.width = (e.phase === 'pret' ? 100 : pct) + '%';
        if (e.phase === 'telechargement') $('#majTxt', m).textContent = `Téléchargement… ${pct} %` + (e.total ? ` (${(e.total / 1048576).toFixed(0)} Mo)` : '');
        else if (e.phase === 'verification') $('#majTxt', m).textContent = 'Vérification du fichier…';
        else if (e.phase === 'erreur') { $('#majTxt', m).textContent = 'Échec : ' + e.message; go.disabled = false; $('#majLater', m).disabled = false; go.textContent = 'Réessayer'; return; }
        else if (e.phase === 'pret') break;
      }
      $('#majTxt', m).textContent = 'Installation… l\'application va redémarrer.';
      await call('install_update');
    });
  };
})();
