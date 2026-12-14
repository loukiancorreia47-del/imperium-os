"""Pages V10 d'IMPERIUM OS — centre final « Le Trône achevé ».

Même contrat que les vues V8 : corps de page HTML (layout par
web.py), échappement systématique, aucune ressource externe, aucun
attribut ``style`` (CSP stricte), français avec vouvoiement,
formulaires POST avec jeton CSRF. Direction artistique héritée
« Obsidienne & or liquide » : héros, cartes verre, jauge de score.

Tout ce qui s'affiche ici vient de ``empire100`` : compteurs lus en
base, audit mesuré, sceaux chaînés. Rien n'est décoratif au point
de mentir : un score bas s'affiche bas, un bloqueur se nomme.
"""
from __future__ import annotations

from .views import esc
from .views80_design import (alert80, badge80, card80, gauge80, hero,
                             link_button, section_head, stat_card,
                             table80)

NAV100 = (
    ("/v10", "Centre final"),
    ("/v10/audit", "Audit de préparation"),
    ("/v10/sceaux", "Sceaux de version"),
    ("/v10/manifeste", "Manifeste final"),
)

# Les générations couronnées par la V10 : liens réels, tous branchés.
GENERATIONS = (
    ("/dashboard", "Salle de contrôle", "Le quotidien de l'Empire"),
    ("/chat", "Parler à 7874", "Ollama local, repli étiqueté"),
    ("/v80", "Atelier graphique V8", "Obsidienne & or liquide, 3D"),
    ("/v75", "Centre V7.5", "Notifications, signatures, délégations"),
    ("/v70", "Centre V7", "Autonomie, ordonnanceur, rapports"),
    ("/v65", "Centre V6.5", "Intelligence locale, Empire 3D"),
    ("/v60", "Centre V6", "Favoris, commentaires, import guidé"),
    ("/v55", "Centre V5.5", "Messagerie, fichiers, documents riches"),
    ("/v5", "Centre V5", "Objectifs, maintenance, calendrier"),
    ("/3d", "Empire en 3D", "Globe, hiérarchie, 150 règnes"),
    ("/securite", "Audit de sécurité", "Score sans faux vert"),
    ("/aide", "Guide impérial", "Chaque module, pas à pas"),
)

_STATUS_BADGE = {"OK": ("Conforme", "ok"),
                 "ATTENTION": ("Attention", "warn"),
                 "BLOQUANT": ("Bloquant", "err")}


def _alerts(notice="", error=""):
    """Alertes de page : erreur annoncée, confirmation discrète."""
    html = ""
    if error:
        html += alert80(error, "err")
    if notice:
        html += alert80(notice, "ok")
    return html


def _csrf(csrf):
    """Champ caché du jeton CSRF, échappé."""
    return f'<input type="hidden" name="csrf" value="{esc(csrf)}">'


def _subnav(current):
    """Sous-navigation V10 avec page courante annoncée."""
    links = "".join(
        f'<a class="v80-sousnav-lien" href="{esc(path)}"'
        f'{" aria-current=\"page\"" if path == current else ""}>'
        f'{esc(label)}</a>'
        for path, label in NAV100)
    return (f'<nav class="v80-sousnav" aria-label="Sections V10">'
            f'{links}</nav>')


def _score_kind(score):
    """Couleur de jauge selon le score : le texte reste l'information."""
    if score >= 90:
        return "ok"
    if score >= 70:
        return "warn"
    return "err"


def _checks_table(checks):
    """Tableau des contrôles d'audit : statut, preuve, action."""
    rows = []
    for check in checks or []:
        label, kind = _STATUS_BADGE.get(check.get("statut"),
                                        (str(check.get("statut")), "neutre"))
        action = check.get("action") or ""
        lien = check.get("lien") or ""
        action_txt = action
        if action and lien:
            action_txt = f"{action} — {lien}"
        rows.append((check.get("titre", ""), label,
                     check.get("detail", ""), action_txt or "—"))
    return table80("Contrôles de préparation V10",
                   ("Contrôle", "Statut", "Preuve mesurée", "Action"),
                   rows, "Aucun contrôle à afficher.")


def _audit_summary(report):
    """Résumé d'audit : jauge de score et compteurs de statuts."""
    score = int(report.get("score") or 0)
    return (
        gauge80("Score de préparation", score,
                f"{score} / 100", _score_kind(score))
        + "<p>"
        + badge80(f"{report.get('blockers', 0)} bloqueur(s)",
                  "err" if report.get("blockers") else "ok")
        + " "
        + badge80(f"{report.get('warnings', 0)} attention(s)",
                  "warn" if report.get("warnings") else "ok")
        + " "
        + badge80(f"Version v{report.get('version', '')}", "or")
        + " "
        + badge80(f"Schéma v{report.get('schema_version', '')}",
                  "neutre")
        + "</p>"
        "<p>Le score part de 100 : chaque bloqueur retire 25 points, "
        "chaque attention 5. Aucun point n'est offert, aucun défaut "
        "n'est caché sous le tapis impérial.</p>")


def hub_page(user, csrf, counters, report, chain, notice="",
             error=""):
    """Centre final /v10 : héros, compteurs réels, état de préparation."""
    counters = counters or {}
    report = report or {}
    stats = "".join((
        stat_card("Décisions validées",
                  counters.get("decisions_validees", 0),
                  "au registre impérial", delay=1),
        stat_card("Documents d'archives",
                  counters.get("documents_archives", 0),
                  "dans les 12 catégories", delay=2),
        stat_card("Comptes actifs", counters.get("comptes_actifs", 0),
                  f"{counters.get('sessions_actives', 0)} session(s) "
                  "active(s)", delay=3),
        stat_card("Sceaux de version", counters.get("sceaux", 0),
                  (chain or {}).get("detail", ""), delay=4),
    ))
    actions = (link_button("Aujourd'hui — vie courante",
                           "/v10/aujourdhui", "or")
               + link_button("44 modules vie & Empire",
                             "/v10/modules", "verre")
               + link_button("Outils & calculateurs", "/v10/outils",
                             "verre")
               + link_button("Graphiques", "/v10/graphiques", "verre")
               + link_button("Audit de préparation", "/v10/audit",
                             "verre"))
    parts = [_alerts(notice, error), _subnav("/v10"),
             hero("IMPERIUM OS V10 — version finale",
                  "Le Trône", "achevé",
                  "Édition souveraine : toutes les générations "
                  "réunies, plus 78 nouveautés — 44 modules de vie "
                  "courante et d'Empire, outils industriels, "
                  "flashcards, graphiques sur données réelles, "
                  "refonte graphique totale et effets spéciaux. "
                  "Un logiciel utile tous les jours, puis scellé "
                  "comme version finale.",
                  actions, stats)]
    parts.append(
        '<hr class="v80-filet"><div class="v80 v80-grid">'
        + card80("État de préparation", _audit_summary(report),
                 kicker="Audit mesuré, à l'instant", delay=1)
        + card80("Ce que la V10 prouve",
                 "<p>Intégrité de la base, clés étrangères, souverain "
                 "unique, double authentification, sauvegarde "
                 "récente, décisions en attente nommées, maintenance "
                 "en retard, espace disque, liaison 7874. Chaque "
                 "contrôle affiche sa preuve et l'action qui le "
                 "répare.</p><p>Quand il ne reste aucun bloqueur, "
                 "vous pouvez sceller la version : le sceau est "
                 "chaîné par hachage au précédent, infalsifiable "
                 "sans détection.</p>",
                 kicker="Boss de fin, utile tous les jours", delay=2)
        + "</div>")
    generations = "".join(
        card80(title, f"<p>{esc(note)}</p>"
               + link_button("Ouvrir", path, "verre"),
               kicker="Génération couronnée", delay=(index % 4) + 1)
        for index, (path, title, note) in enumerate(GENERATIONS))
    parts.append('<hr class="v80-filet">'
                 + section_head("Tout l'Empire, un seul centre",
                                "Les générations réunies",
                                "Chaque centre reste à sa place et "
                                "fonctionne comme avant ; la V10 les "
                                "relie et les surveille.")
                 + f'<div class="v80 v80-grid">{generations}</div>')
    return "".join(parts)


def audit_page(user, csrf, report, can_audit=False, can_seal=False,
               notice="", error=""):
    """Page /v10/audit : rapport complet, historiser, sceller."""
    report = report or {}
    forms = ""
    if can_audit:
        forms += (
            '<form method="post" action="/v10/audit/historiser">'
            + _csrf(csrf)
            + '<button class="v80-btn v80-btn-verre" type="submit">'
              "Historiser cet audit</button></form>")
    if can_seal:
        if report.get("blockers"):
            forms += (
                "<p>Le scellement est fermé tant qu'un bloqueur "
                "subsiste. Réparez ce qui est nommé ci-dessous, "
                "puis revenez sceller.</p>")
        else:
            forms += (
                '<form method="post" action="/v10/sceaux/sceller">'
                + _csrf(csrf)
                + '<button class="v80-btn v80-btn-or" type="submit">'
                  "Sceller la version finale</button></form>"
                  "<p>Acte de souveraineté : un audit frais est "
                  "relancé au moment du scellement, et le sceau est "
                  "chaîné par hachage au précédent.</p>")
    body = (
        _alerts(notice, error) + _subnav("/v10/audit")
        + section_head("IMPERIUM OS V10 — audit de préparation",
                       "Prêt à régner, preuves à l'appui",
                       "Chaque contrôle est mesuré sur votre base "
                       "réelle, à l'instant où vous lisez cette page.",
                       level=1)
        + '<div class="v80 v80-grid">'
        + card80("Score de préparation", _audit_summary(report),
                 kicker="Transparent, sans faux vert", delay=1)
        + card80("Actes possibles", forms or
                 "<p>Votre rôle peut lire cet audit ; l'historisation "
                 "et le scellement demandent un rôle supérieur.</p>",
                 kicker="Historiser, puis sceller", delay=2)
        + "</div>"
        + _checks_table(report.get("checks")))
    return body


def seals_page(user, csrf, history, chain, can_seal=False,
               notice="", error=""):
    """Page /v10/sceaux : historique des audits et sceaux chaînés."""
    rows = []
    for entry in history or []:
        rows.append((
            f"n°{entry.get('id', '')}",
            str(entry.get("created_at", ""))[:19].replace("T", " "),
            entry.get("created_by_name", ""),
            f"v{entry.get('app_version', '')}",
            f"{entry.get('score', '')} / 100",
            "Sceau" if entry.get("sealed") else "Audit",
            (str(entry.get("seal_hash") or "")[:16] + "…")
            if entry.get("seal_hash") else "—",
        ))
    chain = chain or {}
    verdict = badge80("Chaîne intacte" if chain.get("ok")
                      else "Chaîne à examiner",
                      "ok" if chain.get("ok") else "err")
    seal_form = ""
    if can_seal:
        seal_form = (
            '<form method="post" action="/v10/sceaux/sceller">'
            + _csrf(csrf)
            + '<button class="v80-btn v80-btn-or" type="submit">'
              "Sceller la version finale</button></form>"
              "<p>Un audit frais précède toujours le sceau ; un "
              "bloqueur le refuse net.</p>")
    return (
        _alerts(notice, error) + _subnav("/v10/sceaux")
        + section_head("IMPERIUM OS V10 — sceaux de version",
                       "L'histoire des scellements",
                       "Chaque sceau est chaîné au précédent par "
                       "hachage SHA-256 : modifier un ancien sceau "
                       "casse la chaîne, et cette page le dit.",
                       level=1)
        + '<div class="v80 v80-grid">'
        + card80("Vérification de la chaîne",
                 f"<p>{verdict}</p><p>{esc(chain.get('detail', ''))}"
                 "</p>", kicker="Recalculée à l'instant", delay=1)
        + card80("Nouveau sceau", seal_form or
                 "<p>Seul l'EMPEREUR scelle la version finale.</p>",
                 kicker="Acte de souveraineté", delay=2)
        + "</div>"
        + table80("Historique des audits et sceaux V10",
                  ("N°", "Date (UTC)", "Par", "Version", "Score",
                   "Nature", "Empreinte"),
                  rows,
                  "Aucun audit historisé pour le moment. Lancez "
                  "l'audit de préparation pour commencer."))


def manifest_page(user, csrf, can_export=False, verdict=None,
                  notice="", error=""):
    """Page /v10/manifeste : exporter et revérifier le manifeste final."""
    export_block = ""
    if can_export:
        export_block = (
            '<form method="post" action="/v10/manifeste/exporter">'
            + _csrf(csrf)
            + '<button class="v80-btn v80-btn-or" type="submit">'
              "Exporter le manifeste final (JSON)</button></form>"
              "<p>Liste blanche stricte : version, schéma, "
              "compteurs agrégés, audit et dernier sceau. Aucun mot "
              "de passe, aucun jeton, aucun contenu de document.</p>")
    else:
        export_block = ("<p>Seul l'EMPEREUR exporte le manifeste "
                        "final. La revérification, elle, est ouverte "
                        "à votre rôle.</p>")
    verdict_html = ""
    if verdict:
        verdict_html = alert80(
            f"{verdict.get('detail', '')} "
            f"(version du manifeste : v{verdict.get('version', '?')})",
            "ok" if verdict.get("ok") else "err")
    return (
        _alerts(notice, error) + _subnav("/v10/manifeste")
        + section_head("IMPERIUM OS V10 — manifeste final",
                       "La preuve portable de l'Empire",
                       "Un fichier JSON qui dit ce que contient "
                       "votre installation, sans rien révéler de "
                       "sensible, et dont l'empreinte prouve qu'il "
                       "n'a pas été retouché.",
                       level=1)
        + verdict_html
        + '<div class="v80 v80-grid">'
        + card80("Exporter", export_block,
                 kicker="Empreinte SHA-256 embarquée", delay=1)
        + card80("Revérifier un manifeste",
                 '<form method="post" action="/v10/manifeste/verifier">'
                 + _csrf(csrf)
                 + '<label for="manifeste">Collez le contenu du '
                   "manifeste JSON</label>"
                   '<textarea id="manifeste" name="manifeste" '
                   'rows="10" required></textarea>'
                   '<button class="v80-btn v80-btn-verre" '
                   'type="submit">Revérifier l\'empreinte</button>'
                   "</form>"
                   "<p>La moindre modification après export casse "
                   "l'empreinte : c'est exactement ce qu'on veut "
                   "prouver.</p>",
                 kicker="256 Kio maximum", delay=2)
        + "</div>")
