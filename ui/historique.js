/* Historique : « Annuler la dernière action » (Ctrl+Z / Cmd+Z) et fenêtre des sauvegardes.
 *
 * Fonctions globales :
 *   initHistorique()            à appeler une fois après l'init de la page : raccourcis clavier,
 *                               bouton #btnUndo (s'il existe), mise à jour automatique du bouton
 *                               après chaque refreshAll()/focusPerson().
 *   annulerDerniereAction()     call('undo') puis rafraîchit l'affichage.
 *   retablirAction()            call('redo') (Ctrl+Maj+Z / Cmd+Maj+Z / Ctrl+Y).
 *   majBoutonAnnuler(label)     met à jour le bouton « Annuler : … » ; sans argument, interroge Python.
 *   openSauvegardes()           fenêtre : liste, « Sauvegarder maintenant », « Restaurer », « Ouvrir le dossier ».
 *
 * Dépend des helpers de index.html : call, $, esc, toast, modal, closeModal, guard, refreshAll,
 * focusPerson, S. Méthodes Python : undo, redo, undo_state, list_backups, backup_now,
 * restore_backup, open_data_folder.
 */
(function () {
  const css = `
  #btnUndo { max-width: 280px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  #btnUndo:disabled { opacity: .45; cursor: default; }
  .hist-list { border: 1px solid var(--line); border-radius: 8px; max-height: 50vh; overflow: auto; margin: 8px 0 12px; }
  .hist-row { display: flex; align-items: center; gap: 10px; padding: 8px 10px; border-bottom: 1px solid var(--line); }
  .hist-row:last-child { border-bottom: 0; }
  .hist-row .hist-main { flex: 1; min-width: 0; }
  .hist-row .hist-title { font-weight: 600; }
  .hist-row .hist-sub { color: var(--muted); font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .hist-tag { font-size: 11px; padding: 1px 7px; border-radius: 8px; background: var(--bg); border: 1px solid var(--line); color: var(--muted); white-space: nowrap; }
  .hist-tag.manuelle { color: var(--accent); border-color: var(--accent); }
  .hist-new { display: flex; gap: 8px; align-items: center; }
  .hist-new input { flex: 1; }
  .hist-empty { padding: 14px; color: var(--muted); text-align: center; }
  .hist-note { color: var(--muted); font-size: 12px; margin: 6px 0 0; }
  `;
  const st = document.createElement('style');
  st.textContent = css;
  document.head.appendChild(st);

  const TYPES = { auto: 'Automatique', manuelle: 'Manuelle', import: 'Avant import',
                  restauration: 'Avant restauration', autre: 'Autre' };
  let busy = false;

  function enSaisie(el) {
    if (!el) return false;
    const t = (el.tagName || '').toLowerCase();
    return t === 'input' || t === 'textarea' || t === 'select' || el.isContentEditable;
  }
  function modaleOuverte() {
    const r = document.getElementById('modalRoot');
    return !!(r && r.firstElementChild);
  }

  function taille(o) {
    if (o < 1024) return o + ' o';
    if (o < 1024 * 1024) return Math.round(o / 1024) + ' Ko';
    return (o / 1024 / 1024).toFixed(1).replace('.', ',') + ' Mo';
  }

  window.majBoutonAnnuler = async function (label) {
    if (label === undefined) {
      try { label = (await call('undo_state')).annuler; } catch (e) { return; }
    }
    const b = document.getElementById('btnUndo');
    if (!b) return;
    b.disabled = !label;
    b.textContent = label ? `↶ Annuler : ${label}` : '↶ Annuler';
    b.title = label ? `Annuler « ${label} » (Ctrl+Z / ⌘Z)` : 'Rien à annuler';
  };

  async function rafraichirApres() {
    if (typeof S !== 'undefined' && S.current) {
      try { await focusPerson(S.current, false); return; }
      catch (e) { S.current = null; S.detail = null; } // la personne n'existe plus
    }
    if (window.refreshAll) await refreshAll();
  }

  async function bascule(methode, verbe) {
    if (busy) return;
    busy = true;
    try {
      const r = await call(methode);
      if (!r.label) toast(methode === 'undo' ? 'Rien à annuler' : 'Rien à rétablir');
      else {
        toast(`${verbe} : ${r.label}`);
        if (window.refreshAll) await refreshAll();
        await rafraichirApres();
      }
      majBoutonAnnuler(r.annuler || null);
    } catch (e) { toast(e.message, true); }
    finally { busy = false; }
  }
  window.annulerDerniereAction = () => bascule('undo', 'Annulé');
  window.retablirAction = () => bascule('redo', 'Rétabli');

  window.initHistorique = function () {
    document.addEventListener('keydown', (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      if (enSaisie(document.activeElement) || modaleOuverte()) return;
      const k = e.key.toLowerCase();
      if (k === 'z' && !e.shiftKey) { e.preventDefault(); annulerDerniereAction(); }
      else if ((k === 'z' && e.shiftKey) || (k === 'y' && e.ctrlKey)) { e.preventDefault(); retablirAction(); }
    });
    const b = document.getElementById('btnUndo');
    if (b) b.onclick = () => annulerDerniereAction();
    // après chaque rafraîchissement de l'écran, on met le bouton à jour
    for (const nom of ['refreshAll', 'focusPerson']) {
      const f = window[nom];
      if (typeof f === 'function' && !f.__hist) {
        const w = async function (...a) { try { return await f.apply(this, a); } finally { majBoutonAnnuler(); } };
        w.__hist = true;
        window[nom] = w;
      }
    }
    majBoutonAnnuler();
  };

  window.openSauvegardes = function () {
    const m = modal(`<h3>Sauvegardes</h3>
      <div class="hist-new"><input id="histLabel" placeholder="Nom de la sauvegarde (facultatif)">
        <button class="primary" id="histNow">Sauvegarder maintenant</button></div>
      <div class="hist-list" id="histList"><div class="hist-empty">Chargement…</div></div>
      <p class="hist-note">Une sauvegarde automatique est faite au démarrage si l'arbre a changé (les 10 dernières sont gardées).
        Les sauvegardes manuelles et celles faites avant un import ou une restauration ne sont jamais effacées.</p>
      <div class="actions"><button id="histFolder">Ouvrir le dossier</button><button id="histClose">Fermer</button></div>`);
    const list = $('#histList', m);

    async function charger() {
      const items = await call('list_backups');
      if (!items.length) { list.innerHTML = '<div class="hist-empty">Aucune sauvegarde pour l’instant.</div>'; return; }
      list.innerHTML = items.map((b, i) => `<div class="hist-row">
        <div class="hist-main">
          <div class="hist-title">${esc(b.date)}${b.libelle ? ' – ' + esc(b.libelle) : ''}</div>
          <div class="hist-sub">${b.personnes == null ? 'illisible' : b.personnes + ' personne' + (b.personnes > 1 ? 's' : '')}
            · ${taille(b.taille)} · ${esc(b.nom)}</div>
        </div>
        <span class="hist-tag ${esc(b.type)}">${esc(TYPES[b.type] || b.type)}</span>
        <button data-restore="${i}">Restaurer</button></div>`).join('');
      list.querySelectorAll('[data-restore]').forEach(el => el.onclick = () => {
        const b = items[+el.dataset.restore];
        const c = modal(`<h3>Restaurer cette sauvegarde ?</h3>
          <p>L'arbre actuel sera remplacé par la sauvegarde du <b>${esc(b.date)}</b>
          (${b.personnes ?? '?'} personnes).</p>
          <p class="hist-note">L'état actuel est d'abord sauvegardé (« avant restauration ») et la restauration
          peut être annulée avec Ctrl+Z / ⌘Z.</p>
          <div class="actions"><button class="primary" id="yes">Restaurer</button><button id="no">Annuler</button></div>`);
        $('#no', c).onclick = () => openSauvegardes();
        $('#yes', c).onclick = () => guard(async () => {
          const r = await call('restore_backup', b.nom);
          closeModal();
          toast(`Sauvegarde restaurée (${r.personnes} personnes)`);
          if (typeof S !== 'undefined') { S.props = {}; }
          await rafraichirApres();
          if (typeof S !== 'undefined' && !S.current) {
            const l = await call('list_persons', '').catch(() => []);
            if (l.length) await focusPerson(l[0].id);
          }
          majBoutonAnnuler();
        });
      });
    }

    $('#histNow', m).onclick = () => guard(async () => {
      const nom = await call('backup_now', $('#histLabel', m).value.trim());
      $('#histLabel', m).value = '';
      toast('Sauvegarde créée');
      await charger();
      return nom;
    });
    $('#histFolder', m).onclick = () => guard(() => call('open_data_folder'));
    $('#histClose', m).onclick = closeModal;
    guard(charger);
    return m;
  };
})();
