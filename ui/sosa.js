/* Liste d'ascendance par numéro Sosa : page plein écran, export PDF et impression. */
(function () {
  const css = `
  #sosaOv{position:fixed;inset:0;background:var(--bg,#f4f1ea);z-index:40;display:flex;flex-direction:column}
  #sosaOv .fh{display:flex;align-items:center;gap:10px;padding:12px 18px;border-bottom:1px solid var(--line);background:var(--panel,#fffdf8);flex-wrap:wrap}
  #sosaOv .fh h2{font-size:17px;margin:0;font-weight:600}#sosaOv .fh .sp{flex:1}#sosaOv select{width:auto}
  #sosaOv .fb{overflow:auto;padding:12px 22px 30px}
  #sosaOv h3{margin:18px 0 6px;font-size:15px;border-bottom:2px solid var(--accent);padding-bottom:4px;display:flex;gap:12px;align-items:center}
  #sosaOv .jauge{flex:0 0 160px;height:8px;border-radius:9px;background:var(--line);overflow:hidden}#sosaOv .jauge i{display:block;height:100%;background:var(--accent)}
  #sosaOv table{width:100%;border-collapse:collapse;font-size:13.5px;background:var(--panel,#fff)}
  #sosaOv td{padding:6px 10px;border-top:1px solid var(--line);vertical-align:top}#sosaOv td.n{width:70px;font-weight:700;color:var(--accent)}
  #sosaOv td.dt{color:var(--muted);font-size:12.5px;width:32%}#sosaOv a.pl{color:var(--accent);cursor:pointer;font-weight:600}
  #sosaOv .im{color:#a0522d;font-size:12px}`;
  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const e = (s) => esc(s == null ? '' : String(s));

  window.closeSosa = () => { const o = document.getElementById('sosaOv'); if (o) o.remove(); document.removeEventListener('keydown', escK, true); };
  function escK(ev) { if (ev.key === 'Escape' && !document.querySelector('.modal-bg')) { ev.stopPropagation(); closeSosa(); } }

  window.openSosa = async function () {
    const r = await call('sosa_liste').catch(err => { toast(err.message, true); return null; });
    if (!r) return;
    if (!r.racine) return toast("Choisis d'abord la personne n° 1 : sur sa fiche, « Définir comme Sosa 1 »", true);
    closeSosa();
    const ov = document.createElement('div'); ov.id = 'sosaOv';
    const gmax = r.generations.length;
    ov.innerHTML = `<div class="fh"><h2>Ascendance de ${e(r.racine.nom)}</h2><span class="count">${r.total} personne(s) sur ${gmax} génération(s)</span><span class="sp"></span>
      <label class="count">Générations</label><select id="soG">${r.generations.map(g => `<option value="${g.gen}" ${g.gen === gmax ? 'selected' : ''}>${g.gen}</option>`).join('')}</select>
      <button id="soPdf" class="primary">Exporter en PDF</button><button id="soImp">Imprimer</button><button id="soX">Fermer</button></div>
      <div class="fb"><p class="count">Numérotation Sosa-Stradonitz : ${e(r.racine.nom)} porte le n° 1 ; le père d'une personne n° N porte 2N, sa mère 2N + 1. Pour chaque génération, le nombre d'ancêtres trouvés sur le nombre possible.</p><div id="soL"></div></div>`;
    document.body.appendChild(ov);
    document.addEventListener('keydown', escK, true);
    const dessine = () => {
      const g = +$('#soG', ov).value;
      $('#soL', ov).innerHTML = r.generations.filter(x => x.gen <= g).map(x => `<h3>Génération ${x.gen} — ${e(x.nom)}
          <span class="count">${x.trouves} / ${x.possibles} (${x.pct} %)</span><span class="jauge"><i style="width:${x.pct}%"></i></span></h3>
        <table>${x.personnes.map(p => `<tr><td class="n">${p.n}</td><td><a class="pl" data-id="${p.id}">${e(p.nom)}</a>
          ${p.autres.length ? `<div class="im">implexe : aussi n° ${p.autres.join(', ')}</div>` : ''}</td>
          <td class="dt">${p.naissance ? '° ' + e(p.naissance) : ''}</td><td class="dt">${p.deces ? '† ' + e(p.deces) : ''}</td></tr>`).join('')}</table>`).join('');
      ov.querySelectorAll('a[data-id]').forEach(a => a.onclick = () => { closeSosa(); focusPerson(+a.dataset.id, false); });
    };
    $('#soG', ov).onchange = dessine; dessine();
    $('#soX', ov).onclick = closeSosa;
    $('#soPdf', ov).onclick = () => guard(async () => { const x = await call('sosa_pdf', +$('#soG', ov).value); if (!x.cancelled) toast('PDF enregistré : ' + x.path); });
    $('#soImp', ov).onclick = () => guard(async () => { await call('sosa_imprimer', +$('#soG', ov).value); toast('Aperçu ouvert dans le navigateur'); });
  };
})();
