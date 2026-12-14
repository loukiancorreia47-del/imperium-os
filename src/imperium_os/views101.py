"""Pages V10 Édition souveraine : vie courante, modules, outils.

Rendu serveur, échappement systématique, aucun ``style=`` (CSP),
effets spéciaux CSS100 + petit JS d'effets avec nonce CSP
(révélations au défilement, compteurs animés), coupés par la
préférence « mouvement réduit ». Thèmes et accessibilité appliqués
en classes sur l'enveloppe de page.
"""
from __future__ import annotations

import calendar as _calendar
from datetime import date

from .design100 import EFFETS_JS, chart_bars, chart_donut, chart_line, kpi_card
from .empire101 import FEATURES, MODULES, THEMES_V10
from .views import esc, layout

JOURS_FR = ("lundi", "mardi", "mercredi", "jeudi", "vendredi",
            "samedi", "dimanche")
MOIS_FR = ("janvier", "février", "mars", "avril", "mai", "juin",
           "juillet", "août", "septembre", "octobre", "novembre",
           "décembre")


def _csrf(csrf) -> str:
    """Champ CSRF caché des formulaires V10."""
    return f'<input type="hidden" name="csrf" value="{esc(csrf)}">'


def _wrap(user, csrf, prefs, title, body, active="") -> str:
    """Enveloppe V10 : thème, accessibilité, effets, layout global."""
    theme = prefs.get("theme_v10", "obsidienne")
    if theme == "auto":
        from datetime import datetime as _dt
        theme = "ivoire" if 7 <= _dt.now().hour < 20 else "obsidienne"
    classes = [f"v10-theme-{theme}"]
    if prefs.get("text_size") == "grand":
        classes.append("v10-texte-grand")
    elif prefs.get("text_size") == "tres-grand":
        classes.append("v10-texte-tres-grand")
    if prefs.get("motion") == "reduire":
        classes.append("v10-mouvement-reduit")
    if prefs.get("contrast") == "renforce":
        classes.append("v10-contraste")
    if prefs.get("density") == "compacte":
        classes.append("v10-densite-compacte")
    script = (f'<script nonce="__IMPERIUM_CSP_NONCE__">{EFFETS_JS}'
              "</script>")
    return layout(title, f'<div class="{" ".join(classes)}">{body}'
                  f"</div>{script}", user, csrf, active=active)


def _alerts(notice="", error="") -> str:
    """Messages de retour, annoncés aux lecteurs d'écran."""
    out = ""
    if notice:
        out += (f'<div class="alert" role="status">{esc(notice)}'
                "</div>")
    if error:
        out += (f'<div class="alert" role="alert">{esc(error)}'
                "</div>")
    return out


def _hero(kicker, title_html, lead, actions="") -> str:
    """Héros V10 : particules dorées, or liquide, actions."""
    return (f'<section class="v10-hero"><p class="kicker">'
            f"{esc(kicker)}</p><h1>{title_html}</h1>"
            f'<p class="v10-lead">{esc(lead)}</p>{actions}</section>')


def _badge_status(status) -> str:
    """Badge coloré selon la famille du statut."""
    ok = ("Fait", "Terminé", "Terminée", "Acheté", "Offert", "Lu",
          "Enregistré", "Validée", "Favorite", "Payée", "Reçu",
          "Atteint", "En forme", "Active", "Confirmé", "Confirmée",
          "Décernée", "Ouverte", "Au trésor", "Disponible",
          "En stock", "Pris", "Validé", "Remboursé", "Consommé")
    warn = ("À faire", "À payer", "À renouveler", "À arroser",
            "À consommer vite", "Stock bas", "À préparer",
            "À confirmer", "À revoir", "À creuser", "À lire",
            "À découvrir", "À essayer", "À acheter", "À surveiller",
            "À résilier", "En négociation", "Proposée")
    err = ("En retard", "Épuisé", "Perdu", "Manqué", "Annulée",
           "Annulé", "Refusé", "Jeté", "Malade", "Contestée",
           "Écartée", "Abandonné", "Abandonnée", "Retirée", "Fermée")
    classe = ("ok" if status in ok else "warn" if status in warn
              else "err" if status in err else "info")
    return f'<span class="v10-badge {classe}">{esc(status)}</span>'


def _item_card(item, csrf, compact=False) -> str:
    """Carte d'élément : statut, priorité, échéance, actions."""
    slug = item["module"]
    definition = MODULES.get(slug, {})
    today = date.today().isoformat()
    due = item.get("due_date") or ""
    due_html = ""
    if due:
        retard = due < today and not item.get("done_at")
        due_html = (f'<span class="v10-badge '
                    f'{"err" if retard else "info"}">'
                    f'{"En retard · " if retard else ""}'
                    f"{esc(due)}</span>")
    valeur = ""
    if item.get("value_num") is not None:
        valeur = (f'<span class="v10-badge">'
                  f'{esc(definition.get("value_label") or "Valeur")} : '
                  f'{esc(f"{item["value_num"]:g}")}'
                  f'{esc(definition.get("unit", ""))}</span>')
    progression = ""
    if slug == "epargne" and item.get("value_num") is not None:
        try:
            cible = float(str(item.get("subtitle") or "")
                          .replace(",", ".").replace("€", "").strip())
        except ValueError:
            cible = 0
        if cible > 0:
            pct = max(0.0, min(100.0,
                               item["value_num"] / cible * 100))
            progression = (
                f'<p>Objectif : {esc(format(item["value_num"], "g"))}'
                f' € / {esc(format(cible, "g"))} € '
                f'<b>({pct:.0f} %)</b></p>'
                + chart_bars("Progression épargne",
                             [("Atteint", pct),
                              ("Restant", 100 - pct)]))
    boutons = ""
    if not compact:
        options = "".join(
            f'<option value="{esc(s)}"'
            f'{" selected" if s == item["status"] else ""}>'
            f"{esc(s)}</option>"
            for s in definition.get("statuses", (item["status"],)))
        boutons = (
            f'<form method="post" action="/v10/modules/{esc(slug)}/'
            f'{int(item["id"])}/statut">{_csrf(csrf)}'
            f'<label class="v10-sr" for="st-{int(item["id"])}">'
            f'Statut de {esc(item["title"])}</label>'
            f'<select id="st-{int(item["id"])}" name="status">'
            f"{options}</select>"
            '<button class="btn ghost" type="submit">Appliquer'
            "</button></form>"
            f'<form method="post" action="/v10/modules/{esc(slug)}/'
            f'{int(item["id"])}/supprimer">{_csrf(csrf)}'
            '<button class="btn ghost" type="submit">Supprimer'
            "</button></form>"
            f'<form method="post" action="/v10/modules/{esc(slug)}/'
            f'{int(item["id"])}/dupliquer">{_csrf(csrf)}'
            '<button class="btn ghost" type="submit">Dupliquer'
            "</button></form>"
            '<details><summary>Modifier</summary>'
            f'<form method="post" action="/v10/modules/{esc(slug)}/'
            f'{int(item["id"])}/modifier" class="v10-form">'
            f'{_csrf(csrf)}'
            f'<label>Titre<input name="title" '
            f'value="{esc(item["title"])}" maxlength="200"></label>'
            f'<label>Détail<input name="subtitle" '
            f'value="{esc(item["subtitle"])}" maxlength="300">'
            "</label>"
            f'<label>Catégorie<input name="category" '
            f'value="{esc(item["category"])}"></label>'
            f'<label>Statut<select name="status">{options}</select>'
            "</label>"
            f'<label>Priorité<input name="priority" type="number" '
            f'min="1" max="5" value="{esc(item["priority"])}">'
            "</label>"
            f'<label>Valeur<input name="value_num" '
            f'value="{esc("" if item["value_num"] is None else format(item["value_num"], "g"))}">'
            "</label>"
            f'<label>Échéance<input name="due_date" type="date" '
            f'value="{esc(item["due_date"])}"></label>'
            f'<label class="plein">Notes<textarea name="notes" '
            f'rows="2" maxlength="4000">{esc(item["notes"])}'
            "</textarea></label>"
            '<button class="btn" type="submit">Enregistrer'
            "</button></form></details>")
    return (
        f'<article class="v10-carte-item v10-reveal">'
        f"<h4>{esc(item['title'])}</h4>"
        + (f"<p>{esc(item['subtitle'])}</p>"
           if item.get("subtitle") else "")
        + (f"<p>{esc(item['notes'][:300])}</p>"
           if item.get("notes") and not compact else "")
        + f'<div class="meta">{_badge_status(item["status"])}'
          f'<span class="v10-badge">Priorité '
          f'{esc(item["priority"])}/5</span>{due_html}{valeur}'
        + (f'<span class="v10-badge">{esc(item["category"])}</span>'
           if item.get("category") else "")
        + (f'<a href="/v10/modules/{esc(slug)}">'
           f'{esc(definition.get("title", slug))}</a>'
           if compact else "")
        + f"</div>{progression}{boutons}</article>")


def _item_list(items, csrf, vide, compact=False) -> str:
    """Liste de cartes ou message honnête si vide."""
    if not items:
        return f"<p>{esc(vide)}</p>"
    return "".join(_item_card(i, csrf, compact) for i in items)


# --------------------------------------------------------------- pages
def today_page(user, csrf, prefs, data, notice="", error="", brief=None, countdowns=(), health=None, focus=()) -> str:
    """Page Aujourd'hui : la vie courante du jour en un coup d'œil."""
    jour = date.fromisoformat(data["date"])
    titre_jour = (f"{JOURS_FR[jour.weekday()]} {jour.day} "
                  f"{MOIS_FR[jour.month - 1]} {jour.year}")
    kpis = "".join([
        kpi_card("Échéances du jour", len(data["echeances_jour"])),
        kpi_card("En retard", len(data["en_retard"]),
                 "À traiter en premier" if data["en_retard"]
                 else "Rien en retard, beau travail"),
        kpi_card("Faits aujourd'hui", data["faits_aujourdhui"]),
        kpi_card("Série d'habitudes", f"{data['serie_habitudes']} j"),
        kpi_card("Cartes à réviser", data["cartes_dues"]),
    ])
    sections = [
        ("En retard", data["en_retard"],
         "Rien en retard. La journée commence propre."),
        ("À échéance aujourd'hui", data["echeances_jour"],
         "Aucune échéance aujourd'hui."),
        ("Plan de journée", data["plan"],
         "Pas encore de plan : découpez votre journée en blocs "
         "dans le module Plan de journée."),
        ("Habitudes & routines", data["habitudes"],
         "Aucune habitude suivie pour le moment."),
        ("Repas, rendez-vous, travail", data["repas_rdv"],
         "Rien de planifié côté repas, rendez-vous ou horaires."),
        ("Péremptions proches (anti-gaspi)", data["peremptions"],
         "Rien ne périme dans les 3 prochains jours."),
        ("Factures & renouvellements (7 jours)", data["factures"],
         "Aucune facture ni renouvellement cette semaine."),
        ("Demain", data["demain"], "Rien à échéance demain."),
    ]
    body_sections = "".join(
        f'<section class="v80-card v10-outil v10-reveal">'
        f"<h2>{esc(titre)}</h2>"
        f"{_item_list(items, csrf, vide, compact=True)}</section>"
        for titre, items, vide in sections)
    body = (
        _hero("Vie courante — V10",
              f'Aujourd\'hui, <span class="v10-or">'
              f"{esc(titre_jour)}</span>",
              "Votre journée réelle, assemblée par 7874 depuis vos "
              "modules : échéances, habitudes, repas, rendez-vous, "
              "frigo et factures. Rien d'inventé, tout vient de "
              "vos saisies.",
              '<div class="v10-actions">'
              '<a class="btn" href="/v10/semaine">Semaine en un '
              "coup d'œil</a>"
              '<a class="btn ghost" href="/v10/modules">Tous les '
              "modules</a>"
              '<a class="btn ghost" href="/v10/rapport">Revue du '
              "soir / rapport</a>"
              '<a class="btn ghost" href="/v10/mur">Mode mural</a>'
              "</div>")
        + _alerts(notice, error)
        + f'<div class="v10-grille">{kpis}</div>'
        + (('<section class="v80-card v10-outil v10-reveal">'
            "<h2>Résumé du matin de 7874</h2>"
            + "".join(f"<p>{esc(p)}</p>" for p in brief["phrases"])
            + "<h3>Suggestions de 7874</h3><ul>"
            + "".join(f"<li>{esc(s)}</li>"
                      for s in brief["suggestions"])
            + "</ul></section>") if brief else "")
        + (('<section class="v80-card v10-outil v10-reveal">'
            "<h2>Focus du jour — vos 3 priorités</h2>"
            + _item_list(list(focus), csrf, "", compact=True)
            + "</section>") if focus else "")
        + (('<section class="v80-card v10-outil v10-reveal">'
            "<h2>Comptes à rebours</h2>"
            + "".join(
                f'<p><span class="v10-badge">J-{esc(c["jours_restants"])}'
                f'</span> <b>{esc(c["title"])}</b> — '
                f'{esc(c["due_date"])}</p>' for c in countdowns)
            + "</section>") if countdowns else "")
        + (('<section class="v80-card v10-outil v10-reveal">'
            "<h2>Vos moyennes santé (vos saisies)</h2>"
            + "".join(
                f"<p>{esc(nom)} : "
                + (f"<b>{esc(v[7]['moyenne'])}</b> en moyenne sur "
                   f"7 jours ({esc(v[7]['saisies'])} saisie(s)), "
                   f"total 30 jours {esc(v[30]['total'])}"
                   if v[7]["moyenne"] is not None else
                   "aucune saisie récente")
                + "</p>"
                for nom, v in (health or {}).items())
            + "</section>") if health else "")
        + '<section class="v80-card v10-outil"><h2>Ajout rapide</h2>'
          '<form method="post" action="/v10/ajout-rapide" '
          f'class="v10-form">{{_csrf(csrf)}}'
          '<label>Module<select name="module">'
        + "".join(
            f'<option value="{esc(slug)}">{esc(d["title"])}</option>'
            for slug, d in MODULES.items())
        + '</select></label>'
          '<label>Titre<input name="title" required '
          'maxlength="200" placeholder="Ex. : payer la facture">'
          "</label>"
          '<label>Échéance<input name="due_date" type="date">'
          "</label>"
          '<label>Priorité<input name="priority" type="number" '
          'min="1" max="5" value="3"></label>'
          '<button class="btn" type="submit">Ajouter à ma journée'
          "</button></form></section>"
        + f'<div class="v10-grille-2">{body_sections}</div>')
    return _wrap(user, csrf, prefs, "Aujourd'hui — IMPERIUM OS V10",
                 body, active="/v10/aujourdhui")


def modules_hub(user, csrf, prefs, counts, notice="", error="", query="") -> str:
    """Hub des 44 modules, vie courante d'abord, Empire ensuite."""
    total = sum(counts.values())
    cartes = []
    q = query.strip().lower()
    for slug, definition in MODULES.items():
        if q and q not in definition["title"].lower() \
                and q not in definition["desc"].lower() \
                and q not in slug:
            continue
        cartes.append(
            f'<article class="v80-card v10-module v10-reveal">'
            f"<h3>{esc(definition['title'])}</h3>"
            f"<p>{esc(definition['desc'])}</p>"
            f'<div class="meta"><span class="v10-badge">'
            f'{esc(counts.get(slug, 0))} élément(s)</span>'
            f'<a class="btn ghost" href="/v10/modules/{esc(slug)}">'
            f"Ouvrir</a></div></article>")
    body = (
        _hero("Modules V10 — vie courante & Empire",
              f'{len(MODULES)} modules, '
              f'<span class="v10-or">un seul logiciel utile</span>',
              "Habitudes, frigo, voiture, factures, pièces "
              "détachées, congés, trésor impérial : chaque module "
              "est réel, cherchable, exportable en CSV, et vos "
              "données restent à votre compte.",
              '<div class="v10-actions">'
              '<a class="btn" href="/v10/aujourdhui">Aujourd\'hui</a>'
              '<a class="btn ghost" href="/v10/recherche">'
              "Recherche globale</a>"
              '<a class="btn ghost" href="/v10/nouveautes">'
              f"Les {len(FEATURES)} nouveautés</a></div>")
        + _alerts(notice, error)
        + '<div class="v10-grille">'
        + kpi_card("Modules actifs", len(MODULES))
        + kpi_card("Éléments suivis", total)
        + kpi_card("Nouveautés V10", len(FEATURES))
        + "</div>"
        + '<section class="v80-card v10-outil">'
          '<form method="get" action="/v10/modules" class="v10-form">'
          '<label class="plein">Chercher un module'
          f'<input name="q" value="{esc(query)}" '
          'placeholder="Ex. : frigo, voiture, congés, trésor">'
          '</label><button class="btn ghost" type="submit">'
          "Filtrer</button></form></section>"
        + (f'<div class="v10-grille">{"".join(cartes)}</div>'
           if cartes else
           "<p>Aucun module ne correspond à cette recherche.</p>"))
    return _wrap(user, csrf, prefs, "Modules V10", body,
                 active="/v10/modules")


def module_page(user, csrf, prefs, slug, items, stats, query="",
                status="", category="", sort="echeance",
                notice="", error="") -> str:
    """Page d'un module : stats, graphique, création, liste."""
    definition = MODULES[slug]
    statuts = "".join(
        f'<option value="{esc(s)}"'
        f'{" selected" if s == status else ""}>{esc(s)}</option>'
        for s in definition["statuses"])
    categories = "".join(
        f'<option value="{esc(c)}">'
        for c in definition["categories"])
    valeur_champ = ""
    if definition["value_label"]:
        valeur_champ = (
            f'<label>{esc(definition["value_label"])}'
            '<input name="value_num" inputmode="decimal">'
            "</label>")
    somme = ""
    if definition["value_label"]:
        somme = kpi_card(
            f"Total {definition['value_label'].lower()}",
            f"{stats['somme']:g}{definition['unit']}")
    graphique = ""
    if stats["par_categorie"] and len(stats["par_categorie"]) > 1:
        graphique += (
            '<section class="v80-card v10-outil v10-reveal">'
            "<h2>Répartition par catégorie</h2>"
            + chart_donut(f"{definition['title']} par catégorie",
                          stats["par_categorie"])
            + "</section>")
    if stats["par_statut"]:
        graphique = (
            '<section class="v80-card v10-outil v10-reveal">'
            "<h2>Répartition par statut</h2>"
            + chart_bars(f"{definition['title']} par statut",
                         stats["par_statut"])
            + "</section>")
    evolution = ""
    valeurs = [(i["due_date"] or i["created_at"][:10],
                i["value_num"]) for i in reversed(items)
               if i.get("value_num") is not None]
    if len(valeurs) >= 2 and definition["value_label"]:
        evolution = (
            '<section class="v80-card v10-outil v10-reveal">'
            f"<h2>Évolution — {esc(definition['value_label'])}</h2>"
            + chart_line(
                f"Évolution {definition['title']}",
                [(d[5:], v) for d, v in valeurs[-30:]])
            + "</section>")
    serie = ""
    if stats.get("serie_habitudes") is not None:
        serie = kpi_card("Série en cours",
                         f"{stats['serie_habitudes']} jour(s)")
    body = (
        _hero("Module V10", esc(definition["title"]),
              definition["desc"],
              '<div class="v10-actions">'
              '<a class="btn ghost" href="/v10/modules">← Modules</a>'
              f'<a class="btn ghost" href="/v10/modules/{esc(slug)}'
              '/export.csv">Exporter en CSV</a>'
              f'<form method="post" action="/v10/modules/{esc(slug)}'
              f'/archiver">{{_csrf(csrf)}}'
              '<button class="btn ghost" type="submit">'
              "Archiver les terminés</button></form>"
              f'<form method="post" action="/v10/modules/{esc(slug)}'
              f'/modeles">{{_csrf(csrf)}}'
              '<button class="btn ghost" type="submit">'
              "Installer les modèles</button></form></div>")
        + _alerts(notice, error)
        + '<div class="v10-grille">'
        + kpi_card("Éléments", stats["total"])
        + kpi_card("En retard", stats["retards"])
        + kpi_card("Échéance ≤ 7 jours", stats["bientot"])
        + somme + serie + "</div>"
        + graphique + evolution
        + '<section class="v80-card v10-outil"><h2>Ajouter</h2>'
          f'<form method="post" action="/v10/modules/{esc(slug)}" '
          f'class="v10-form">{_csrf(csrf)}'
          '<label class="plein">Titre *'
          '<input name="title" required maxlength="200"></label>'
          '<label>Détail / lieu / heure'
          '<input name="subtitle" maxlength="300"></label>'
          '<label>Catégorie<input name="category" list="cats">'
          f'<datalist id="cats">{categories}</datalist></label>'
          f'<label>Statut<select name="status">{statuts}</select>'
          "</label>"
          '<label>Priorité (1-5)<input name="priority" type="number"'
          ' min="1" max="5" value="3"></label>'
          f"{valeur_champ}"
          '<label>Échéance<input name="due_date" type="date"></label>'
          '<label class="plein">Notes'
          '<textarea name="notes" rows="3" maxlength="4000">'
          "</textarea></label>"
          '<button class="btn" type="submit">Ajouter</button>'
          "</form></section>"
        + '<section class="v80-card v10-outil"><h2>Rechercher & '
          "filtrer</h2>"
          f'<form method="get" action="/v10/modules/{esc(slug)}" '
          'class="v10-form">'
          f'<label>Recherche<input name="q" value="{esc(query)}">'
          "</label>"
          '<label>Statut<select name="status">'
          '<option value="">Tous</option>'
          + "".join(
              f'<option value="{esc(s)}"'
              f'{" selected" if s == status else ""}>{esc(s)}'
              "</option>" for s in definition["statuses"])
          + "</select></label>"
          f'<label>Catégorie<input name="category" '
          f'value="{esc(category)}"></label>'
          '<label>Tri<select name="sort">'
          + "".join(
              f'<option value="{esc(v)}"'
              f'{" selected" if v == sort else ""}>{esc(l)}</option>'
              for v, l in (("echeance", "Échéance"),
                           ("priorite", "Priorité"),
                           ("recent", "Plus récents"),
                           ("titre", "Titre"),
                           ("valeur", "Valeur décroissante")))
          + '</select></label><button class="btn ghost" '
            'type="submit">Filtrer</button></form></section>'
        + '<section class="v80-card v10-outil"><h2>Importer un CSV'
          "</h2><p>Collez un export V10 de ce module : les lignes "
          "s'ajoutent, rien n'est écrasé.</p>"
          f'<form method="post" action="/v10/modules/{esc(slug)}'
          f'/import" class="v10-form">{_csrf(csrf)}'
          '<label class="plein">Contenu CSV'
          '<textarea name="csv" rows="4"></textarea></label>'
          '<button class="btn ghost" type="submit">Importer'
          "</button></form></section>"
        + '<section class="v80-card v10-outil"><h2>Éléments '
          f"({len(items)})</h2>"
        + _item_list(items, csrf,
                     "Rien pour le moment : ajoutez le premier "
                     "élément ci-dessus, il apparaîtra ici et dans "
                     "votre page Aujourd'hui.")
        + "</section>")
    return _wrap(user, csrf, prefs, f"{definition['title']} — V10",
                 body, active="/v10/modules")


def dashboard_page(user, csrf, prefs, data) -> str:
    """Graphiques V10 sur données réelles des modules."""
    widgets = prefs.get("widgets", "").split(",")
    blocs = {
        "activite": (
            '<section class="v80-card v10-outil v10-reveal">'
            "<h2>Activité — 30 derniers jours</h2>"
            + chart_line("Éléments créés par jour",
                         data["activite_30j"]) + "</section>"),
        "modules": (
            '<section class="v80-card v10-outil v10-reveal">'
            "<h2>Par module</h2>"
            + chart_bars("Éléments par module", data["par_module"])
            + "</section>"),
        "statuts": (
            '<section class="v80-card v10-outil v10-reveal">'
            "<h2>Par statut</h2>"
            + chart_donut("Éléments par statut", data["par_statut"])
            + "</section>"),
        "echeances": (
            '<section class="v80-card v10-outil v10-reveal">'
            "<h2>Échéances (14 jours)</h2>"
            + _item_list(data["echeances"], csrf,
                         "Aucune échéance dans les 14 jours.",
                         compact=True) + "</section>"),
        "habitudes": (
            '<section class="v80-card v10-outil v10-reveal">'
            "<h2>Habitudes & révision</h2>"
            f"<p>Série d'habitudes : <b>"
            f"{esc(data['serie_habitudes'])} jour(s)</b></p>"
            f"<p>Cartes à réviser : <b>{esc(data['cartes_dues'])}"
            "</b></p></section>"),
    }
    choisis = [blocs[w] for w in widgets if w in blocs] \
        or list(blocs.values())
    body = (
        _hero("Graphiques V10",
              'Vos données, <span class="v10-or">en vrais '
              "graphiques</span>",
              "Courbes, barres et anneaux calculés en direct sur "
              "vos modules. Widgets personnalisables dans les "
              "préférences V10.")
        + '<div class="v10-grille">'
        + kpi_card("Éléments suivis", data["total"])
        + kpi_card("Terminés", data["faits"])
        + kpi_card("En retard", data["retards"])
        + kpi_card("Série d'habitudes",
                   f"{data['serie_habitudes']} j")
        + "</div>"
        + f'<div class="v10-grille-2">{"".join(choisis)}</div>')
    return _wrap(user, csrf, prefs, "Graphiques V10", body,
                 active="/v10/graphiques")


def tools_page(user, csrf, prefs, result=None, result_title="",
               history=(), clock=(), system=None, qr_html="",
               notice="", error="") -> str:
    """Outils & calculateurs V10, horloge, système, historique."""
    resultat = ""
    if result:
        lignes = "".join(
            f"<p>{esc(k)} : <b>{esc(v)}</b></p>"
            for k, v in result.items())
        resultat = (
            '<section class="v80-card v10-outil v10-reveal">'
            f"<h2>{esc(result_title or 'Résultat')}</h2>"
            f'<div class="v10-resultat">{lignes}</div>{qr_html}'
            "</section>")
    horloge = "".join(
        f'<tr><td>{esc(v["ville"])}</td><td><b>{esc(v["heure"])}'
        f'</b></td><td>{esc(v["date"])}</td>'
        f'<td>{esc(v["decalage"])}</td></tr>' for v in clock)
    systeme = "".join(
        f"<tr><td>{esc(k)}</td><td><b>{esc(v)}</b></td></tr>"
        for k, v in (system or {}).items())
    historique = "".join(
        f'<li>{esc(c["created_at"][:16].replace("T", " "))} — '
        f'<b>{esc(c["kind"])}</b> {esc(c["label"])} → '
        f'{esc(c["result"])}</li>' for c in history)
    body = (
        _hero("Outils V10",
              'Calculateurs, convertisseurs, '
              '<span class="v10-or">outils du quotidien</span>',
              "Maintenance industrielle, électricité, unités, "
              "mots de passe, QR code, horloge mondiale, moniteur "
              "système réel. Chaque calcul est historisé.")
        + _alerts(notice, error) + resultat
        + '<div class="v10-grille-2">'
        + _tool_form(csrf, "mtbf", "MTBF / MTTR / disponibilité",
                     [("heures", "Temps de fonctionnement (h)"),
                      ("pannes", "Nombre de pannes"),
                      ("reparation", "Temps total de réparation (h)")])
        + _tool_form(csrf, "trs", "TRS / OEE",
                     [("disponibilite", "Disponibilité (%)"),
                      ("performance", "Performance (%)"),
                      ("qualite", "Qualité (%)")])
        + _tool_form(csrf, "electrique", "Électricité (Ohm, puissances)",
                     [("tension", "Tension (V)"),
                      ("courant", "Courant (A, optionnel)"),
                      ("resistance", "Résistance (Ω, optionnel)"),
                      ("cosphi", "cos φ (défaut 1)")])
        + _convert_form(csrf)
        + _password_form(csrf)
        + _tool_form(csrf, "qr", "QR code (texte ou URL)",
                     [("texte", "Texte / URL à encoder")],
                     texte=True)
        + _tool_form(csrf, "sha256", "Empreinte SHA-256 d'un texte",
                     [("texte", "Texte à hacher")], texte=True)
        + _timer_form(csrf)
        + '<section class="v80-card v10-outil v10-reveal">'
          "<h2>Horloge mondiale</h2><table><thead><tr><th>Ville</th>"
          "<th>Heure</th><th>Date</th><th>Décalage</th></tr></thead>"
          f"<tbody>{horloge}</tbody></table></section>"
        + '<section class="v80-card v10-outil v10-reveal">'
          "<h2>Moniteur système réel</h2><table><tbody>"
          f"{systeme}</tbody></table>"
          "<p>Mesures lues sur la machine qui héberge IMPERIUM OS ; "
          "« inconnu » quand le système ne les expose pas.</p>"
          "</section>"
        + '<section class="v80-card v10-outil v10-reveal">'
          "<h2>Historique des calculs</h2>"
        + (f"<ul>{historique}</ul>" if historique
           else "<p>Aucun calcul pour le moment.</p>")
        + "</section></div>")
    return _wrap(user, csrf, prefs, "Outils V10", body,
                 active="/v10/outils")


def _tool_form(csrf, kind, title, fields, texte=False) -> str:
    """Formulaire d'outil générique (POST /v10/outils)."""
    champs = "".join(
        f'<label>{esc(label)}'
        + (f'<textarea name="{esc(name)}" rows="3" required>'
           "</textarea>" if texte
           else f'<input name="{esc(name)}" inputmode="decimal">')
        + "</label>" for name, label in fields)
    return (
        f'<section class="v80-card v10-outil v10-reveal">'
        f"<h2>{esc(title)}</h2>"
        f'<form method="post" action="/v10/outils" class="v10-form">'
        f'{_csrf(csrf)}<input type="hidden" name="kind" '
        f'value="{esc(kind)}">{champs}'
        '<button class="btn" type="submit">Calculer</button>'
        "</form></section>")


def _convert_form(csrf) -> str:
    """Formulaire convertisseur d'unités industrielles."""
    from .empire101 import CONVERSIONS
    familles = "".join(
        f'<option value="{esc(f)}">{esc(f.capitalize())}</option>'
        for f in list(CONVERSIONS) + ["temperature"])
    unites = sorted({u for table in CONVERSIONS.values()
                     for u in table} | {"°C", "°F", "K"})
    options = "".join(f'<option value="{esc(u)}">{esc(u)}</option>'
                      for u in unites)
    return (
        '<section class="v80-card v10-outil v10-reveal">'
        "<h2>Convertisseur d'unités industrielles</h2>"
        '<form method="post" action="/v10/outils" class="v10-form">'
        f'{_csrf(csrf)}<input type="hidden" name="kind" '
        'value="conversion">'
        f'<label>Famille<select name="famille">{familles}</select>'
        "</label>"
        '<label>Valeur<input name="valeur" inputmode="decimal" '
        "required></label>"
        f'<label>De<select name="de">{options}</select></label>'
        f'<label>Vers<select name="vers">{options}</select></label>'
        '<button class="btn" type="submit">Convertir</button>'
        "</form></section>")


def _password_form(csrf) -> str:
    """Formulaire générateur de mots de passe / phrases secrètes."""
    return (
        '<section class="v80-card v10-outil v10-reveal">'
        "<h2>Générateur de mots de passe</h2>"
        '<form method="post" action="/v10/outils" class="v10-form">'
        f'{_csrf(csrf)}<input type="hidden" name="kind" '
        'value="motdepasse">'
        '<label>Mode<select name="mode">'
        '<option value="motdepasse">Mot de passe</option>'
        '<option value="phrase">Phrase secrète</option></select>'
        "</label>"
        '<label>Longueur / nombre de mots'
        '<input name="longueur" type="number" min="3" max="128" '
        'value="20"></label>'
        '<label>Symboles<input name="symboles" type="checkbox" '
        'value="1"></label>'
        '<button class="btn" type="submit">Générer</button>'
        "</form><p>Généré localement, jamais stocké ni journalisé."
        "</p></section>")


def _timer_form(csrf) -> str:
    """Minuteur de concentration : session journalisée à la fin."""
    return (
        '<section class="v80-card v10-outil v10-reveal">'
        "<h2>Minuteur de concentration</h2>"
        "<p>Choisissez une durée, travaillez, puis journalisez la "
        "session : elle rejoint votre module Concentration et vos "
        "graphiques.</p>"
        '<form method="post" action="/v10/outils" class="v10-form">'
        f'{_csrf(csrf)}<input type="hidden" name="kind" '
        'value="concentration">'
        '<label>Durée (min)<select name="duree">'
        '<option>15</option><option selected>25</option>'
        "<option>45</option><option>60</option><option>90</option>"
        "</select></label>"
        '<label>Sujet<input name="sujet" maxlength="200" '
        'placeholder="Ex. : révision BTS DM12-1"></label>'
        '<button class="btn" type="submit">Journaliser la session'
        "</button></form></section>")


def flashcards_page(user, csrf, prefs, cards, due_count,
                    notice="", error="", deck="") -> str:
    """Flashcards Leitner : création, révision, paquets."""
    today = date.today().isoformat()
    cartes = []
    for card in cards:
        due = card["next_review"] <= today
        cartes.append(
            f'<article class="v10-carte-item v10-reveal">'
            f'<span class="v10-badge {"warn" if due else "ok"}">'
            f'{"À réviser" if due else "Prochaine : " + card["next_review"]}'
            f'</span> <span class="v10-badge">Boîte '
            f'{esc(card["box"])}/5</span> '
            f'<span class="v10-badge">{esc(card["deck"])}</span>'
            f"<h4>{esc(card['question'])}</h4>"
            f"<details><summary>Voir la réponse</summary>"
            f"<p>{esc(card['answer'])}</p></details>"
            f"<p>{esc(card['correct'])}/{esc(card['reviews'])} "
            "bonnes réponses</p>"
            f'<form method="post" action="/v10/flashcards/'
            f'{int(card["id"])}/reviser">{_csrf(csrf)}'
            '<button class="btn" name="correct" value="1" '
            'type="submit">Je savais</button> '
            '<button class="btn ghost" name="correct" value="0" '
            'type="submit">À revoir</button></form>'
            f'<form method="post" action="/v10/flashcards/'
            f'{int(card["id"])}/supprimer">{_csrf(csrf)}'
            '<button class="btn ghost" type="submit">Supprimer'
            "</button></form></article>")
    body = (
        _hero("Flashcards V10",
              'Révision espacée, <span class="v10-or">méthode '
              "Leitner</span>",
              "Parfait pour le BTS : chaque bonne réponse éloigne "
              "la carte (1, 2, 4, 7, 15 jours), chaque erreur la "
              "ramène en boîte 1.")
        + _alerts(notice, error)
        + '<div class="v10-grille">'
        + kpi_card("Cartes", len(cards))
        + kpi_card("À réviser aujourd'hui", due_count)
        + "</div>"
        + '<section class="v80-card v10-outil"><h2>Nouvelle carte'
          "</h2>"
          '<form method="post" action="/v10/flashcards" '
          f'class="v10-form">{_csrf(csrf)}'
          '<label>Paquet<input name="deck" maxlength="80" '
          'placeholder="BTS MSP"></label>'
          '<label class="plein">Question'
          '<input name="question" required maxlength="500"></label>'
          '<label class="plein">Réponse'
          '<textarea name="answer" required rows="3" '
          'maxlength="1000"></textarea></label>'
          '<button class="btn" type="submit">Créer la carte'
          "</button></form></section>"
        + '<section class="v80-card v10-outil"><h2>Filtrer par '
          "paquet</h2>"
          '<form method="get" action="/v10/flashcards" '
          'class="v10-form"><label>Paquet'
          f'<input name="deck" value="{esc(deck)}" '
          'placeholder="BTS MSP"></label>'
          '<button class="btn ghost" type="submit">Filtrer'
          "</button></form></section>"
        + '<section class="v80-card v10-outil"><h2>Mes cartes</h2>'
        + ("".join(cartes) if cartes else
           "<p>Aucune carte pour le moment.</p>")
        + "</section>")
    return _wrap(user, csrf, prefs, "Flashcards V10", body,
                 active="/v10/flashcards")


def calendar_page(user, csrf, prefs, data) -> str:
    """Calendrier unifié du mois, toutes échéances confondues."""
    premier = data["premier"]
    nb_jours = _calendar.monthrange(premier.year, premier.month)[1]
    cellules = []
    for jour_num in range(1, nb_jours + 1):
        jour = premier.replace(day=jour_num)
        items = data["par_jour"].get(jour.isoformat(), [])
        classe = " aujourdhui" if jour == data["aujourdhui"] else ""
        lignes = "".join(
            f'<p>{_badge_status(i["status"])} {esc(i["title"])} '
            f'<a href="/v10/modules/{esc(i["module"])}">'
            f'{esc(MODULES.get(i["module"], {}).get("title", ""))}'
            "</a></p>" for i in items)
        cellules.append(
            f'<article class="v80-card v10-jour{classe} v10-reveal">'
            f'<div class="num">{jour_num}</div>'
            f"<p>{esc(JOURS_FR[jour.weekday()])}</p>{lignes}"
            "</article>")
    prec = (premier.replace(day=1).toordinal() - 1)
    mois_prec = date.fromordinal(prec).replace(day=1)
    mois_suiv = (premier.replace(day=28).toordinal() + 4)
    mois_suiv = date.fromordinal(mois_suiv).replace(day=1)
    body = (
        _hero("Calendrier unifié V10",
              f"{esc(MOIS_FR[premier.month - 1].capitalize())} "
              f'<span class="v10-or">{premier.year}</span>',
              "Toutes les échéances de tous vos modules, un seul "
              "calendrier : factures, rendez-vous, péremptions, "
              "cérémonies, contrôle technique…",
              '<div class="v10-actions">'
              f'<a class="btn ghost" href="/v10/calendrier?annee='
              f'{mois_prec.year}&mois={mois_prec.month}">← Mois '
              "précédent</a>"
              '<a class="btn ghost" href="/v10/calendrier">'
              "Ce mois-ci</a>"
              f'<a class="btn ghost" href="/v10/calendrier?annee='
              f'{mois_suiv.year}&mois={mois_suiv.month}">Mois '
              "suivant →</a></div>")
        + f'<div class="v10-cal">{"".join(cellules)}</div>')
    return _wrap(user, csrf, prefs, "Calendrier unifié V10", body,
                 active="/v10/calendrier")


def semaine_page(user, csrf, prefs, data) -> str:
    """Semaine en un coup d'œil, jour par jour."""
    colonnes = []
    for iso_jour, items in data["par_jour"].items():
        jour = date.fromisoformat(iso_jour)
        colonnes.append(
            '<section class="v80-card v10-colonne v10-reveal">'
            f"<h2>{esc(JOURS_FR[jour.weekday()].capitalize())} "
            f"{jour.day}/{jour.month}</h2>"
            + _item_list(items, csrf, "Rien à échéance.",
                         compact=True)
            + "</section>")
    body = (
        _hero("Vie courante — V10",
              'Votre semaine, <span class="v10-or">en un coup '
              "d'œil</span>",
              "Les 7 prochains jours et tout ce qui y tombe, "
              "modules confondus.")
        + f'<div class="v10-kanban">{"".join(colonnes)}</div>')
    return _wrap(user, csrf, prefs, "Semaine V10", body,
                 active="/v10/aujourdhui")


def kanban_page(user, csrf, prefs, projets) -> str:
    """Kanban visuel des projets personnels."""
    statuts = MODULES["projets"]["statuses"]
    colonnes = []
    for statut in statuts:
        items = [p for p in projets if p["status"] == statut]
        colonnes.append(
            '<section class="v80-card v10-colonne v10-reveal">'
            f"<h2>{esc(statut)} ({len(items)})</h2>"
            + _item_list(items, csrf, "Colonne vide.")
            + "</section>")
    body = (
        _hero("Kanban V10",
              'Projets personnels, <span class="v10-or">en '
              "colonnes</span>",
              "Déplacez chaque projet d'un statut à l'autre "
              "directement sur sa carte.")
        + f'<div class="v10-kanban">{"".join(colonnes)}</div>')
    return _wrap(user, csrf, prefs, "Kanban V10", body,
                 active="/v10/modules")


def eisenhower_page(user, csrf, prefs, quadrants) -> str:
    """Matrice d'Eisenhower sur les éléments ouverts."""
    titres = {
        "faire": ("Faire maintenant",
                  "Urgent et important : échéance ≤ 2 jours, "
                  "priorité ≥ 4."),
        "planifier": ("Planifier",
                      "Important, pas encore urgent : bloquez du "
                      "temps."),
        "deleguer": ("Déléguer / expédier",
                     "Urgent, moins important : vite fait, bien "
                     "fait."),
        "eliminer": ("Éliminer / reporter",
                     "Ni urgent ni important : à questionner."),
    }
    blocs = "".join(
        '<section class="v80-card v10-colonne v10-reveal">'
        f"<h2>{esc(titres[k][0])} ({len(v)})</h2>"
        f"<p>{esc(titres[k][1])}</p>"
        + _item_list(v, csrf, "Rien ici.", compact=True)
        + "</section>"
        for k, v in quadrants.items())
    body = (
        _hero("Matrice d'Eisenhower",
              'Urgent, important, <span class="v10-or">ou ni '
              "l'un ni l'autre</span>",
              "Classement automatique de vos éléments ouverts "
              "selon priorité et échéance.")
        + f'<div class="v10-matrice">{blocs}</div>')
    return _wrap(user, csrf, prefs, "Eisenhower V10", body,
                 active="/v10/modules")


def search_page(user, csrf, prefs, query, results) -> str:
    """Recherche globale dans tous les modules V10."""
    body = (
        _hero("Recherche globale V10",
              'Tout retrouver, <span class="v10-or">partout</span>',
              "Titre, détail, notes et catégories de vos 44 modules, "
              "en une seule recherche.")
        + '<section class="v80-card v10-outil">'
          '<form method="get" action="/v10/recherche" '
          'class="v10-form"><label class="plein">Rechercher'
          f'<input name="q" value="{esc(query)}" '
          'placeholder="Ex. : courroie, anniversaire, DM12-1">'
          '</label><button class="btn" type="submit">Chercher'
          "</button></form></section>"
        + '<section class="v80-card v10-outil">'
          f"<h2>{len(results)} résultat(s)</h2>"
        + _item_list(results, csrf,
                     "Aucun résultat. Essayez un mot plus court."
                     if query else "Tapez un mot pour chercher "
                     "dans tous vos modules.", compact=True)
        + "</section>")
    return _wrap(user, csrf, prefs, "Recherche V10", body,
                 active="/v10/modules")


def report_page(user, csrf, prefs, data) -> str:
    """Rapport hebdomadaire / revue du soir, imprimable."""
    body = (
        _hero("Rapport hebdomadaire V10",
              'La semaine écoulée, <span class="v10-or">la '
              "semaine à venir</span>",
              "Revue du soir ou bilan du dimanche : ce qui a été "
              "fait, ce qui traîne, ce qui arrive. Imprimable "
              "(Ctrl+P), la navigation disparaît à l'impression.",
              '<div class="v10-actions">'
              '<a class="btn ghost" href="/v10/aujourdhui">'
              "Retour à Aujourd'hui</a>"
              '<a class="btn ghost" href="/v10/rapport/export.csv">'
              "Exporter en CSV</a></div>")
        + '<div class="v10-grille">'
        + kpi_card("Faits (7 jours)", len(data["faits"]))
        + kpi_card("En retard", len(data["retards"]))
        + kpi_card("À venir (7 jours)", len(data["avenir"]))
        + kpi_card("Série d'habitudes",
                   f"{data['serie_habitudes']} j")
        + "</div>"
        + '<div class="v10-grille-2">'
        + '<section class="v80-card v10-outil v10-reveal">'
          "<h2>Fait cette semaine</h2>"
        + _item_list(data["faits"], csrf,
                     "Rien de coché cette semaine.", compact=True)
        + "</section>"
        + '<section class="v80-card v10-outil v10-reveal">'
          "<h2>En retard</h2>"
        + _item_list(data["retards"], csrf, "Aucun retard.",
                     compact=True)
        + "</section>"
        + '<section class="v80-card v10-outil v10-reveal">'
          "<h2>Les 7 prochains jours</h2>"
        + _item_list(data["avenir"], csrf, "Semaine libre.",
                     compact=True)
        + "</section></div>")
    return _wrap(user, csrf, prefs, "Rapport hebdomadaire V10",
                 body, active="/v10/aujourdhui")


def prefs_page(user, csrf, prefs, notice="", error="") -> str:
    """Thèmes, accessibilité et widgets V10, persistés par compte."""
    themes = "".join(
        f'<label><input type="radio" name="theme_v10" '
        f'value="{esc(k)}"'
        f'{" checked" if prefs.get("theme_v10") == k else ""}> '
        f"{esc(v)}</label>" for k, v in THEMES_V10.items())
    widgets_actifs = prefs.get("widgets", "").split(",")

    def select(name, options, actuel):
        return (f'<select name="{esc(name)}">' + "".join(
            f'<option value="{esc(v)}"'
            f'{" selected" if v == actuel else ""}>{esc(l)}'
            "</option>" for v, l in options) + "</select>")

    body = (
        _hero("Préférences V10",
              'Le logiciel à <span class="v10-or">votre goût</span>',
              "Thème, taille de texte, mouvement, contraste et "
              "widgets de graphiques : tout est enregistré sur "
              "votre compte.")
        + _alerts(notice, error)
        + '<section class="v80-card v10-outil">'
          '<form method="post" action="/v10/preferences" '
          f'class="v10-form">{_csrf(csrf)}'
          f'<fieldset class="plein"><legend>Thème V10</legend>'
          f"{themes}</fieldset>"
          "<label>Taille du texte"
        + select("text_size",
                 (("normal", "Normale"), ("grand", "Grande"),
                  ("tres-grand", "Très grande")),
                 prefs.get("text_size"))
        + "</label><label>Animations"
        + select("motion",
                 (("auto", "Effets spéciaux activés"),
                  ("reduire", "Mouvement réduit")),
                 prefs.get("motion"))
        + "</label><label>Contraste"
        + select("contrast",
                 (("normal", "Normal"), ("renforce", "Renforcé")),
                 prefs.get("contrast"))
        + "</label><label>Densité"
        + select("density",
                 (("normale", "Normale"), ("compacte", "Compacte")),
                 prefs.get("density"))
        + '</label><label class="plein">Widgets graphiques '
          "(ordre : activite, echeances, modules, habitudes, "
          "statuts)"
          f'<input name="widgets" value="{esc(prefs.get("widgets", ""))}">'
          "</label>"
          '<button class="btn" type="submit">Enregistrer'
          "</button></form></section>")
    return _wrap(user, csrf, prefs, "Préférences V10", body,
                 active="/v10/preferences")


def nouveautes_page(user, csrf, prefs) -> str:
    """La liste complète et honnête des nouveautés V10."""
    lignes = "".join(
        f'<li class="v10-reveal"><span class="v10-badge">'
        f"{i + 1}</span> {esc(feature)}</li>"
        for i, feature in enumerate(FEATURES))
    body = (
        _hero("Nouveautés V10 — Édition souveraine",
              f'{len(FEATURES)} nouveautés, '
              f'<span class="v10-or">toutes fonctionnelles</span>',
              "Demandées par Sa Majesté le 14 décembre au soir : "
              "50 nouveautés minimum, des systèmes de vie courante "
              "en plus, une refonte graphique totale et des effets "
              "spéciaux. Voici la liste, une à une.")
        + '<section class="v80-card v10-outil">'
          f"<ol>{lignes}</ol></section>")
    return _wrap(user, csrf, prefs, "Nouveautés V10", body,
                 active="/v10/modules")


def demarrage_page(user, csrf, prefs, data, notice="",
                   error="") -> str:
    """Mise en route guidée V10 : étapes cochées par les faits."""
    etapes = [
        ("Créer votre premier élément de vie courante",
         data["premier_element"], "/v10/modules",
         f"{data['total']} élément(s) suivi(s)"),
        ("Suivre vos habitudes",
         data["habitudes"], "/v10/modules/habitudes",
         f"{data['nb_habitudes']} habitude(s)"),
        ("Créer vos flashcards (BTS, langues…)",
         data["flashcards"], "/v10/flashcards",
         f"{data['nb_cartes']} carte(s)"),
        ("Choisir votre thème V10",
         data["theme"], "/v10/preferences",
         "Obsidienne, Ivoire, Émeraude ou Saphir"),
        ("Ouvrir votre page Aujourd'hui chaque matin",
         data["premier_element"], "/v10/aujourdhui",
         "Retards, échéances, routines en un coup d'œil"),
        ("Sceller la version finale quand l'audit est propre",
         False, "/v10/audit",
         "Acte de souveraineté, EMPEREUR seul"),
    ]
    lignes = "".join(
        '<article class="v10-carte-item v10-reveal">'
        f'<span class="v10-badge {"ok" if fait else "warn"}">'
        f'{"Fait" if fait else "À faire"}</span>'
        f"<h4>{esc(titre)}</h4><p>{esc(note)}</p>"
        f'<a class="btn ghost" href="{esc(lien)}">Ouvrir</a>'
        "</article>"
        for titre, fait, lien, note in etapes)
    body = (
        _hero("Mise en route V10",
              'Votre logiciel utile, '
              '<span class="v10-or">en cinq minutes</span>',
              "Chaque étape se coche toute seule quand le fait est "
              "réel. Le pack de démarrage installe des modèles de "
              "routines, habitudes, maison et courses dans vos "
              "modules encore vides — modifiables et supprimables.")
        + _alerts(notice, error)
        + '<section class="v80-card v10-outil">'
          '<form method="post" action="/v10/demarrage/pack">'
        + _csrf(csrf)
        + '<button class="btn" type="submit">Installer le pack '
          "de démarrage vie courante</button></form></section>"
        + f'<div class="v10-grille">{lignes}</div>')
    return _wrap(user, csrf, prefs, "Mise en route V10", body,
                 active="/v10/aujourdhui")


def mur_page(user, csrf, prefs, data, brief) -> str:
    """Mode mural : la journée en très grand, pour écran secondaire."""
    jour = date.fromisoformat(data["date"])
    body = (
        '<meta http-equiv="refresh" content="300">'
        + _hero("Mode mural V10 — rafraîchi toutes les 5 minutes",
                f'{esc(JOURS_FR[jour.weekday()].capitalize())} '
                f'{jour.day} {esc(MOIS_FR[jour.month - 1])} — '
                '<span class="v10-or">votre journée</span>',
                " ".join(brief["phrases"]))
        + '<div class="v10-grille">'
        + kpi_card("Échéances du jour", len(data["echeances_jour"]))
        + kpi_card("En retard", len(data["en_retard"]))
        + kpi_card("Faits aujourd'hui", data["faits_aujourdhui"])
        + kpi_card("Série d'habitudes",
                   f"{data['serie_habitudes']} j")
        + kpi_card("Cartes à réviser", data["cartes_dues"])
        + "</div>"
        + '<section class="v80-card v10-outil v10-reveal">'
          "<h2>À faire aujourd'hui</h2>"
        + _item_list(data["echeances_jour"] + data["en_retard"],
                     csrf, "Rien à échéance. Journée libre.",
                     compact=True)
        + "</section>"
        + '<div class="v10-actions">'
          '<a class="btn ghost" href="/v10/aujourdhui">'
          "Retour à Aujourd'hui</a></div>")
    return _wrap(user, csrf, prefs, "Mode mural V10", body,
                 active="/v10/aujourdhui")
