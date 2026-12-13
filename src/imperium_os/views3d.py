"""Pages 3D d'IMPERIUM OS — globe impérial, hiérarchie, 150 règnes,
relief d'activité territoriale, salle du trône navigable, visite
guidée et visualisation des données (économie/maintenance/activité).

Transitions : sélection, étapes de visite et recentrage interpolent
la caméra (650 ms, easing) ; ``prefers-reduced-motion`` les rend
instantanées et coupe la rotation automatique. Budget de sommets
appliqué côté serveur et dans le moteur JS ; perte du contexte WebGL
= repli 2D/texte honnête.

Même contrat que views65 : corps de page HTML (layout par web.py),
échappement systématique via esc(), aucune ressource externe, français
avec vouvoiement, états honnêtes. Le rendu 3D est du WebGL/canvas
écrit à la main, inline (compatible avec la CSP existante :
nonce CSP par réponse V7, aucun eval, aucune source externe).

Données : produites par empire3d depuis les tables réelles, injectées
en JSON sûr (``safe_json`` : <, >, & et séparateurs U+2028/U+2029
échappés en \\uXXXX, bloc ``application/json`` jamais exécuté, lu par
``textContent`` puis ``JSON.parse``). Aucune donnée utilisateur n'est
interpolée dans le code JS lui-même, qui est statique.

Repli et accessibilité, sur chaque scène :
- WebGL indisponible ou échec d'initialisation : message honnête,
  dessin 2D de repli sur le même canvas, et liste texte complète
  (boutons de sélection + détails) toujours présente, JS ou non ;
- ``prefers-reduced-motion`` : aucune rotation automatique ;
- canvas focalisable (flèches, +/-, 0), panneau d'information
  ``aria-live``, étiquettes HTML superposées ;
- performance bornée : géométrie plafonnée (sphère 36×24 segments,
  points ≤ 150, étiquettes ≤ 24), DPR ≤ 2, boucle
  ``requestAnimationFrame`` suspendue hors écran (IntersectionObserver)
  et onglet caché (visibilitychange), bouton Pause.

En clair : l'Empire en trois dimensions, toujours doublé d'une liste texte complète et honnête.
"""
from __future__ import annotations

import json

from .hardening75 import safe_internal_href
from .views import esc

ROUTES_3D = (
    ("/3d", "Centre 3D", "Vos scènes impériales en trois dimensions."),
    ("/3d/globe", "Globe impérial 3D",
     "Départements, territoires et capitale à définir, en positions "
     "symboliques étiquetées."),
    ("/3d/hierarchie", "Hiérarchie impériale 3D",
     "Empereur, Grand Chancelier, 7874, six Gardiens, six départements."),
    ("/3d/regnes", "Les 150 règnes en 3D",
     "Hélice chronologique : faits validés en or, inconnus À VÉRIFIER "
     "en gris-bleu."),
    ("/3d/relief", "Carte territoriale en relief",
     "Indicateur d'activité réel (personnel, décisions, audit) — "
     "pas une géographie ; territoires en hauteur neutre."),
    ("/3d/visite", "Visite guidée de l'Empire",
     "Parcours scénarisé fondé sur les données réelles : règnes "
     "validés, départements à retrouver, capitale à définir."),
    ("/3d/donnees", "Données en 3D",
     "Économie et trésor, maintenance et criticité, activité d'audit "
     "par jour, en barres WebGL maison."),
    ("/3d/trone", "Salle du trône 3D",
     "Scène navigable étiquetée spectacle ; écrans aux compteurs réels."),
)


def safe_json(data) -> str:
    """JSON injectable sans risque dans un bloc application/json.

    Échappe <, >, & (donc toute fermeture ``</script>`` ou ouverture de
    commentaire) et les séparateurs de ligne U+2028/U+2029. Le résultat
    reste du JSON valide, relu par JSON.parse côté navigateur.
    """
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False)
    return (text.replace("&", "\\u0026").replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def _alerts(notice="", error=""):
    html = ""
    if error:
        html += f'<div class="alert err" role="alert">{esc(error)}</div>'
    if notice:
        html += f'<div class="alert ok" role="status">{esc(notice)}</div>'
    return html


def _head(kicker, title, sub, notice="", error=""):
    return (f'<div class="kicker">{esc(kicker)}</div><h1>{esc(title)}</h1>'
            f'<p class="sub">{esc(sub)}</p>' + _alerts(notice, error))


_CSS3D = """
<style nonce="__IMPERIUM_CSP_NONCE__">
.v3d-wrap{position:relative;border:1px solid var(--border,#3a3325);
 border-radius:14px;overflow:hidden;background:#070a14}
.v3d-wrap canvas{display:block;width:100%;aspect-ratio:16/10;max-height:70vh;
 touch-action:none;cursor:grab}
.v3d-wrap canvas:active{cursor:grabbing}
.v3d-wrap canvas:focus-visible{outline:3px solid var(--gold2,#e8c766);
 outline-offset:-3px}
.v3d-labels{position:absolute;inset:0;pointer-events:none;overflow:hidden}
.v3d-label{position:absolute;left:0;top:0;will-change:transform;
 white-space:nowrap;
 font-size:.72rem;color:#f3e5bb;background:rgba(7,10,20,.72);
 padding:.08rem .4rem;border-radius:999px;border:1px solid rgba(212,175,55,.45)}
.v3d-controls{display:flex;flex-wrap:wrap;gap:.5rem;margin:.6rem 0}
.v3d-controls button{min-height:2.4rem}
.v3d-panel{border-left:4px solid var(--gold,#d4af37)}
.v3d-list{list-style:none;padding:0;display:grid;gap:.5rem}
.v3d-list li{border:1px solid var(--border,#3a3325);border-radius:10px;
 padding:.6rem .8rem}
.v3d-list button{font-weight:600;text-align:left}
.v3d-status{font-size:.8rem;letter-spacing:.04em;text-transform:uppercase;
 color:var(--muted,#b8ad8f)}
.v3d-fallback{padding:.8rem 1rem;color:#f3e5bb;background:rgba(60,44,8,.55)}
.v3d{animation:v3d-enter .45s ease-out}
@keyframes v3d-enter{from{opacity:0;transform:translateY(10px)}
 to{opacity:1;transform:none}}
.v3d-tour-progress{font-weight:600}
.v3d-perf{font-size:.82rem;color:var(--muted,#b8ad8f)}
.v3d-tooltip{position:absolute;left:0;top:0;pointer-events:none;z-index:3;
 max-width:16rem;color:#f3e5bb;background:rgba(7,10,20,.92);
 border:1px solid rgba(212,175,55,.65);border-radius:8px;
 padding:.3rem .55rem;font-size:.8rem;will-change:transform}
.v3d-runtime{font-size:.82rem;color:var(--muted,#b8ad8f)}
@media (prefers-reduced-motion: reduce){
 .v3d,.v3d-wrap *,.v3d-controls *{animation:none!important;
  transition:none!important}}
</style>
"""


def _perf_line(data):
    """Mesure serveur affichée honnêtement (temps + budget sommets)."""
    perf = (data or {}).get("perf") or {}
    if not perf:
        return ""
    return ('<p class="v3d-perf">Performance mesurée côté serveur : '
            f'données générées en {esc(perf.get("generation_ms", "?"))} ms '
            f'(budget {esc(perf.get("generation_budget_ms", "?"))} ms), '
            f'environ {esc(perf.get("estimated_vertices", "?"))} sommets '
            f'estimés sur un budget de {esc(perf.get("vertex_budget", "?"))}. '
            'Sans WebGL : repli 2D et liste texte complète.</p>')


def _scene(scene, data, items, aria_label, hint, throne_controls=False,
           extra_controls=""):
    """Section scène commune : canvas + repli + panneau + liste texte.

    ``items`` : dicts {id, label, detail, status?} — la liste texte
    équivalente, complète même sans JavaScript ni WebGL.
    """
    def _item_link(item):
        # Liste blanche de forme : l'échappement seul ne neutralise
        # pas javascript:/data:// (voir hardening75).
        href = safe_internal_href(item.get("href", ""))
        if not href:
            return ""
        label = ("Ouvrir cette vue 3D" if href.startswith("/3d")
                 else "Ouvrir la fiche correspondante")
        return f'<p><a href="{esc(href)}">{label}</a></p>'
    buttons = "".join(
        '<li><button type="button" data-v3d-select="' + esc(item["id"])
        + '">' + esc(item["label"]) + "</button>"
        + (f' <span class="v3d-status">{esc(item["status"])}</span>'
           if item.get("status") else "")
        + f'<p>{esc(item.get("detail", ""))}</p>'
        + _item_link(item)
        + '</li>'
        for item in items)
    if throne_controls:
        controls = (
            '<button type="button" data-v3d-move="avant">Avancer</button>'
            '<button type="button" data-v3d-move="arriere">Reculer</button>'
            '<button type="button" data-v3d-move="gauche">Gauche</button>'
            '<button type="button" data-v3d-move="droite">Droite</button>'
            '<button type="button" data-v3d-reset>Recentrer la vue</button>')
    else:
        controls = (
            '<button type="button" data-v3d-pause aria-pressed="false">'
            'Mettre la rotation en pause</button>'
            '<button type="button" data-v3d-reset>Recentrer la vue</button>')
    return (
        _CSS3D
        + f'<section class="v3d" data-v3d-scene="{esc(scene)}" '
          'data-v3d-transition="camera">'
        + f'<div class="v3d-controls" role="group" '
          f'aria-label="Commandes de la scène 3D">{controls}'
          f'{extra_controls}</div>'
        + '<div class="v3d-wrap">'
        + f'<canvas data-v3d-canvas tabindex="0" role="img" '
          f'aria-label="{esc(aria_label)}"></canvas>'
        + '<div class="v3d-labels" data-v3d-labels aria-hidden="true"></div>'
        + '<div class="v3d-tooltip" data-v3d-tooltip role="tooltip" '
          'aria-hidden="true" hidden></div>'
        + '<div class="v3d-fallback" data-v3d-fallback role="status" hidden>'
          'WebGL n\'est pas disponible dans votre navigateur : vous voyez '
          'un repli 2D simplifié, et la liste texte complète ci-dessous '
          'contient exactement les mêmes informations.</div>'
        + '</div>'
        + f'<p class="muted">{esc(hint)} Sélection au clavier, canvas '
          'focalisé : [ et ] (ou Page préc./suiv.) pour passer d\'un '
          'élément à l\'autre, Début/Fin pour le premier/dernier, '
          'Entrée pour l\'élément le plus proche du centre, Échap pour '
          'effacer la sélection.</p>'
        + '<p class="v3d-runtime" data-v3d-runtime aria-hidden="true"></p>'
        + _perf_line(data)
        + '<article class="card v3d-panel" data-v3d-panel aria-live="polite">'
          '<h2 data-v3d-panel-title>Sélectionnez un élément</h2>'
          '<p class="v3d-status" data-v3d-panel-status></p>'
          '<p data-v3d-panel-detail>Cliquez un marqueur dans la scène, ou '
          'choisissez dans la liste texte ci-dessous : le détail '
          's\'affichera ici, Votre Majesté.</p>'
          '<p><a data-v3d-panel-link href="/3d" hidden>'
          'Ouvrir la fiche correspondante</a></p></article>'
        + '<h2>Équivalent texte de la scène</h2>'
        + f'<ul class="v3d-list">{buttons}</ul>'
        + '<noscript><p class="alert err" role="note">JavaScript est '
          'désactivé : la scène 3D ne peut pas s\'afficher, mais la liste '
          'texte ci-dessus contient toutes les informations.</p></noscript>'
        + f'<script nonce="__IMPERIUM_CSP_NONCE__" type="application/json" data-v3d-data>'
          f'{safe_json(data)}</script>'
        + _JS3D
        + '</section>')


def hub_page(user, csrf, summary, notice="", error=""):
    """Page d'accueil 3D : cartes vers chaque scène, compteurs réels."""
    cards = "".join(
        f'<article class="card"><h2><a href="{esc(path)}">{esc(label)}</a>'
        f'</h2><p>{esc(detail)}</p></article>'
        for path, label, detail in ROUTES_3D[1:])
    chancellor = ("vacant" if summary.get("chancellor_vacant")
                  else "occupé")
    return (
        _head("Scènes 3D impériales", "Centre 3D",
              "De la 3D, Votre Majesté — WebGL maison, aucune ressource "
              "externe, données réelles ou étiquetées symboliques.",
              notice, error)
        + f'<p class="muted">{esc(summary.get("departments", 0))} '
          f'département(s), {esc(summary.get("territories", 0))} '
          f'territoire(s), {esc(summary.get("reigns_documented", 0))} '
          f'fiche(s) de règne dont '
          f'{esc(summary.get("reigns_validated", 0))} validée(s) ; poste '
          f'de Grand Chancelier {esc(chancellor)}. Chaque scène offre un '
          'repli 2D et un équivalent texte complet si WebGL est '
          'indisponible.</p>'
        + f'<div class="grid">{cards}</div>')


def globe_page(user, csrf, data, notice="", error=""):
    """Globe impérial 3D : départements et territoires en marqueurs."""
    items = [{
        "id": m["id"], "label": m["label"], "status": m.get("status", ""),
        "href": m.get("href", ""),
        "detail": (m.get("detail", "")
                   + (f' Directeur : {m["director"]}.'
                      if m.get("director") else "")
                   + (f' Gouverneur : {m["governor"]}.'
                      if m.get("governor") else "")
                   + (f' Alerte : {m["alert"]}'
                      if m.get("alert") else "")
                   + " Position symbolique sur le globe."),
    } for m in data.get("markers", [])]
    truncated = data.get("truncated", 0)
    extra = (f' {truncated} marqueur(s) supplémentaire(s) non affiché(s) '
             'pour borner la géométrie.' if truncated else "")
    return (
        _head("Globe impérial 3D", "Le globe de l'Empire",
              "Faites glisser pour tourner, molette ou pincement pour "
              "zoomer, cliquez un marqueur pour son détail. "
              + data.get("note", "") + extra, notice, error)
        + _scene(
            "globe", data, items,
            "Globe 3D symbolique de l'Empire : capitale à définir, "
            "départements et territoires en marqueurs cliquables. "
            "Équivalent texte complet ci-dessous.",
            "Clavier, canvas focalisé : flèches pour tourner, + et − "
            "pour zoomer, 0 pour recentrer. Rotation automatique "
            "désactivée si votre système demande moins d'animations."))


def hierarchy_page(user, csrf, data, notice="", error=""):
    """Hiérarchie impériale en graphe 3D, du sommet aux départements."""
    items = [{"id": n["id"], "label": n["label"],
              "status": n.get("status", ""), "detail": n.get("detail", ""),
              "href": n.get("href", "")}
             for n in data.get("nodes", [])]
    vacant = data.get("chancellor_vacant")
    return (
        _head("Hiérarchie impériale 3D", "La chaîne de commandement",
              "Empereur au sommet ; le Grand Chancelier ("
              + ("poste vacant" if vacant else "en fonction")
              + ") coordonne les six départements, 7874 dirige les six "
              "Gardiens. Faites glisser pour orbiter, cliquez un nœud.",
              notice, error)
        + _scene(
            "hierarchie", data, items,
            "Graphe 3D de la hiérarchie impériale : Empereur, Grand "
            "Chancelier, Ordinateur Impérial 7874, six Gardiens et six "
            "départements. Équivalent texte complet ci-dessous.",
            "Clavier, canvas focalisé : flèches pour orbiter, + et − "
            "pour zoomer, 0 pour recentrer."))


def reigns_page(user, csrf, data, notice="", error=""):
    """Les 150 règnes en hélice 3D, validés en or, inconnus en gris-bleu."""
    counts = data.get("counts", {})
    items = [{
        "id": p["id"],
        "label": f'{p["number"]}e règne — {p["label"]}',
        "status": p["status"], "detail": p.get("detail", ""),
        "href": p.get("href", ""),
    } for p in data.get("points", [])]
    return (
        _head("Les 150 règnes en 3D", "L'hélice des règnes",
              "Du fondateur, en bas, à Votre Majesté au sommet. Faits "
              "VALIDÉ en or et plus grands ; règnes À VÉRIFIER en "
              "gris-bleu, visuellement distincts. "
              f'{counts.get("VALIDÉ", 0)} règne(s) validé(s), '
              f'{counts.get("À VÉRIFIER", 0)} à vérifier, sur 150. '
              "Cliquez un point pour le détail.", notice, error)
        + _scene(
            "regnes", data, items,
            "Hélice 3D des 150 règnes impériaux : points dorés pour "
            "les faits validés, gris-bleu pour les règnes à vérifier. "
            "Équivalent texte complet ci-dessous.",
            "Clavier, canvas focalisé : flèches pour orbiter, + et − "
            "pour zoomer, 0 pour recentrer. La liste texte ci-dessous "
            "donne les 150 règnes dans l'ordre."))


def relief_page(user, csrf, data, notice="", error=""):
    """Relief d'activité réelle et territoires symboliques à hauteur neutre."""
    items = []
    for b in data.get("bars", []):
        if b.get("group") == "territoire":
            detail = (f'{b.get("kind", "")} — {b.get("governor", "")}. '
                      + (b.get("detail", "") + " " if b.get("detail") else "")
                      + (f'Alerte : {b["alert"]}' if b.get("alert")
                         else "Aucune alerte enregistrée.")
                      + " Hauteur neutre : aucun indicateur rattaché.")
        else:
            detail = (f'{b.get("kind", "")} — valeur réelle : '
                      f'{b.get("value")}. {b.get("detail", "")}')
        items.append({"id": b["id"], "label": b["label"],
                      "status": b.get("status", ""), "detail": detail,
                      "href": b.get("href", "")})
    activity = data.get("activity", {})
    if data.get("sufficient"):
        intro = ("Territoires réels en prismes symboliques, activité "
                 "réelle du site en prismes d'indicateur. ")
    else:
        intro = ("Données encore insuffisantes pour les territoires, "
                 "honnêteté : seul l'emplacement « Capitale — à définir » "
                 "est enregistré ; l'indicateur d'activité ci-dessous "
                 "reste, lui, fondé sur les compteurs réels du site. ")
    intro += (data.get("activity_label", "") + " "
              + data.get("height_note", ""))
    if activity.get("personnel_actif") is not None:
        intro += (f' Personnel actif total : '
                  f'{activity["personnel_actif"]}.')
    if activity.get("audit_30j") is None:
        intro += (" Activité d'audit non affichée : permission "
                  "audit.view requise.")
    truncated = data.get("truncated", 0)
    if truncated:
        intro += (f" {truncated} prisme(s) supplémentaire(s) non "
                  "affiché(s) pour borner la géométrie.")
    return (
        _head("Carte territoriale en relief",
              "Les territoires et l'activité en relief",
              intro + " " + data.get("note", ""), notice, error)
        + _scene(
            "relief", data, items,
            "Relief 3D : territoires symboliques à hauteur neutre et "
            "indicateur d'activité réelle des départements, des "
            "décisions et de l'audit. Pas une géographie. Équivalent "
            "texte complet ci-dessous.",
            "Clavier, canvas focalisé : flèches pour orbiter, + et − "
            "pour zoomer, 0 pour recentrer. Rouge : alerte réelle ; "
            "or : capitale ou trésor ; vert : activité présente ; "
            "gris : à retrouver ou à vérifier ; bleu : territoire ou "
            "compteur sans alerte. La sélection déplace la caméra en "
            "transition douce, instantanée si animations réduites."))


def tour_page(user, csrf, data, notice="", error=""):
    """Visite guidée en étapes, sans avancement automatique imposé."""
    steps = data.get("steps", [])
    items = [{
        "id": step["id"],
        "label": f'Étape {step.get("order", "?")} — {step["title"]}',
        "status": step.get("status", ""), "detail": step.get("body", ""),
        "href": step.get("href", ""),
    } for step in steps]
    controls = (
        '<button type="button" data-v3d-tour-prev>Étape précédente</button>'
        '<button type="button" data-v3d-tour-next>Étape suivante</button>'
        f'<span class="v3d-tour-progress" data-v3d-tour-progress '
        f'aria-live="polite">Étape 1 sur {len(steps)}</span>')
    return (
        _head("Visite guidée de l'Empire", "La visite guidée",
              "Parcours scénarisé des vues 3D, fondé uniquement sur les "
              "données réelles : règnes validés cités, départements "
              "« à retrouver », capitale « à définir ». Avancez à votre "
              "rythme avec les boutons ou la liste ; chaque étape "
              "déplace la caméra et propose la vue 3D correspondante. "
              + data.get("note", ""), notice, error)
        + _scene(
            "visite", data, items,
            "Visite guidée 3D de l'Empire en étapes cliquables, de la "
            "capitale à définir à la salle du trône. Équivalent texte "
            "complet ci-dessous.",
            "Aucun avancement automatique : vous gardez la main, "
            "Votre Majesté. Transition de caméra douce entre étapes, "
            "instantanée si votre système demande moins d'animations.",
            extra_controls=controls))


def data_page(user, csrf, data, notice="", error=""):
    """Données réelles en barres 3D : économie, maintenance, activité."""
    sections = data.get("sections", {})
    items = [{
        "id": b["id"], "label": b["label"], "status": b.get("status", ""),
        "detail": (f'{b.get("kind", "")} — valeur réelle : '
                   f'{b.get("value")}. {b.get("detail", "")}'),
        "href": b.get("href", ""),
    } for b in data.get("bars", [])]
    notes = []
    economy = sections.get("economie", {})
    if economy.get("empty"):
        notes.append("Économie : aucun compte enregistré, aucune barre "
                     "inventée.")
    else:
        notes.append(f'Économie : {economy.get("count", 0)} compte(s), '
                     f'total affiché {economy.get("total")} (soldes '
                     "réels, négatifs sous le plan).")
    maintenance = sections.get("maintenance", {})
    if not maintenance.get("available"):
        notes.append("Maintenance non affichée : permission "
                     "maintenance.view requise.")
    elif maintenance.get("empty"):
        notes.append("Maintenance : aucun équipement enregistré, état "
                     "vide honnête.")
    else:
        notes.append(f'Maintenance : {maintenance.get("count", 0)} '
                     f'équipement(s), hauteur = criticité réelle, '
                     f'{maintenance.get("en_panne", 0)} en panne.')
    activity = sections.get("activite", {})
    if not activity.get("available"):
        notes.append("Activité d'audit non affichée : permission "
                     "audit.view requise.")
    else:
        notes.append(f'Activité : {activity.get("total", 0)} '
                     "événement(s) d'audit sur 30 jours, jour par jour "
                     "(zéros réels inclus).")
    truncated = data.get("truncated", 0)
    if truncated:
        notes.append(f"{truncated} barre(s) non affichée(s) pour borner "
                     "la géométrie.")
    return (
        _head("Données en 3D", "Économie, maintenance, activité",
              " ".join(notes) + " " + data.get("note", ""), notice, error)
        + _scene(
            "donnees", data, items,
            "Barres 3D des données réelles : soldes économie et trésor, "
            "criticité des équipements de maintenance, événements "
            "d'audit par jour. Équivalent texte complet ci-dessous.",
            "Rangée arrière : économie ; rangée centrale : maintenance ; "
            "rangée avant : activité d'audit. Cliquez une barre pour sa "
            "valeur brute réelle ; la caméra transite en douceur, "
            "instantanément si animations réduites."))


def throne_page(user, csrf, data, notice="", error=""):
    """Salle du trône navigable, décor symbolique et écrans réels."""
    items = [{"id": s["id"], "label": s["label"], "status": "Écran réel",
              "detail": s.get("detail", ""), "href": s.get("href", "")}
             for s in data.get("screens", [])]
    items.append({
        "id": "trone", "label": "Trône impérial (symbolique)",
        "status": "Spectacle",
        "detail": "Le trône, les piliers et le sol sont un décor "
                  "symbolique : aucune donnée fictive. Seuls les écrans "
                  "affichent des compteurs réels."})
    return (
        _head("Salle du trône 3D", "La salle du trône",
              "Déplacez-vous au clavier (ZQSD ou flèches, canvas "
              "focalisé) ou avec les boutons ; faites glisser pour "
              "regarder autour de vous ; cliquez un écran pour son "
              "compteur réel. " + data.get("note", ""), notice, error)
        + _scene(
            "trone", data, items,
            "Salle du trône 3D navigable, décor symbolique : piliers, "
            "trône et écrans aux compteurs réels. Équivalent texte "
            "complet ci-dessous.",
            "Déplacement borné à la salle. Cliquez un écran lumineux "
            "pour afficher son compteur réel dans le panneau.",
            throne_controls=True))

# Moteur 3D maison, statique : aucune donnée interpolée (les données
# arrivent par le bloc JSON voisin). WebGL1, shaders minimaux, matrices
# écrites à la main et réutilisées (aucune allocation par frame dans
# le chemin chaud : matrices, tampons points et emplacements
# d'attributs mis en cache). Qualité adaptative selon le temps de
# frame mesuré (DPR puis étiquettes), culling des étiquettes hors
# champ et au dos du globe, boucle annulée hors écran / onglet caché,
# sélection clavier et infobulles. Bornes : sphère 36x24, points
# <= 256, étiquettes <= 24, DPR <= 2.
_JS3D = r"""
<script nonce="__IMPERIUM_CSP_NONCE__">
(function () {
  "use strict";
  var section = document.querySelector("[data-v3d-scene]");
  if (!section) { return; }
  var scene = section.getAttribute("data-v3d-scene");
  var canvas = section.querySelector("[data-v3d-canvas]");
  var labelsBox = section.querySelector("[data-v3d-labels]");
  var fallback = section.querySelector("[data-v3d-fallback]");
  var panelTitle = section.querySelector("[data-v3d-panel-title]");
  var panelStatus = section.querySelector("[data-v3d-panel-status]");
  var panelDetail = section.querySelector("[data-v3d-panel-detail]");
  var panelLink = section.querySelector("[data-v3d-panel-link]");
  var tooltip = section.querySelector("[data-v3d-tooltip]");
  var runtimeLine = section.querySelector("[data-v3d-runtime]");
  var data = {};
  try {
    data = JSON.parse(section.querySelector("[data-v3d-data]").textContent);
  } catch (e) { data = {}; }
  var motionQuery = window.matchMedia ?
    window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  var reduced = !!(motionQuery && motionQuery.matches);

  var GOLD = [0.83, 0.69, 0.22], PALE = [0.95, 0.90, 0.74];
  var BLUE = [0.35, 0.55, 0.85], GREY = [0.45, 0.50, 0.60];
  var RED = [0.85, 0.30, 0.25], GREEN = [0.35, 0.75, 0.45];
  var DARK = [0.10, 0.13, 0.22];

  // ---- construction de la scène : lignes, triangles, points cliquables
  var lines = [], tris = [], points = [], labelDefs = [];
  function line(a, b, c) { lines.push(a[0],a[1],a[2],c[0],c[1],c[2],
                                        b[0],b[1],b[2],c[0],c[1],c[2]); }
  function tri(a, b, c, col) {
    tris.push(a[0],a[1],a[2],col[0],col[1],col[2],
              b[0],b[1],b[2],col[0],col[1],col[2],
              c[0],c[1],c[2],col[0],col[1],col[2]);
  }
  function shade(col, f) { return [col[0]*f, col[1]*f, col[2]*f]; }
  function box(cx, cy, cz, w, h, d, col) {
    var x0=cx-w/2, x1=cx+w/2, y0=cy, y1=cy+h, z0=cz-d/2, z1=cz+d/2;
    var v = [[x0,y0,z0],[x1,y0,z0],[x1,y0,z1],[x0,y0,z1],
             [x0,y1,z0],[x1,y1,z0],[x1,y1,z1],[x0,y1,z1]];
    var faces = [[4,5,6,7,1.0],[0,1,5,4,0.55],[1,2,6,5,0.7],
                 [2,3,7,6,0.45],[3,0,4,7,0.62]];
    faces.forEach(function (f) {
      var c = shade(col, f[4]);
      tri(v[f[0]], v[f[1]], v[f[2]], c); tri(v[f[0]], v[f[2]], v[f[3]], c);
    });
    [[4,5],[5,6],[6,7],[7,4],[0,4],[1,5],[2,6],[3,7]].forEach(function (e) {
      line(v[e[0]], v[e[1]], shade(col, 1.25));
    });
    return [cx, y1, cz];
  }
  function safeHref(href) {
    return (typeof href === "string" && /^\/[A-Za-z0-9][A-Za-z0-9/_.-]*$/
      .test(href)) ? href : "";
  }
  function addPoint(id, label, detail, status, pos, col, size, always,
                    href) {
    points.push({id: id, label: label, detail: detail, status: status,
                 x: pos[0], y: pos[1], z: pos[2], col: col, size: size,
                 href: safeHref(href)});
    if (always && labelDefs.length < 24) {
      labelDefs.push({id: id, text: label, x: pos[0], y: pos[1], z: pos[2]});
    }
  }

  if (scene === "globe") {
    var SEG = 36, RINGS = 12, MER = 18, i, j, a, b;
    for (i = 1; i < RINGS; i++) {
      var lat = -Math.PI/2 + Math.PI * i / RINGS;
      for (j = 0; j < SEG; j++) {
        a = j / SEG * Math.PI * 2; b = (j + 1) / SEG * Math.PI * 2;
        line([Math.cos(lat)*Math.cos(a), Math.sin(lat),
              Math.cos(lat)*Math.sin(a)],
             [Math.cos(lat)*Math.cos(b), Math.sin(lat),
              Math.cos(lat)*Math.sin(b)],
             i === RINGS/2 ? GOLD : shade(BLUE, 0.8));
      }
    }
    for (i = 0; i < MER; i++) {
      var lon = i / MER * Math.PI * 2;
      for (j = 0; j < 24; j++) {
        a = -Math.PI/2 + Math.PI * j / 24;
        b = -Math.PI/2 + Math.PI * (j + 1) / 24;
        line([Math.cos(a)*Math.cos(lon), Math.sin(a),
              Math.cos(a)*Math.sin(lon)],
             [Math.cos(b)*Math.cos(lon), Math.sin(b),
              Math.cos(b)*Math.sin(lon)], shade(BLUE, 0.55));
      }
    }
    (data.markers || []).forEach(function (m) {
      var col = m.kind === "capitale" ? GOLD :
                (m.alert ? RED : (m.kind === "departement" ? GREEN : BLUE));
      addPoint(m.id, m.label,
        m.detail + (m.director ? " Directeur : " + m.director + "." : "") +
        (m.governor ? " Gouverneur : " + m.governor + "." : "") +
        (m.alert ? " Alerte : " + m.alert : "") +
        " Position symbolique (lat. " + m.lat + ", lon. " + m.lon + ").",
        m.status, [m.x, m.y, m.z], col,
        m.kind === "capitale" ? 3.4 : 2.2, m.kind !== "territoire", m.href);
    });
  } else if (scene === "hierarchie") {
    var byId = {};
    (data.nodes || []).forEach(function (n) { byId[n.id] = n; });
    (data.edges || []).forEach(function (e) {
      var n1 = byId[e.from], n2 = byId[e.to];
      if (n1 && n2) {
        line([n1.x, n1.y, n1.z], [n2.x, n2.y, n2.z],
             e.kind === "cooperation" ? RED :
             (e.kind === "autorite" ? GOLD : shade(BLUE, 0.9)));
      }
    });
    (data.nodes || []).forEach(function (n) {
      var col = n.kind === "empereur" ? GOLD :
                n.kind === "ordinateur" ? GREEN :
                n.kind === "chancelier" ? (n.vacant ? GREY : PALE) :
                n.kind === "gardien" ? BLUE : shade(GOLD, 0.75);
      addPoint(n.id, n.label, n.detail, n.status || n.kind,
               [n.x, n.y, n.z], col, n.size || 1.8, true, n.href);
    });
  } else if (scene === "regnes") {
    var prev = null;
    (data.points || []).forEach(function (p) {
      if (prev) { line(prev, [p.x, p.y, p.z], shade(BLUE, 0.5)); }
      prev = [p.x, p.y, p.z];
      var col = p.current ? PALE : p.validated ? GOLD :
                p.status === "À VÉRIFIER" ? GREY : BLUE;
      addPoint(p.id, p.number + "e règne — " + p.label, p.detail,
               p.status, [p.x, p.y, p.z], col,
               p.current ? 3.6 : (p.size || 1.4),
               p.validated || p.current, p.href);
    });
  } else if (scene === "relief" || scene === "donnees") {
    var bars = (data.bars || []).slice(0, 96);
    var barColors = {alert: RED, negative: RED, capital: GOLD,
      territory: BLUE, active: GREEN, unknown: GREY, idle: shade(BLUE, 0.55)};
    var extent = 1;
    bars.forEach(function (bar) {
      extent = Math.max(extent, Math.abs(bar.x), Math.abs(bar.z));
    });
    var e = extent + 1;
    line([-e,0,-e],[e,0,-e],shade(BLUE,0.6)); line([e,0,-e],[e,0,e],shade(BLUE,0.6));
    line([e,0,e],[-e,0,e],shade(BLUE,0.6)); line([-e,0,e],[-e,0,-e],shade(BLUE,0.6));
    // Plan de référence (soldes négatifs sous le plan).
    line([-e,0,0],[e,0,0], shade(PALE, 0.5));
    bars.forEach(function (bar) {
      var col = barColors[bar.color_key] ||
        (bar.alerting ? RED : BLUE);
      var baseY = bar.y || 0;
      var top = box(bar.x, baseY, bar.z,
                    scene === "donnees" ? 0.55 : 0.85,
                    bar.height, scene === "donnees" ? 0.55 : 0.85, col);
      var detail = bar.kind + ". " + (bar.detail || "");
      if (bar.value !== null && bar.value !== undefined) {
        detail += " Valeur réelle : " + bar.value + ".";
      }
      if (bar.group === "territoire") {
        detail += " Hauteur neutre, position symbolique : indicateur" +
          " d'activité, pas une géographie.";
      }
      addPoint(bar.id, bar.label, detail, bar.status,
               [top[0], baseY < 0 ? baseY : top[1], top[2]],
               PALE, 1.6, bars.length <= 24, bar.href);
    });
  } else if (scene === "visite") {
    var steps = (data.steps || []).slice(0, 12), prevStep = null;
    steps.forEach(function (step, idx) {
      if (prevStep) {
        line(prevStep, [step.x, step.y, step.z], shade(GOLD, 0.7));
      }
      prevStep = [step.x, step.y, step.z];
      box(step.x, step.y - 0.55, step.z, 0.5, 0.55, 0.5,
          idx === steps.length - 1 ? GOLD : shade(BLUE, 0.8));
      addPoint(step.id, "Étape " + step.order + " — " + step.title,
               step.body, step.status, [step.x, step.y, step.z],
               idx === 0 ? PALE : GOLD, 2.6, true, step.href);
    });
  } else if (scene === "trone") {
    var gx, gz;
    for (gx = -5; gx <= 5; gx++) {
      line([gx,-1.6,-6],[gx,-1.6,8], shade(GOLD, gx === 0 ? 0.9 : 0.35));
    }
    for (gz = -6; gz <= 8; gz++) {
      line([-5,-1.6,gz],[5,-1.6,gz], shade(BLUE, 0.4));
    }
    [-4.2, 4.2].forEach(function (px) {
      [-4, -1, 2, 5].forEach(function (pz) {
        box(px, -1.6, pz, 0.7, 4.6, 0.7, shade(PALE, 0.55));
        box(px, 3.0, pz, 1.0, 0.35, 1.0, GOLD);
      });
    });
    box(0, -1.6, -5.2, 3.4, 0.5, 1.8, shade(GOLD, 0.6));   // estrade
    box(0, -1.1, -5.5, 1.3, 0.9, 0.9, shade(RED, 0.7));    // assise
    box(0, -0.2, -5.95, 1.3, 2.6, 0.35, shade(GOLD, 0.85)); // dossier
    box(0, 2.4, -5.95, 1.7, 0.4, 0.45, GOLD);              // couronne
    addPoint("trone", "Trône impérial (symbolique)",
      "Décor symbolique : aucune donnée fictive. Seuls les écrans " +
      "affichent des compteurs réels.", "Spectacle", [0, 0.6, -5.5],
      GOLD, 2.0, true, "/throne");
    var screens = data.screens || [];
    var spots = [[-4.75, 0.8, -2.5, 0], [4.75, 0.8, -2.5, 0],
                 [-4.75, 0.8, 0.5, 0], [4.75, 0.8, 0.5, 0],
                 [0, 1.6, -6.4, 1]];
    screens.slice(0, 5).forEach(function (s, idx) {
      var sp = spots[idx];
      if (sp[3]) { box(sp[0], sp[1] - 0.8, sp[2], 3.2, 1.6, 0.15, GREEN); }
      else { box(sp[0], sp[1] - 0.8, sp[2], 0.15, 1.6, 2.2, GREEN); }
      addPoint(s.id, s.label, s.detail, "Écran réel",
               [sp[0], sp[1], sp[2]], PALE, 2.0, true, s.href);
    });
  }

  // ---- budget de sommets : dégradation gracieuse par troncature
  var MAX_VERTICES = 8192;
  if (tris.length / 6 > MAX_VERTICES) {
    tris = tris.slice(0, MAX_VERTICES * 6);
  }
  if (lines.length / 6 + tris.length / 6 > MAX_VERTICES) {
    lines = lines.slice(0, Math.max(0, MAX_VERTICES - tris.length / 6) * 6);
  }
  if (points.length > 256) { points = points.slice(0, 256); }

  // ---- état caméra
  var throne = scene === "trone";
  var rotX = (scene === "relief" || scene === "donnees") ? 0.65 : 0.25;
  var rotY = 0.6;
  var dist = scene === "regnes" ? 6.4 :
             (scene === "relief" || scene === "donnees") ? 8.2 : 4.6;
  var cam = {x: 0, y: 0.2, z: 6.5, yaw: 0, pitch: -0.05};
  var home = {rotX: rotX, rotY: rotY, dist: dist};
  var autoRotate = !reduced && !throne;
  var userPaused = false, visible = true, raf = null, selected = null;
  var transition = null;
  function easeInOut(t) { return t < 0.5 ? 2*t*t : 1 - Math.pow(-2*t+2, 2)/2; }
  function angleLerp(from, to, t) {
    var delta = Math.atan2(Math.sin(to - from), Math.cos(to - from));
    return from + delta * t;
  }
  // Interpolation caméra entre vues/étapes ; instantanée si
  // prefers-reduced-motion, annulée par toute interaction directe.
  function animateCameraTo(target) {
    if (reduced) {
      if (target.rotX !== undefined) { rotX = target.rotX; }
      if (target.rotY !== undefined) { rotY = target.rotY; }
      if (target.dist !== undefined) { dist = target.dist; }
      if (target.yaw !== undefined) { cam.yaw = target.yaw; }
      if (target.pitch !== undefined) { cam.pitch = target.pitch; }
      transition = null; drawOnce(); return;
    }
    transition = {
      start: null, duration: 650,
      from: {rotX: rotX, rotY: rotY, dist: dist,
             yaw: cam.yaw, pitch: cam.pitch},
      to: {rotX: target.rotX !== undefined ? target.rotX : rotX,
           rotY: target.rotY !== undefined ? target.rotY : rotY,
           dist: target.dist !== undefined ? target.dist : dist,
           yaw: target.yaw !== undefined ? target.yaw : cam.yaw,
           pitch: target.pitch !== undefined ? target.pitch : cam.pitch}
    };
    schedule();
  }
  function stepTransition(now) {
    if (!transition) { return false; }
    if (transition.start === null) { transition.start = now; }
    var t = Math.min(1, (now - transition.start) / transition.duration);
    var e = easeInOut(t), f = transition.from, to = transition.to;
    rotX = f.rotX + (to.rotX - f.rotX) * e;
    rotY = angleLerp(f.rotY, to.rotY, e);
    dist = f.dist + (to.dist - f.dist) * e;
    cam.yaw = angleLerp(f.yaw, to.yaw, e);
    cam.pitch = f.pitch + (to.pitch - f.pitch) * e;
    if (t >= 1) { transition = null; }
    return transition !== null;
  }
  function cancelTransition() { transition = null; }
  function framePoint(p) {
    if (throne) {
      animateCameraTo({
        yaw: Math.atan2(-(p.x - cam.x), -(p.z - cam.z)),
        pitch: Math.max(-0.6, Math.min(0.6, (p.y - cam.y) * 0.12))});
    } else if (scene !== "globe") {
      animateCameraTo({
        rotY: Math.atan2(-p.x, Math.max(0.6, p.z + 2.2)),
        rotX: Math.max(0.15, Math.min(0.85, 0.45 - p.y * 0.05)),
        dist: Math.max(4.2, Math.min(8.2, home.dist))});
    } else {
      animateCameraTo({rotY: Math.atan2(-p.x, p.z),
                       rotX: Math.max(-1.1, Math.min(1.1, Math.asin(
                         Math.max(-1, Math.min(1, p.y)))) )});
    }
  }

  function select(id) {
    var found = null;
    points.forEach(function (p) { if (p.id === id) { found = p; } });
    if (!found) { return; }
    selected = found;
    if (scene === "visite" && tourProgress) {
      tourIndex = points.indexOf(found);
      tourProgress.textContent = "Étape " + (tourIndex + 1) +
        " sur " + points.length;
      if (tourPrev) { tourPrev.disabled = tourIndex === 0; }
      if (tourNext) { tourNext.disabled = tourIndex === points.length - 1; }
    }
    panelTitle.textContent = found.label;
    panelStatus.textContent = found.status || "";
    panelDetail.textContent = found.detail || "";
    if (panelLink) {
      // Même liste blanche que la liste texte serveur : le JSON
      // peut contenir un href à schéma dangereux si la donnée est sale,
      // esc() côté serveur ne le neutralise pas dans le DOM.
      if (found.href && found.href.charAt(0) === "/" &&
          found.href.charAt(1) !== "/" &&
          found.href.charAt(1) !== "\\") {
        panelLink.href = found.href;
        panelLink.textContent = found.href.indexOf("/3d") === 0 ?
          "Ouvrir cette vue 3D" : "Ouvrir la fiche correspondante";
        panelLink.hidden = false;
      } else { panelLink.hidden = true; }
    }
    hideTooltip();
    framePoint(found);
    drawOnce();
  }
  function clearSelection() {
    selected = null;
    panelTitle.textContent = "Sélectionnez un élément";
    panelStatus.textContent = "";
    panelDetail.textContent = "Cliquez un marqueur dans la scène, ou " +
      "choisissez dans la liste texte ci-dessous : le détail " +
      "s'affichera ici, Votre Majesté.";
    if (panelLink) { panelLink.hidden = true; }
    hideTooltip();
    drawOnce();
  }
  function selectByOffset(offset) {
    if (!points.length) { return; }
    var index = selected ? points.indexOf(selected) : -1;
    index = ((index + offset) % points.length + points.length) %
      points.length;
    select(points[index].id);
  }
  section.querySelectorAll("[data-v3d-select]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      select(btn.getAttribute("data-v3d-select"));
    });
  });
  var tourPrev = section.querySelector("[data-v3d-tour-prev]");
  var tourNext = section.querySelector("[data-v3d-tour-next]");
  var tourProgress = section.querySelector("[data-v3d-tour-progress]");
  var tourIndex = 0;
  function goToStep(index) {
    if (!points.length) { return; }
    tourIndex = Math.max(0, Math.min(points.length - 1, index));
    if (tourProgress) {
      tourProgress.textContent = "Étape " + (tourIndex + 1) +
        " sur " + points.length;
    }
    if (tourPrev) { tourPrev.disabled = tourIndex === 0; }
    if (tourNext) { tourNext.disabled = tourIndex === points.length - 1; }
    select(points[tourIndex].id);
  }
  if (tourPrev) {
    tourPrev.addEventListener("click", function () {
      goToStep(tourIndex - 1);
    });
  }
  if (tourNext) {
    tourNext.addEventListener("click", function () {
      goToStep(tourIndex + 1);
    });
  }
  if (tourProgress && points.length) {
    // Pas de sélection initiale : le panneau invite à commencer, et
    // aucun dessin n'a lieu avant l'initialisation WebGL/repli.
    tourProgress.textContent = "Étape 1 sur " + points.length;
    if (tourPrev) { tourPrev.disabled = true; }
  }
  var pauseBtn = section.querySelector("[data-v3d-pause]");
  if (pauseBtn) {
    if (reduced) {
      pauseBtn.textContent = "Rotation automatique désactivée " +
        "(animations réduites)";
      pauseBtn.setAttribute("aria-pressed", "true");
    }
    pauseBtn.addEventListener("click", function () {
      if (reduced) { return; }
      userPaused = !userPaused;
      pauseBtn.setAttribute("aria-pressed", userPaused ? "true" : "false");
      pauseBtn.textContent = userPaused ? "Reprendre la rotation"
                                        : "Mettre la rotation en pause";
      schedule();
    });
  }
  var resetBtn = section.querySelector("[data-v3d-reset]");
  if (resetBtn) {
    resetBtn.addEventListener("click", function () {
      cam.x = 0; cam.y = 0.2; cam.z = 6.5;
      animateCameraTo({rotX: home.rotX, rotY: home.rotY,
                       dist: home.dist, yaw: 0, pitch: -0.05});
      drawOnce();
    });
  }
  function move(dir) {
    var step = 0.45, s = Math.sin(cam.yaw), c = Math.cos(cam.yaw);
    if (dir === "avant") { cam.x -= s * step; cam.z -= c * step; }
    if (dir === "arriere") { cam.x += s * step; cam.z += c * step; }
    if (dir === "gauche") { cam.x -= c * step; cam.z += s * step; }
    if (dir === "droite") { cam.x += c * step; cam.z -= s * step; }
    cam.x = Math.max(-4, Math.min(4, cam.x));
    cam.z = Math.max(-3.4, Math.min(7.4, cam.z));
    drawOnce();
  }
  section.querySelectorAll("[data-v3d-move]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      move(btn.getAttribute("data-v3d-move"));
    });
  });

  // ---- matrices (column-major, écrites à la main, réutilisées :
  // aucune allocation par frame dans le chemin chaud)
  var _proj = new Float32Array(16), _tmpA = new Float32Array(16);
  var _tmpB = new Float32Array(16), _mvp = new Float32Array(16);
  var cssWidth = 300, cssHeight = 200;
  function perspectiveInto(out, fov, aspect, near, far) {
    var f = 1 / Math.tan(fov / 2), nf = 1 / (near - far), i;
    for (i = 0; i < 16; i++) { out[i] = 0; }
    out[0] = f / aspect; out[5] = f;
    out[10] = (far + near) * nf; out[11] = -1;
    out[14] = 2 * far * near * nf;
    return out;
  }
  function multiplyInto(out, a, b) {
    var a00=a[0],a01=a[1],a02=a[2],a03=a[3],a10=a[4],a11=a[5],
        a12=a[6],a13=a[7],a20=a[8],a21=a[9],a22=a[10],a23=a[11],
        a30=a[12],a31=a[13],a32=a[14],a33=a[15];
    var b0,b1,b2,b3;
    b0=b[0];b1=b[1];b2=b[2];b3=b[3];
    out[0]=b0*a00+b1*a10+b2*a20+b3*a30;
    out[1]=b0*a01+b1*a11+b2*a21+b3*a31;
    out[2]=b0*a02+b1*a12+b2*a22+b3*a32;
    out[3]=b0*a03+b1*a13+b2*a23+b3*a33;
    b0=b[4];b1=b[5];b2=b[6];b3=b[7];
    out[4]=b0*a00+b1*a10+b2*a20+b3*a30;
    out[5]=b0*a01+b1*a11+b2*a21+b3*a31;
    out[6]=b0*a02+b1*a12+b2*a22+b3*a32;
    out[7]=b0*a03+b1*a13+b2*a23+b3*a33;
    b0=b[8];b1=b[9];b2=b[10];b3=b[11];
    out[8]=b0*a00+b1*a10+b2*a20+b3*a30;
    out[9]=b0*a01+b1*a11+b2*a21+b3*a31;
    out[10]=b0*a02+b1*a12+b2*a22+b3*a32;
    out[11]=b0*a03+b1*a13+b2*a23+b3*a33;
    b0=b[12];b1=b[13];b2=b[14];b3=b[15];
    out[12]=b0*a00+b1*a10+b2*a20+b3*a30;
    out[13]=b0*a01+b1*a11+b2*a21+b3*a31;
    out[14]=b0*a02+b1*a12+b2*a22+b3*a32;
    out[15]=b0*a03+b1*a13+b2*a23+b3*a33;
    return out;
  }
  function rotXInto(out, a) {
    var c = Math.cos(a), sn = Math.sin(a), i;
    for (i = 0; i < 16; i++) { out[i] = 0; }
    out[0]=1; out[5]=c; out[6]=sn; out[9]=-sn; out[10]=c; out[15]=1;
    return out;
  }
  function rotYInto(out, a) {
    var c = Math.cos(a), sn = Math.sin(a), i;
    for (i = 0; i < 16; i++) { out[i] = 0; }
    out[0]=c; out[2]=-sn; out[5]=1; out[8]=sn; out[10]=c; out[15]=1;
    return out;
  }
  function transInto(out, x, y, z) {
    var i;
    for (i = 0; i < 16; i++) { out[i] = 0; }
    out[0]=1; out[5]=1; out[10]=1; out[15]=1;
    out[12]=x; out[13]=y; out[14]=z;
    return out;
  }
  function mvp() {
    var aspect = canvas.width / Math.max(1, canvas.height);
    perspectiveInto(_proj, 0.9, aspect, 0.1, 60);
    if (throne) {
      multiplyInto(_tmpA, rotYInto(_tmpB, cam.yaw),
                   transInto(_mvp, -cam.x, -cam.y, -cam.z));
      multiplyInto(_tmpB, rotXInto(_mvp, cam.pitch), _tmpA);
    } else {
      multiplyInto(_tmpA, rotXInto(_tmpB, rotX), rotYInto(_mvp, rotY));
      multiplyInto(_tmpB, transInto(_mvp, 0, 0, -dist), _tmpA);
    }
    return multiplyInto(_mvp, _proj, _tmpB);
  }
  var _projOut = {sx: 0, sy: 0, behind: false, ndcX: 0, ndcY: 0};
  function project(p, m) {
    var x=p.x, y=p.y, z=p.z;
    var cx=m[0]*x+m[4]*y+m[8]*z+m[12], cy=m[1]*x+m[5]*y+m[9]*z+m[13];
    var cz=m[2]*x+m[6]*y+m[10]*z+m[14], cw=m[3]*x+m[7]*y+m[11]*z+m[15];
    if (cw <= 0.01) { return null; }
    _projOut.ndcX = cx / cw; _projOut.ndcY = cy / cw;
    _projOut.sx = (_projOut.ndcX * 0.5 + 0.5) * cssWidth;
    _projOut.sy = (0.5 - _projOut.ndcY * 0.5) * cssHeight;
    _projOut.behind = cz / cw < -1 || cz / cw > 1;
    return _projOut;
  }
  function globeOccluded(p) {
    // Marqueur au dos du globe : ni cliquable, ni étiqueté.
    var cy = Math.cos(rotY), sy = Math.sin(rotY);
    var cx = Math.cos(rotX), sx = Math.sin(rotX);
    var z1 = -p.x * sy + p.z * cy;
    return p.y * sx + z1 * cx < 0.12;
  }

  // ---- WebGL
  var gl = null, program = null, buffers = {}, glLoc = null;
  var haloData = new Float32Array(7);
  function initGL() {
    try {
      gl = canvas.getContext("webgl", {antialias: true}) ||
           canvas.getContext("experimental-webgl");
    } catch (e) { gl = null; }
    if (!gl) { return false; }
    var vs = "attribute vec3 aPos; attribute vec3 aCol; attribute float aSize;" +
      "uniform mat4 uMvp; uniform float uPoint; varying vec3 vCol;" +
      "void main(){ vCol=aCol; vec4 mv=uMvp*vec4(aPos,1.0);" +
      "gl_Position=mv;" +
      "gl_PointSize = uPoint>0.5 ? clamp(aSize*160.0/max(1.0,-mv.z),2.0,42.0)" +
      " : 1.0; }";
    var fs = "precision mediump float; varying vec3 vCol; uniform float uPoint;" +
      "void main(){ if(uPoint>0.5){ vec2 d=gl_PointCoord-vec2(0.5);" +
      "if(dot(d,d)>0.25) discard; } gl_FragColor=vec4(vCol,1.0); }";
    function shader(type, src) {
      var sh = gl.createShader(type);
      gl.shaderSource(sh, src); gl.compileShader(sh);
      return gl.getShaderParameter(sh, gl.COMPILE_STATUS) ? sh : null;
    }
    var vsh = shader(gl.VERTEX_SHADER, vs), fsh = shader(gl.FRAGMENT_SHADER, fs);
    if (!vsh || !fsh) { return false; }
    program = gl.createProgram();
    gl.attachShader(program, vsh); gl.attachShader(program, fsh);
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) { return false; }
    gl.useProgram(program);
    gl.enable(gl.DEPTH_TEST);
    function makeBuffer(dataArr) {
      var buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(dataArr),
                    gl.STATIC_DRAW);
      return {buf: buf, count: dataArr.length / 6};
    }
    buffers.lines = makeBuffer(lines);
    buffers.tris = makeBuffer(tris);
    // Points statiques téléversés une fois ; seul le halo de
    // sélection (1 point) est dynamique.
    var pointData = new Float32Array(points.length * 7);
    points.forEach(function (p, idx) {
      var o = idx * 7;
      pointData[o] = p.x; pointData[o+1] = p.y; pointData[o+2] = p.z;
      pointData[o+3] = p.col[0]; pointData[o+4] = p.col[1];
      pointData[o+5] = p.col[2]; pointData[o+6] = p.size * 3;
    });
    buffers.points = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers.points);
    gl.bufferData(gl.ARRAY_BUFFER, pointData, gl.STATIC_DRAW);
    buffers.halo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, buffers.halo);
    gl.bufferData(gl.ARRAY_BUFFER, haloData.byteLength,
                  gl.DYNAMIC_DRAW);
    glLoc = {
      aPos: gl.getAttribLocation(program, "aPos"),
      aCol: gl.getAttribLocation(program, "aCol"),
      aSize: gl.getAttribLocation(program, "aSize"),
      uMvp: gl.getUniformLocation(program, "uMvp"),
      uPoint: gl.getUniformLocation(program, "uPoint")
    };
    return true;
  }
  function bindAttribs(withSize) {
    var stride = withSize ? 28 : 24;
    gl.enableVertexAttribArray(glLoc.aPos);
    gl.vertexAttribPointer(glLoc.aPos, 3, gl.FLOAT, false, stride, 0);
    gl.enableVertexAttribArray(glLoc.aCol);
    gl.vertexAttribPointer(glLoc.aCol, 3, gl.FLOAT, false, stride, 12);
    if (withSize) {
      gl.enableVertexAttribArray(glLoc.aSize);
      gl.vertexAttribPointer(glLoc.aSize, 1, gl.FLOAT, false, stride, 24);
    } else if (glLoc.aSize >= 0) {
      gl.disableVertexAttribArray(glLoc.aSize);
      gl.vertexAttrib1f(glLoc.aSize, 1.0);
    }
  }
  function drawGL() {
    var m = mvp();
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(DARK[0], DARK[1], DARK[2], 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix4fv(glLoc.uMvp, false, m);
    gl.uniform1f(glLoc.uPoint, 0);
    if (buffers.tris.count) {
      gl.bindBuffer(gl.ARRAY_BUFFER, buffers.tris.buf);
      bindAttribs(false);
      gl.drawArrays(gl.TRIANGLES, 0, buffers.tris.count);
    }
    if (buffers.lines.count) {
      gl.bindBuffer(gl.ARRAY_BUFFER, buffers.lines.buf);
      bindAttribs(false);
      gl.drawArrays(gl.LINES, 0, buffers.lines.count);
    }
    gl.uniform1f(glLoc.uPoint, 1);
    if (points.length) {
      gl.bindBuffer(gl.ARRAY_BUFFER, buffers.points);
      bindAttribs(true);
      gl.drawArrays(gl.POINTS, 0, points.length);
    }
    if (selected) {
      haloData[0] = selected.x; haloData[1] = selected.y;
      haloData[2] = selected.z; haloData[3] = 1; haloData[4] = 1;
      haloData[5] = 1; haloData[6] = selected.size * 5.2;
      gl.bindBuffer(gl.ARRAY_BUFFER, buffers.halo);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, haloData);
      bindAttribs(true);
      gl.drawArrays(gl.POINTS, 0, 1);
    }
    updateLabels(m);
  }

  // ---- repli 2D honnête (WebGL indisponible)
  function draw2D() {
    var ctx = canvas.getContext("2d");
    if (!ctx) { return; }
    var w = canvas.width, h = canvas.height;
    ctx.fillStyle = "#101827"; ctx.fillRect(0, 0, w, h);
    var m = mvp();
    var _px = [0, 0];
    function px(p) {
      var pr = project(p, m);
      if (!pr || pr.behind) { return null; }
      _px[0] = pr.sx / cssWidth * w; _px[1] = pr.sy / cssHeight * h;
      return _px;
    }
    ctx.strokeStyle = "rgba(120,160,220,0.55)"; ctx.lineWidth = 1;
    ctx.beginPath();
    var _p = {x: 0, y: 0, z: 0};
    for (var i = 0; i + 11 < lines.length; i += 12) {
      _p.x = lines[i]; _p.y = lines[i+1]; _p.z = lines[i+2];
      var a = px(_p), ax = a ? a[0] : 0, ay = a ? a[1] : 0;
      _p.x = lines[i+6]; _p.y = lines[i+7]; _p.z = lines[i+8];
      var b = px(_p);
      if (a && b) { ctx.moveTo(ax, ay); ctx.lineTo(b[0], b[1]); }
    }
    ctx.stroke();
    points.forEach(function (p) {
      var s = px(p);
      if (!s) { return; }
      ctx.fillStyle = "rgb(" + Math.round(p.col[0]*255) + "," +
        Math.round(p.col[1]*255) + "," + Math.round(p.col[2]*255) + ")";
      ctx.beginPath();
      ctx.arc(s[0], s[1], Math.max(2.5, p.size * 2), 0, Math.PI * 2);
      ctx.fill();
    });
    updateLabels(m);
  }

  // ---- étiquettes HTML superposées
  var labelEls = labelDefs.map(function (def) {
    var el = document.createElement("span");
    el.className = "v3d-label";
    el.textContent = def.text;
    labelsBox.appendChild(el);
    return {def: def, el: el};
  });
  var labelCap = 24;
  function updateLabels(m) {
    labelEls.forEach(function (item, idx) {
      if (idx >= labelCap ||
          (scene === "globe" && globeOccluded(item.def))) {
        item.el.style.display = "none"; return;
      }
      var pr = project(item.def, m);
      // Culling : hors champ (avec marge) ou derrière le plan lointain.
      if (!pr || pr.behind || pr.ndcX < -1.15 || pr.ndcX > 1.15 ||
          pr.ndcY < -1.15 || pr.ndcY > 1.15) {
        item.el.style.display = "none"; return;
      }
      item.el.style.display = "";
      item.el.style.transform = "translate(-50%,-140%) translate(" +
        pr.sx.toFixed(1) + "px," + pr.sy.toFixed(1) + "px)";
    });
  }

  // ---- boucle bornée + qualité adaptative selon FPS mesuré
  // Niveaux : 0 = DPR<=2 + 24 étiquettes, 1 = DPR<=1.5 + 12,
  // 2 = DPR<=1 + étiquettes coupées. Descente rapide si frame
  // moyenne > 24 ms, remontée lente si < 12 ms (hystérésis).
  var glOk = initGL();
  if (!glOk) { fallback.hidden = false; }
  var quality = 0, frameEma = 16, framesAtQuality = 0;
  var lastFrameAt = 0, lastRuntimeAt = 0, fpsShown = 0;
  var QUALITY_DPR = [2, 1.5, 1], QUALITY_LABELS = [24, 12, 0];
  var QUALITY_NAMES = ["haute", "moyenne", "économique"];
  function applyQuality() {
    labelCap = QUALITY_LABELS[quality];
    section.setAttribute("data-v3d-quality", QUALITY_NAMES[quality]);
    resize(true);
  }
  function noteFrame(now) {
    if (lastFrameAt && now > lastFrameAt) {
      var delta = now - lastFrameAt;
      if (delta < 250) {  // ignore les reprises après pause
        frameEma = frameEma * 0.92 + delta * 0.08;
        framesAtQuality += 1;
        if (frameEma > 24 && quality < 2 && framesAtQuality > 30) {
          quality += 1; framesAtQuality = 0; applyQuality();
        } else if (frameEma < 12 && quality > 0 &&
                   framesAtQuality > 300) {
          quality -= 1; framesAtQuality = 0; applyQuality();
        }
      }
    }
    lastFrameAt = now;
    if (runtimeLine && now - lastRuntimeAt > 1000) {
      lastRuntimeAt = now;
      fpsShown = Math.round(1000 / Math.max(1, frameEma));
      runtimeLine.textContent = "Rendu mesuré : ~" + fpsShown +
        " images/s, qualité " + QUALITY_NAMES[quality] +
        (reduced ? " (animations réduites)" :
         userPaused ? " (rotation en pause)" : "") + ".";
    }
  }
  function resize(force) {
    var rect = canvas.getBoundingClientRect();
    cssWidth = Math.max(50, rect.width);
    cssHeight = Math.max(50, rect.height);
    var dpr = Math.min(2, window.devicePixelRatio || 1,
                       QUALITY_DPR[quality]);
    var w = Math.max(50, Math.round(rect.width * dpr));
    var h = Math.max(50, Math.round(rect.height * dpr));
    if (force || Math.abs(w - canvas.width) > 1 ||
        Math.abs(h - canvas.height) > 1) {
      canvas.width = w; canvas.height = h;
    }
    drawOnce();
  }
  var resizeQueued = false;
  function queueResize() {
    if (resizeQueued) { return; }
    resizeQueued = true;
    requestAnimationFrame(function () {
      resizeQueued = false; resize(false);
    });
  }
  function drawOnce() { if (glOk) { drawGL(); } else { draw2D(); } }
  function loop(now) {
    raf = null;
    if (!visible || document.hidden) { return; }
    noteFrame(now || 0);
    var transitioning = stepTransition(now || 0);
    if (autoRotate && !userPaused && !transitioning) { rotY += 0.0035; }
    drawOnce();
    if (transitioning || (autoRotate && !userPaused)) {
      raf = requestAnimationFrame(loop);
    }
  }
  function schedule() {
    if (raf === null && visible && !document.hidden) {
      lastFrameAt = 0;
      raf = requestAnimationFrame(loop);
    }
  }
  function stopLoop() {
    if (raf !== null) { cancelAnimationFrame(raf); raf = null; }
    lastFrameAt = 0;
  }
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      visible = entries[0].isIntersecting;
      if (visible) { schedule(); } else { stopLoop(); }
    }).observe(canvas);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { stopLoop(); hideTooltip(); }
    else { schedule(); }
  });
  window.addEventListener("resize", queueResize);
  if (motionQuery && motionQuery.addEventListener) {
    motionQuery.addEventListener("change", function (ev) {
      reduced = !!ev.matches;
      autoRotate = !reduced && !throne;
      if (reduced) { cancelTransition(); stopLoop(); }
      if (pauseBtn) {
        pauseBtn.textContent = reduced ?
          "Rotation automatique désactivée (animations réduites)" :
          (userPaused ? "Reprendre la rotation" :
                        "Mettre la rotation en pause");
        pauseBtn.setAttribute("aria-pressed",
                              reduced || userPaused ? "true" : "false");
      }
      drawOnce(); schedule();
    });
  }

  // ---- interactions : glisser, molette, pincement, clic de sélection
  var pointers = {}, dragMoved = 0, lastX = 0, lastY = 0, pinchDist = 0;
  canvas.addEventListener("webglcontextlost", function (ev) {
    ev.preventDefault();
    glOk = false;
    fallback.hidden = false;
    fallback.textContent = "WebGL n'est pas disponible (contexte " +
      "perdu) : repli 2D/texte — la liste complète ci-dessous " +
      "contient exactement les mêmes informations.";
  });
  canvas.addEventListener("pointerdown", function (ev) {
    cancelTransition(); hideTooltip();
    pointers[ev.pointerId] = {x: ev.clientX, y: ev.clientY};
    lastX = ev.clientX; lastY = ev.clientY; dragMoved = 0;
    canvas.setPointerCapture(ev.pointerId);
  });
  canvas.addEventListener("pointermove", function (ev) {
    if (!pointers[ev.pointerId]) { return; }
    pointers[ev.pointerId] = {x: ev.clientX, y: ev.clientY};
    var ids = Object.keys(pointers);
    if (ids.length === 2 && !throne) {
      var p1 = pointers[ids[0]], p2 = pointers[ids[1]];
      var d = Math.hypot(p1.x - p2.x, p1.y - p2.y);
      if (pinchDist > 0 && d > 0) {
        dist = Math.max(2.2, Math.min(10, dist * pinchDist / d));
      }
      pinchDist = d; dragMoved = 99; drawOnce(); return;
    }
    var dx = ev.clientX - lastX, dy = ev.clientY - lastY;
    lastX = ev.clientX; lastY = ev.clientY;
    dragMoved += Math.abs(dx) + Math.abs(dy);
    if (throne) {
      cam.yaw -= dx * 0.004;
      cam.pitch = Math.max(-0.9, Math.min(0.9, cam.pitch - dy * 0.004));
    } else {
      rotY += dx * 0.006;
      rotX = Math.max(-1.4, Math.min(1.4, rotX + dy * 0.006));
    }
    drawOnce();
  });
  function pick(mx, my, radius) {
    var m = mvp(), best = null, bestD = radius;
    points.forEach(function (p) {
      if (scene === "globe" && globeOccluded(p)) { return; }
      var pr = project(p, m);
      if (!pr || pr.behind) { return; }
      var d = Math.hypot(pr.sx - mx, pr.sy - my);
      if (d < bestD) { bestD = d; best = p; }
    });
    return best;
  }
  function hideTooltip() { if (tooltip) { tooltip.hidden = true; } }
  function showTooltip(point, mx, my) {
    if (!tooltip || !point) { hideTooltip(); return; }
    // textContent uniquement : jamais de HTML issu des données.
    tooltip.textContent = point.label +
      (point.status ? " — " + point.status : "");
    tooltip.hidden = false;
    tooltip.style.transform = "translate(12px,-140%) translate(" +
      mx.toFixed(0) + "px," + my.toFixed(0) + "px)";
  }
  var hoverQueued = false, hoverX = 0, hoverY = 0;
  canvas.addEventListener("pointermove", function (ev) {
    if (pointers[ev.pointerId] || ev.pointerType === "touch") {
      hideTooltip(); return;
    }
    var rect = canvas.getBoundingClientRect();
    hoverX = ev.clientX - rect.left; hoverY = ev.clientY - rect.top;
    if (hoverQueued) { return; }
    hoverQueued = true;
    requestAnimationFrame(function () {
      hoverQueued = false;
      showTooltip(pick(hoverX, hoverY, 26), hoverX, hoverY);
    });
  });
  canvas.addEventListener("pointerleave", hideTooltip);
  canvas.addEventListener("blur", hideTooltip);
  function endPointer(ev) {
    var wasDrag = dragMoved > 6;
    delete pointers[ev.pointerId];
    if (Object.keys(pointers).length < 2) { pinchDist = 0; }
    if (wasDrag) { return; }
    var rect = canvas.getBoundingClientRect();
    var best = pick(ev.clientX - rect.left, ev.clientY - rect.top, 30);
    if (best) { select(best.id); }
  }
  canvas.addEventListener("pointerup", endPointer);
  canvas.addEventListener("pointercancel", function (ev) {
    delete pointers[ev.pointerId]; pinchDist = 0;
  });
  canvas.addEventListener("wheel", function (ev) {
    cancelTransition();
    if (throne) { return; }
    ev.preventDefault();
    dist = Math.max(2.2, Math.min(10,
      dist * (ev.deltaY > 0 ? 1.1 : 0.9)));
    drawOnce();
  }, {passive: false});
  canvas.addEventListener("keydown", function (ev) {
    var key = ev.key;
    // Sélection clavier (toutes scènes) avant les déplacements.
    if (key === "[" || key === "PageUp") { selectByOffset(-1); }
    else if (key === "]" || key === "PageDown") { selectByOffset(1); }
    else if (key === "Home" && points.length) { select(points[0].id); }
    else if (key === "End" && points.length) {
      select(points[points.length - 1].id);
    }
    else if (key === "Escape") { clearSelection(); }
    else if (key === "Enter" || key === " ") {
      var centre = pick(cssWidth / 2, cssHeight / 2, 1e9);
      if (centre) { select(centre.id); }
    } else if (throne) {
      cancelTransition();
      var k = key.toLowerCase();
      if (key === "ArrowUp" || k === "z" || k === "w") { move("avant"); }
      else if (key === "ArrowDown" || k === "s") { move("arriere"); }
      else if (key === "ArrowLeft" || k === "q" || k === "a") {
        move("gauche");
      }
      else if (key === "ArrowRight" || k === "d") { move("droite"); }
      else { return; }
    } else {
      cancelTransition();
      if (key === "ArrowLeft") { rotY -= 0.12; }
      else if (key === "ArrowRight") { rotY += 0.12; }
      else if (key === "ArrowUp") {
        rotX = Math.max(-1.4, rotX - 0.1);
      }
      else if (key === "ArrowDown") {
        rotX = Math.min(1.4, rotX + 0.1);
      }
      else if (key === "+" || key === "=") {
        dist = Math.max(2.2, dist * 0.9);
      }
      else if (key === "-") { dist = Math.min(10, dist * 1.1); }
      else if (key === "0") {
        rotX = home.rotX; rotY = home.rotY; dist = home.dist;
      }
      else { return; }
      drawOnce();
    }
    ev.preventDefault();
  });

  resize();
  schedule();
})();
</script>
"""
