"""Site web de l'arbre en lecture seule : un dossier (index.html + photos) à ouvrir dans un navigateur,
à envoyer (zip) ou à mettre en ligne tel quel. Aucun serveur ni Internet nécessaire."""
import html
import json
import shutil
import zipfile
from datetime import date
from pathlib import Path

from .textutil import iso_to_display, year_of


CHAMPS = {"naissance": "Naissance", "bapteme": "Baptême", "deces": "Décès", "inhumation": "Inhumation", "mariage": "Mariage",
          "divorce": "Divorce", "general": "Général", "identite": "Identité", "profession": "Profession", "domicile": "Domicile"}


def _vivant_probable(p):
    yn = year_of(p.get("naiss_date") or p.get("bapt_date") or "")
    return not (p.get("deces_date") or p.get("inhum_date") or p.get("deces_lieu")) and (not yn or date.today().year - yn < 100)


def generer(arbre, photos, dest: Path, titre="", notes=True, sources=True, masquer_vivants=False, racine=None, sosa=None):
    dest = Path(dest)
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "photos").mkdir(parents=True)
    pers = {r["id"]: r for r in arbre._q("SELECT * FROM persons")}
    caches = {i for i, p in pers.items() if masquer_vivants and _vivant_probable(p)}
    ev = {}
    for e in arbre._q("SELECT * FROM events ORDER BY date_debut"):
        ev.setdefault(e["person_id"], []).append(e)
    cits = {}
    for c in arbre._q("SELECT * FROM citations"):
        cits.setdefault(c["person_id"], []).append(c)
    meds = {}
    for m in arbre._q("SELECT * FROM media WHERE type = 'photo' ORDER BY id"):
        meds.setdefault(m["person_id"], []).append(m)
    unions = arbre._q("SELECT * FROM unions")
    copies = {}

    def photo(nom):
        if nom in copies:
            return copies[nom]
        src = photos.path(nom)
        if not src or not src.exists() or not photos.is_image(nom):
            return None
        from PIL import Image, ImageOps
        out = f"{Path(nom).stem}.jpg"
        try:
            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((1200, 1200))
                im.save(dest / "photos" / out, "JPEG", quality=84)
                im.thumbnail((240, 240))
                im.save(dest / "photos" / f"m_{out}", "JPEG", quality=80)
        except Exception:  # noqa: BLE001
            return None
        copies[nom] = out
        return out

    data = {}
    for i, p in pers.items():
        if i in caches:
            data[i] = {"id": i, "cache": True, "nom": "", "prenoms": "Personne vivante", "sexe": p.get("sexe") or ""}
            continue
        d = {"id": i, "nom": p["nom"] or "", "prenoms": p["prenoms"] or "", "sexe": p.get("sexe") or "",
             "usage": p.get("nom_usage") or "", "surnom": p.get("surnom") or "", "autres": p.get("autres_prenoms") or "",
             "pere": p["pere_id"] if p["pere_id"] in pers else None, "mere": p["mere_id"] if p["mere_id"] in pers else None,
             "ev": []}
        for pre, lib in (("naiss", "Naissance"), ("bapt", "Baptême"), ("deces", "Décès"), ("inhum", "Inhumation")):
            if p.get(f"{pre}_date") or p.get(f"{pre}_lieu"):
                d["ev"].append([lib, iso_to_display(p.get(f"{pre}_date") or ""), p.get(f"{pre}_lieu") or "",
                                p.get(f"{pre}_date") or ""])
        if sosa and i in sosa:
            d["sosa"] = sosa[i]
        d["vies"] = [[("Profession" if e["type"] == "profession" else "Domicile"), e["valeur"] or "",
                      year_of(e["date_debut"] or ""), year_of(e["date_fin"] or ""), e["lieu"] or ""] for e in ev.get(i, [])]
        if notes and p.get("notes"):
            d["notes"] = p["notes"]
        if sources:
            d["src"] = [[CHAMPS.get(c["champ"], c["champ"] or ""), c["titre"] or "", c["cote"] or "", c["url"] or ""] for c in cits.get(i, [])]
        ph = [x for x in (photo(m["fichier"]) for m in sorted(meds.get(i, []), key=lambda m: m["fichier"] != p.get("photo"))) if x]
        if ph:
            d["ph"] = ph
        data[i] = d
    for u in unions:
        for a, b in ((u["p1"], u["p2"]), (u["p2"], u["p1"])):
            if a in data and b in pers and not data[a].get("cache"):
                data[a].setdefault("un", []).append([b, iso_to_display(u.get("mariage_date") or ""), u.get("mariage_lieu") or "",
                                                     iso_to_display(u.get("divorce_date") or ""), u.get("mariage_date") or ""])
    for d in data.values():
        if d.get("un"):
            d["un"].sort(key=lambda x: x[4] or "9999")
    titre = titre or "Notre arbre généalogique"
    page = PAGE.replace("__TITRE__", html.escape(titre)).replace(
        "__DATA__", json.dumps({"titre": titre, "personnes": list(data.values()), "racine": racine,
                                "date": date.today().strftime("%d/%m/%Y")}, ensure_ascii=False).replace("</", "<\\/"))
    (dest / "index.html").write_text(page, encoding="utf-8")
    (dest / "LISEZMOI.txt").write_text(
        "Ouvre index.html dans un navigateur (double-clic). Pour envoyer le site : envoie le fichier .zip voisin,\r\n"
        "à dézipper puis ouvrir index.html. Pour le mettre en ligne : dépose tout le dossier chez un hébergeur\r\n"
        "de pages statiques (GitHub Pages, Netlify, l'espace perso de ta box…).\r\n", encoding="utf-8")
    zp = dest.with_suffix(".zip")
    with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
        for f in dest.rglob("*"):
            z.write(f, Path(dest.name) / f.relative_to(dest))
    return {"dossier": str(dest), "zip": str(zp), "personnes": len(data) - len(caches), "masquees": len(caches),
            "photos": len(copies)}


PAGE = r"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITRE__</title><style>
:root{--bg:#f4f1ea;--panel:#fffdf9;--line:#e2dccf;--ink:#2b2a27;--muted:#77726a;--accent:#2f5d50;--h:#4a76a8;--f:#b0657f}
*{box-sizing:border-box}body{margin:0;font:15px/1.45 "Segoe UI",-apple-system,system-ui,sans-serif;background:var(--bg);color:var(--ink)}
header{background:var(--accent);color:#fff;padding:14px 20px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header h1{margin:0;font-size:20px;font-weight:600;flex:1;cursor:pointer}header input{padding:8px 12px;border-radius:8px;border:0;min-width:240px;font:inherit}
main{max-width:1100px;margin:0 auto;padding:18px}a{color:var(--accent);cursor:pointer;text-decoration:none}a:hover{text-decoration:underline}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px}
.it{background:var(--panel);border:1px solid var(--line);border-left:4px solid #9a948a;border-radius:8px;padding:8px 12px;cursor:pointer}
.it.M{border-left-color:var(--h)}.it.F{border-left-color:var(--f)}.it:hover{border-color:var(--accent)}.it .d{color:var(--muted);font-size:13px}
.noms{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 16px}.noms a{background:var(--panel);border:1px solid var(--line);border-radius:99px;padding:3px 10px;font-size:13px}
.fiche{display:grid;grid-template-columns:260px 1fr;gap:22px}@media(max-width:760px){.fiche{grid-template-columns:1fr}}
.carte{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.carte h3{margin:0 0 8px;font-size:13px;text-transform:uppercase;letter-spacing:.6px;color:#7a5a2f}
h2{margin:0 0 4px;font-size:26px;font-weight:600}.sous{color:var(--muted);margin-bottom:12px}
.ph{width:100%;border-radius:10px;cursor:zoom-in}.mini{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}.mini img{width:60px;height:60px;object-fit:cover;border-radius:6px;cursor:pointer}
table{width:100%;border-collapse:collapse}td{padding:5px 6px;border-top:1px solid var(--line);vertical-align:top}td.l{color:var(--muted);width:110px}
.ped{display:grid;grid-template-columns:1fr 1fr;gap:6px}.ped .it{min-height:52px;padding:6px 10px;font-size:13px}.ped .par{grid-column:span 2;margin-bottom:10px}.ped .par .it{font-size:15px}.vide{opacity:.4;cursor:default}
.lb{position:fixed;inset:0;background:rgba(0,0,0,.85);display:flex;align-items:center;justify-content:center;z-index:9}.lb img{max-width:94vw;max-height:92vh}
footer{text-align:center;color:var(--muted);font-size:12px;padding:24px}
</style></head><body><header><h1 onclick="location.hash=''">__TITRE__</h1><input id="q" placeholder="Rechercher un nom, un prénom…" autocomplete="off"></header>
<main id="m"></main><footer id="ft"></footer>
<script>const D=__DATA__;
const P={};D.personnes.forEach(p=>P[p.id]=p);const e=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const an=p=>{if(!p||p.cache)return'';const n=(p.ev||[]).find(x=>x[0]==='Naissance'||x[0]==='Baptême'),d=(p.ev||[]).find(x=>x[0]==='Décès'||x[0]==='Inhumation');const y=x=>x&&x[3]?x[3].slice(0,4):'';return(y(n)||(d?'?':''))+(d?' – '+y(d):(y(n)?' –':''))};
const nm=p=>p?(p.prenoms+' '+(p.nom||'').toUpperCase()).trim():'';
const carte=p=>p?`<div class="it ${p.sexe}" onclick="location.hash='p${p.id}'"><b>${e(nm(p))}</b><div class="d">${e(an(p))}</div></div>`:`<div class="it vide">—</div>`;
const enfants=id=>D.personnes.filter(x=>x.pere===id||x.mere===id).sort((a,b)=>((a.ev||[])[0]||[])[3]>((b.ev||[])[0]||[])[3]?1:-1);
function accueil(q){q=(q||'').toLowerCase();let l=D.personnes.filter(p=>!p.cache);if(q)l=l.filter(p=>(p.prenoms+' '+p.nom+' '+(p.usage||'')).toLowerCase().includes(q));
l.sort((a,b)=>(a.nom+a.prenoms).localeCompare(b.nom+b.prenoms,'fr'));
const noms={};D.personnes.forEach(p=>{if(p.nom&&!p.cache)noms[p.nom.toUpperCase()]=(noms[p.nom.toUpperCase()]||0)+1});
m.innerHTML=(q?'':`<p>${l.length} personnes. Clique sur un nom pour voir sa fiche et naviguer dans la famille.</p><div class="noms">${Object.entries(noms).sort((a,b)=>b[1]-a[1]).map(([n,c])=>`<a onclick="q.value='${e(n)}';accueil('${e(n)}')">${e(n)} (${c})</a>`).join('')}</div>`)
+(D.racine&&P[D.racine]&&!q?`<p>Point de départ : <a href="#p${D.racine}">${e(nm(P[D.racine]))}</a></p>`:'')+`<div class="grid">${l.slice(0,600).map(carte).join('')}</div>`}
function fiche(id){const p=P[id];if(!p)return accueil();if(p.cache){m.innerHTML='<p>Cette personne est masquée (personne vivante).</p>';return}
const pe=P[p.pere],me=P[p.mere],gp=x=>x?[P[x.pere],P[x.mere]]:[null,null];const[gpp,gpm]=gp(pe),[gmp,gmm]=gp(me);
const fr=D.personnes.filter(x=>x.id!==p.id&&((p.pere&&x.pere===p.pere)||(p.mere&&x.mere===p.mere)));
m.innerHTML=`<div class="fiche"><div>${p.ph?`<img class="ph" src="photos/${e(p.ph[0])}" onclick="lb(this.src)">${p.ph.length>1?`<div class="mini">${p.ph.slice(1).map(f=>`<img src="photos/m_${e(f)}" onclick="lb('photos/${e(f)}')">`).join('')}</div>`:''}`:''}
<div class="carte" style="margin-top:12px"><h3>Ascendance</h3><div class="ped">${carte(gpp)}${carte(gpm)}<div class="par">${carte(pe)}</div>${carte(gmp)}${carte(gmm)}<div class="par">${carte(me)}</div></div></div></div>
<div><h2>${e(nm(p))}</h2><div class="sous">${p.sosa?`<b>Sosa ${p.sosa.join(' et ')}</b> · `:''}${e([an(p),p.usage&&('nom d\'usage '+p.usage),p.surnom&&('dit '+p.surnom),p.autres].filter(Boolean).join(' · '))}</div>
${(p.ev||[]).length?`<div class="carte"><h3>Événements</h3><table>${p.ev.map(x=>`<tr><td class="l">${e(x[0])}</td><td>${e([x[1],x[2]&&('à '+x[2])].filter(Boolean).join(' '))}</td></tr>`).join('')}${(p.vies||[]).map(x=>`<tr><td class="l">${e(x[0])}</td><td>${e(x[1])}${x[2]||x[3]?` <span class="d">(${x[2]||'?'}${x[3]?'–'+x[3]:''})</span>`:''}${x[4]?' · '+e(x[4]):''}</td></tr>`).join('')}</table></div>`:''}
<div class="carte"><h3>Famille</h3><table>${pe||me?`<tr><td class="l">Parents</td><td>${[pe,me].filter(Boolean).map(x=>`<a href="#p${x.id}">${e(nm(x))}</a> <span class="d">${e(an(x))}</span>`).join('<br>')}</td></tr>`:''}
${(p.un||[]).map(u=>`<tr><td class="l">Union</td><td><a href="#p${u[0]}">${e(nm(P[u[0]]))}</a> <span class="d">${e(an(P[u[0]]))}</span>${u[1]||u[2]?`<br><span class="d">mariage ${e([u[1],u[2]&&('à '+u[2])].filter(Boolean).join(' '))}${u[3]?' · divorce '+e(u[3]):''}</span>`:''}</td></tr>`).join('')}
${enfants(p.id).length?`<tr><td class="l">Enfants</td><td>${enfants(p.id).map(x=>`<a href="#p${x.id}">${e(nm(x))}</a> <span class="d">${e(an(x))}</span>`).join('<br>')}</td></tr>`:''}
${fr.length?`<tr><td class="l">Frères et sœurs</td><td>${fr.map(x=>`<a href="#p${x.id}">${e(nm(x))}</a> <span class="d">${e(an(x))}</span>`).join('<br>')}</td></tr>`:''}</table></div>
${p.notes?`<div class="carte"><h3>Notes</h3><div style="white-space:pre-wrap">${e(p.notes)}</div></div>`:''}
${(p.src||[]).length?`<div class="carte"><h3>Sources</h3><table>${p.src.map(s=>`<tr><td class="l">${e(s[0])}</td><td>${s[3]?`<a href="${e(s[3])}" target="_blank" rel="noopener">${e(s[1]||'source')}</a>`:e(s[1])}${s[2]?' · '+e(s[2]):''}</td></tr>`).join('')}</table></div>`:''}</div></div>`;window.scrollTo(0,0)}
function lb(src){const d=document.createElement('div');d.className='lb';d.innerHTML=`<img src="${src}">`;d.onclick=()=>d.remove();document.body.appendChild(d)}
function route(){const h=location.hash.slice(1);if(h.startsWith('p'))fiche(+h.slice(1));else accueil(q.value)}
q.oninput=()=>{location.hash='';accueil(q.value)};window.onhashchange=route;ft.textContent=`Arbre publié le ${D.date} · réalisé avec Mon arbre généalogique`;route();
</script></body></html>"""
