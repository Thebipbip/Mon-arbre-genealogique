/* Thème (clair / sombre / comme le système) et taille du texte. appliquerApparence(theme, taille). */
(function () {
  const st = document.createElement('style');
  st.textContent = `
  body.sombre { --bg:#1d1f1e; --panel:#262927; --line:#3a3f3c; --ink:#e7e3da; --muted:#a29d93; --accent:#6fae98; --accent-soft:#2c3c36;
    --homme:#7fa6d6; --femme:#d48aa3; --ok:#6fc08f; --warn:#e0a84a; --bad:#e07070; color-scheme: dark; }
  body.sombre input, body.sombre select, body.sombre textarea { background:#1f2220; color:var(--ink); border-color:var(--line); }
  body.sombre .modal, body.sombre .pbox, body.sombre .mcard, body.sombre .br-c, body.sombre .menu-list, body.sombre .carte,
  body.sombre .fu-k label, body.sombre .ra-t, body.sombre #acOv .ah, body.sombre #friseOv .fh, body.sombre #acOv .acl,
  body.sombre .ft, body.sombre header, body.sombre footer, body.sombre .ac-list { background:var(--panel)!important; color:var(--ink); }
  body.sombre #acOv, body.sombre #friseOv, body.sombre #carteOv, body.sombre #eventailOv { background:var(--bg)!important; }
  body.sombre svg [fill="#fffdf8"], body.sombre svg [fill="#fff"], body.sombre svg [fill="#ffffff"], body.sombre svg [fill="#f4f1ea"] { fill:#262927; }
  body.sombre svg [stroke="#d9d2c3"] { stroke:#4a504c; }
  body.sombre svg text[fill="#2a2620"], body.sombre svg text[fill="#2b2a27"] { fill:#e7e3da; }
  body.sombre svg text[fill="#8a8478"], body.sombre svg text[fill="#6f695e"] { fill:#a29d93; }
  body.sombre .note { background:#2f2a20; color:#eadbb8; border-color:#4a3f2a; }
  body.sombre .toast { background:#e7e3da; color:#1d1f1e; }
  body.sombre .mthumb, body.sombre .ta-st { background:#1f2220; }
  body.sombre button.primary { color:#10201b; }
  body.sombre .leaflet-container { filter: brightness(.8) contrast(1.1); }
  body.sombre img { opacity:.95; }`;
  document.head.appendChild(st);
  let media = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
  let choix = 'clair';
  const maj = () => document.body.classList.toggle('sombre', choix === 'sombre' || (choix === 'systeme' && media && media.matches));
  if (media && media.addEventListener) media.addEventListener('change', maj);
  window.appliquerApparence = function (theme, taille) {
    choix = theme || 'clair';
    maj();
    const t = Math.max(80, Math.min(150, +taille || 100));
    document.documentElement.style.zoom = t === 100 ? '' : (t / 100);
  };
})();
