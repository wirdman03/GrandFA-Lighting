"""Écrire le répertoire autonome sur stdout, sans importer le pupitre ni un pilote."""
from html import escape
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import interface_catalog as cat


def group(model):
    if model.status == cat.REVIEW:
        return "study"
    if model.status in (cat.CHAIN, cat.PAIRED):
        return "chain"
    return "ready"


def link(url, name):
    if not url.startswith("https://"):
        raise ValueError("Source non HTTPS")
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(name)} ↗</a>'


def item(m):
    tags = " ".join([m.title, m.aliases, m.output, m.status, m.kind, *m.routes, m.plugin])
    numbers = " ".join(f"#{i}" for i in m.refs)
    evidence = f'{m.status} · {m.output}' if m.output else m.status
    limits = f" · {m.span} U" if m.span else ""
    name = " / ".join(m.routes) or ("Émetteur PixLite" if m.upstream else "DMX existant" if m.status == cat.CHAIN else "En attente")
    docs = {m.source: "Fiche de référence"}
    for route in m.routes:
        if m.driver_for(route):
            docs.setdefault(m.driver_for(route), "Pilote " + (m.plugin if route == cat.OLA else route))
    links = " ".join(link(url, label) for url, label in docs.items())
    if m.status == cat.PAIRED:
        links += " " + " ".join(f'<button data-show="{k}">{escape(cat.BY_KEY[k].name)} →</button>' for k in m.upstream)
    if m.status == cat.CHAIN:
        links += ' <button data-show="ent-pro">Exemple de sortie DMX →</button>'
    if m.span > 16:
        slices = cat.sections(m.key, m.routes[0], "1", str(m.span))
        example = " · ".join(f"U{p.first}–{p.last}" for p in slices)
        info = f"<small>Exemple depuis U1 pour toute la plage du profil</small><p>{example}</p>"
    elif m.routes:
        info = "<p>" + "<br>".join(escape(cat.plan(m.key, r, "1", "1").summary()) for r in m.routes) + "</p>"
    else:
        info = ""
    return f"""<details id="{m.key}" data-group="{group(m)}" data-brand="{escape(m.brand)}" data-search="{escape(tags)}" data-refs="{numbers}" data-live="{int(m.status == cat.TESTED)}">
<summary><span><small>{escape(m.brand)}</small> <b>{escape(m.name)}</b></span><span>{escape(name)}{limits}</span><span>{escape(m.status)}</span></summary>
<div class="explain"><strong>{escape(evidence)}</strong><p>{escape(m.proof)} {escape(m.note)}</p>{info}
<nav>{links}</nav><small>{("Sélection de départ · "+numbers) if numbers else "Extension de gamme"}</small></div></details>"""


PAGE = r"""<!doctype html>
<html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>GrandFA · Boîtiers et contrôleurs</title>
<style>
*{box-sizing:border-box}html{color-scheme:dark;background:#0a101b;color:#eaf1ff;font:16px/1.5 system-ui,sans-serif}
body{max-width:1110px;margin:auto;padding:40px 27px 75px}header{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #384056;padding-bottom:14px}
header b{letter-spacing:-.04em;font-size:24px}header span,small,label{color:#acb9ce}em{font-style:normal;color:#ffcf50}
h1{font-weight:650;font-size:clamp(31px,5vw,49px);line-height:1.08;letter-spacing:-.045em;margin:.8em 0 .25em}p{margin:.45em 0 .8em;max-width:86ch}
.over{color:#c7d4e7;margin-bottom:1.4em}.slots{display:flex;gap:12px;flex-wrap:wrap;padding-bottom:1.2em}
.slots span{flex:1 0 170px;border-top:2px solid #576985;padding:9px 4px;font-size:14px;color:#d5deed}.slots span:nth-child(1){border-color:#61dfba}
.slots b{display:block;font-size:28px;line-height:1.2;color:white}
.filters{background:#101a2a;padding:12px 14px;border:1px solid #30405a;border-radius:12px;display:flex;align-items:end;flex-wrap:wrap;gap:10px}
label{display:flex;flex-direction:column;font-size:13px;gap:3px;flex:1 0 auto}label:first-child{flex:3 1 250px}
input,select,button{max-width:100%;border:1px solid #445778;border-radius:7px;font:inherit;font-size:15px;color:#f2f6ff;background:#18263c;height:42px;padding:6px 10px}
button{cursor:pointer}input:focus-visible,select:focus-visible,button:focus-visible,summary:focus-visible,a:focus-visible{outline:3px solid #ffcf50;outline-offset:2px}
#status{color:#a2badc;font-size:14px;margin:18px 0 8px}details{border-top:1px solid #303e52}details[open]{background:#101c2d;border-radius:7px}
summary{display:grid;grid-template-columns:1.5fr 1fr 1fr 18px;align-items:center;gap:10px;padding:13px;cursor:pointer}summary::-webkit-details-marker{display:none}
summary:hover,button:hover{background:#1a2a43}summary:after{content:"+";font-size:20px;color:#ffcf50}details[open] summary:after{content:"−"}
summary small{display:block;font-size:12px;letter-spacing:.06em;text-transform:uppercase}summary span:nth-child(2){color:#d1deef;font-size:14px}
summary span:nth-child(3){font-size:14px;color:#9fe2ff}[data-group=study] summary span:nth-child(3){color:#ffcf7d}
[data-group=chain] summary span:nth-child(3){color:#c6bfff}[data-live="1"] summary span:nth-child(3){color:#63e3bb}
.explain{padding:0 16px 16px;color:#cce0f6}.explain strong{color:#fafcff}nav{display:flex;flex-wrap:wrap;gap:20px;align-items:center;margin:12px 0}a{color:#91d8ff}
footer{border-top:1px solid #384056;margin-top:20px;color:#bdcbe0;padding-top:17px;font-size:14px}
@media(max-width:700px){body{padding:18px 14px}.slots span{flex-basis:120px;font-size:12px}header span{font-size:12px}summary{grid-template-columns:1fr 18px;gap:3px}
summary span{grid-column:1}summary:after{grid-column:2;grid-row:1/4}label,.filters button{width:100%;min-width:0}}
@media print{html,body,summary span,small,p{background:white!important;color:black!important}.filters,button{display:none}details{break-inside:avoid}summary{grid-template-columns:2fr 1fr 1fr 14px}}
</style>
<header><b>Grand<em>FA</em></b><span>0.1.0   /   SORTIES</span></header>
<h1>Boîtiers et contrôleurs</h1>
<p class="over">@TOTAL@ modèles de @BRANDS@ marques. Dans GrandFA, ouvre <b>Sorties locales → Boîtiers DMX…</b> pour préparer un réglage. Ici, déplie une fiche pour les détails et la source.</p>
<div class="slots"><span><b>@READY@</b>Sortie à préparer</span><span><b>@CHAIN@</b>Matériel en aval</span><span><b>@STUDY@</b>Sans liaison confirmée</span><span><b>@LIVE@</b>Essai matériel, inclus dans les sorties</span></div>
<p>Une fiche peut préparer un protocole sans essai matériel. OLA exige un logiciel externe. Le seul essai physique confirmé ici concerne le DMX USB Pro en direct sur Mac.</p>
<div class="filters">
<label>Rechercher<input id="query" type="search" placeholder="PixLite, ENTTEC, GN5, #42…" maxlength="120"></label>
<label>Marque<select id="brand"><option value="">Toutes les marques</option>@OPTIONS@</select></label>
<label>Prise en charge<select id="group"><option value="">Toutes les fiches</option><option value="ready">Sortie à préparer</option><option value="chain">Matériel en aval</option><option value="study">Sans liaison confirmée</option><option value="live">Testé sur Mac</option></select></label>
<label>Périmètre<select id="origin"><option value="">Catalogue entier</option><option value="start">Sélection de départ</option><option value="extra">Gamme étendue</option></select></label>
<button id="clear">Effacer</button></div>
<p id="status" role="status" aria-live="polite">@TOTAL@ modèles · les deux packs ENTTEC partagent les fiches de leur boîtier.</p>
<main>@CARDS@</main>
<footer><b>Pour les essais</b><p>Dans GrandFA, choisis un résultat et clique sur « Copier le retour ». Décris le pilote, le système, le modèle exact et ce que tu as observé. Retire les numéros de série, les adresses et les données privées avant partage.</p>
<p>Ce document fonctionne hors ligne. Seuls les liens de référence ouvrent un site externe à ta demande. Aucun matériel n’est recherché ou activé.</p></footer>
<script>
const $=id=>document.getElementById(id);
const cards=[...document.querySelectorAll('main details')];
const simple=s=>s.toLowerCase().normalize('NFKD').replaceAll('+','plus').replaceAll('œ','oe').replace(/[^a-z0-9]/g,'');
function match(d,q,b,g,o){
  if((b&&d.brand!==b)||(g==='live'?d.live!=='1':g&&g!==d.group))return false;
  if(o==='start'&&!d.refs||o==='extra'&&d.refs)return false;
  if(q.startsWith('#'))return d.refs.split(' ').includes(q);
  let terms=simple(d.search);
  return q.split(/\s+/).every(t=>terms.includes(simple(t)));
}
function filter(){
  const inputs=['query','brand','group','origin'].map(k=>$(k).value.trim());
  let visible=0,choices=0;
  for(const card of cards){
    card.hidden=!match(card.dataset,...inputs);
    if(!card.hidden){visible++;choices+=Number(card.dataset.group==='ready')}
  }
  $('status').textContent=visible+' modèle'+(visible>1?'s':'')+' · '+choices+' avec une sortie à préparer. Les deux packs ENTTEC partagent les fiches de leur boîtier.';
}
function clearAll(){for(const key of ['query','brand','group','origin'])$(key).value='';filter()}
for(const key of ['query','brand','group','origin'])$(key).addEventListener('input',filter);
$('clear').addEventListener('click',clearAll);
for(const button of document.querySelectorAll('[data-show]'))button.addEventListener('click',()=>{
  clearAll();const dest=$(button.dataset.show);dest.open=true;dest.querySelector('summary').focus();dest.scrollIntoView({block:'center'});
});
filter();
</script></html>
"""


def render():
    models = sorted(cat.MODELS, key=lambda m: (m.status != cat.TESTED, m.title.casefold()))
    output = (PAGE.replace("@TOTAL@", str(len(models))).replace("@BRANDS@", str(len(cat.BRANDS)))
              .replace("@LIVE@", str(sum(m.status == cat.TESTED for m in models)))
              .replace("@OPTIONS@", "".join(f"<option>{escape(b)}</option>" for b in cat.BRANDS)))
    for key in ("ready", "chain", "study"):
        output = output.replace("@"+key.upper()+"@", str(sum(group(m) == key for m in models)))
    return output.replace("@CARDS@", "\n".join(item(m) for m in models))


if __name__ == "__main__":
    sys.stdout.buffer.write(render().encode("utf-8"))
