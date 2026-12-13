"""Pages V6.5 d'IMPERIUM OS — suggestions de 7874, résumés extractifs,
recherche sémantique locale, récurrences, rappels, tableaux par rôle,
bureau de l'Empereur, présentation plein écran.

Même contrat que views60 : corps de page HTML (layout par web.py),
échappement systématique via esc(), aucune ressource externe, français
avec vouvoiement, états vides explicites. Seule exception :
``presentation_page`` retourne un document HTML autonome complet
(CSS/JS inline) pour le plein écran.

Expérience : raccourcis clavier documentés et dictée/lecture vocale
via Web Speech API, en fragment JS inline (``experience_assets``),
avec repli honnête affiché si le navigateur ne les prend pas en
charge. Aucune donnée utilisateur n'est interpolée dans le JS : il ne
lit que le DOM déjà échappé.

En clair : les pages qui proposent, résument, cherchent et rappellent — 7874 propose, l'utilisateur décide.
"""
from __future__ import annotations

from .empire65 import FREQUENCIES, PRIORITIES, TARGET_KINDS, WEEKDAYS_FR
from .hardening80 import safe_href80
from .views import esc

SEVERITY_LABELS = {"critique": "Critique", "haute": "Haute",
                   "normale": "Normale", "basse": "Basse"}
KIND_LABELS = {"tache": "Tâche", "maintenance": "Maintenance",
               "objectif": "Objectif", "decision": "Décision",
               "document": "Document", "notification": "Notification",
               "evenement": "Événement", "action": "Action en attente",
               "inbox": "Boîte de réception", "note": "Note"}
TARGET_LABELS = {"tache": "Tâche", "maintenance": "Intervention de "
                 "maintenance", "rapport": "Tâche de rapport"}

SHORTCUTS = (
    ("?", "Afficher ou masquer l'aide des raccourcis"),
    ("/", "Placer le curseur dans la recherche de la page"),
    ("g puis a", "Accueil V6.5"),
    ("g puis s", "Suggestions de 7874"),
    ("g puis r", "Rappels intelligents"),
    ("g puis t", "Tableau de bord de votre rôle"),
    ("g puis b", "Bureau de l'Empereur"),
    ("g puis p", "Présentation plein écran du rapport"),
    ("← / →", "Présentation : section précédente / suivante"),
    ("Espace", "Présentation : section suivante"),
    ("Début / Fin", "Présentation : première / dernière section"),
    ("f", "Présentation : basculer le plein écran"),
    ("Échap", "Présentation : quitter le plein écran, puis revenir"),
)

# Fragment JS inline : raccourcis + Web Speech. Statique, sans donnée
# utilisateur interpolée. Replis honnêtes si API absente.
_EXPERIENCE_JS = """
<script nonce="__IMPERIUM_CSP_NONCE__">
(function () {
  "use strict";
  function typingTarget(el) {
    return el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" ||
      el.tagName === "SELECT" || el.isContentEditable);
  }
  var help = document.getElementById("v65-shortcuts");
  var pendingG = false, gTimer = null;
  var routes = {a: "/v65", s: "/v65/suggestions", r: "/v65/rappels",
    t: "/v65/tableau", b: "/v65/bureau", p: "/v65/presentation"};
  document.addEventListener("keydown", function (event) {
    if (event.ctrlKey || event.metaKey || event.altKey) { return; }
    if (typingTarget(event.target)) { return; }
    if (event.key === "?") {
      if (help) { help.hidden = !help.hidden; }
      event.preventDefault(); return;
    }
    if (event.key === "/") {
      var field = document.querySelector("[data-search-input]") ||
        document.querySelector("input[name='q']");
      if (field) { field.focus(); event.preventDefault(); }
      return;
    }
    if (pendingG) {
      pendingG = false;
      if (gTimer) { clearTimeout(gTimer); }
      var target = routes[(event.key || "").toLowerCase()];
      if (target) { window.location.href = target; event.preventDefault(); }
      return;
    }
    if ((event.key || "").toLowerCase() === "g") {
      pendingG = true;
      gTimer = setTimeout(function () { pendingG = false; }, 1200);
    }
  });
  function status(button, message) {
    var zone = button.parentElement.querySelector("[data-speech-status]");
    if (zone) { zone.textContent = message; }
  }
  document.querySelectorAll("[data-speak]").forEach(function (button) {
    button.addEventListener("click", function () {
      if (!("speechSynthesis" in window)) {
        status(button, "Lecture vocale non prise en charge par votre " +
          "navigateur : le texte reste affiché ci-dessus.");
        return;
      }
      var source = document.getElementById(button.getAttribute("data-speak"));
      var text = source ? (source.value || source.textContent || "") : "";
      if (!text.trim()) {
        status(button, "Rien à lire pour le moment.");
        return;
      }
      window.speechSynthesis.cancel();
      var utterance = new SpeechSynthesisUtterance(text.trim());
      utterance.lang = "fr-FR";
      window.speechSynthesis.speak(utterance);
      status(button, "Lecture en cours…");
    });
  });
  document.querySelectorAll("[data-dictate]").forEach(function (button) {
    button.addEventListener("click", function () {
      var Recognition = window.SpeechRecognition ||
        window.webkitSpeechRecognition;
      if (!Recognition) {
        status(button, "Dictée vocale non prise en charge par votre " +
          "navigateur : vous pouvez taper votre texte.");
        return;
      }
      var field = document.getElementById(
        button.getAttribute("data-dictate"));
      if (!field) { return; }
      var recognition = new Recognition();
      recognition.lang = "fr-FR";
      recognition.interimResults = false;
      recognition.onresult = function (event) {
        var transcript = event.results[0][0].transcript;
        field.value = (field.value ? field.value + " " : "") + transcript;
        status(button, "Dictée ajoutée au champ.");
      };
      recognition.onerror = function () {
        status(button, "Dictée interrompue : vérifiez votre micro, " +
          "s'il vous plaît.");
      };
      status(button, "Je vous écoute… parlez, s'il vous plaît.");
      recognition.start();
    });
  });
})();
</script>
"""


def experience_assets():
    """Aide raccourcis (masquée, touche « ? ») + JS inline V6.5."""
    rows = "".join(
        f"<tr><th scope=\"row\"><kbd>{esc(keys)}</kbd></th>"
        f"<td>{esc(label)}</td></tr>" for keys, label in SHORTCUTS)
    return (
        '<section id="v65-shortcuts" class="card" hidden '
        'aria-label="Raccourcis clavier">'
        "<h2>Raccourcis clavier</h2>"
        "<p class=\"muted\">Ils sont inactifs pendant que vous tapez "
        "dans un champ. Appuyez sur <kbd>?</kbd> pour masquer cette "
        "aide.</p>"
        f"<table><tbody>{rows}</tbody></table></section>"
        + _EXPERIENCE_JS)


def _alerts(notice="", error=""):
    html = ""
    if error:
        html += f'<div class="alert err" role="alert">{esc(error)}</div>'
    if notice:
        html += f'<div class="alert ok" role="status">{esc(notice)}</div>'
    return html


def _csrf(csrf):
    return f'<input type="hidden" name="csrf" value="{esc(csrf)}">'


def _head(kicker, title, sub, notice="", error=""):
    return (f'<div class="kicker">{esc(kicker)}</div><h1>{esc(title)}</h1>'
            f'<p class="sub">{esc(sub)}</p>' + _alerts(notice, error))


def _safe_link(link):
    # V8 (D2) : liste blanche unique safe_href80 (antislash refusé).
    return safe_href80(str(link or "")) or "/v65"


def _badge(text):
    # Les appelants passent tantôt la clé ("critique"), tantôt le
    # libellé affiché ("Critique") : comparer en minuscules, sinon
    # tout badge de suggestion retombait en gris neutre.
    cls = {"critique": "err-b", "haute": "warn", "normale": "info",
           "basse": "muted-b"}.get(str(text).lower(), "muted-b")
    return f'<span class="badge {cls}">{esc(text)}</span>'


def _speech_buttons(speak_id="", dictate_id=""):
    buttons = ""
    if speak_id:
        buttons += (f'<button type="button" class="btn ghost small" '
                    f'data-speak="{esc(speak_id)}">Écouter</button> ')
    if dictate_id:
        buttons += (f'<button type="button" class="btn ghost small" '
                    f'data-dictate="{esc(dictate_id)}">Dicter</button> ')
    if not buttons:
        return ""
    return (f'<p class="actions">{buttons}'
            '<span class="muted" data-speech-status aria-live="polite">'
            "</span></p>")


# --------------------------------------------------------------------- hub
def hub_page(user, csrf, summary, notice="", error=""):
    """Page d'accueil V6.5 : cartes vers chaque outil, compteurs réels."""
    cards = [
        ("/v65/suggestions", "Suggestions de 7874",
         "Échéances, maintenance, objectifs stagnants, décisions en "
         "attente : déterministe et sourcé."),
        ("/v65/resume", "Résumés extractifs",
         "L'essentiel d'une fiche longue, mot pour mot, sans IA."),
        ("/v65/recherche", "Recherche sémantique locale",
         "Embeddings Ollama sur cette machine, repli lexical honnête."),
        ("/v65/recurrences", "Planification récurrente",
         "Tâches, maintenance et rapports quotidiens, hebdomadaires "
         "ou mensuels."),
        ("/v65/rappels", "Rappels intelligents",
         "Regroupés, priorisés, sans doublon."),
        ("/v65/tableau", "Tableau de bord de votre rôle",
         "Vos widgets selon vos permissions réelles."),
        ("/v65/presentation", "Présentation du rapport",
         "Plein écran, navigation au clavier."),
    ]
    if getattr(user, "role", "") == "EMPEREUR":
        cards.insert(6, ("/v65/bureau", "Bureau de l'Empereur",
                         "Vos widgets enrichis, Votre Majesté."))
    cards_html = "".join(
        f'<article class="card"><h2><a href="{esc(path)}">{esc(label)}'
        f'</a></h2><p>{esc(detail)}</p></article>'
        for path, label, detail in cards)
    return (
        _head("Expérience et intelligence V6.5", "Centre V6.5",
              "7874 vous propose, vous décidez. Appuyez sur ? pour "
              "les raccourcis clavier.", notice, error)
        + f'<p class="muted">Votre rôle : {esc(summary.get("role", ""))}'
          f' — {esc(summary.get("suggestions", 0))} suggestion(s), '
          f'{esc(summary.get("rappels", 0))} rappel(s), '
          f'{esc(summary.get("recurrences", 0))} récurrence(s) '
          "active(s).</p>"
        + f'<div class="grid">{cards_html}</div>'
        + experience_assets())


# --------------------------------------------------------------- suggestions
def suggestions_page(user, csrf, suggestions, notice="", error=""):
    """Suggestions de 7874, chacune avec sa source et son lien sûr."""
    if suggestions:
        items = "".join(
            '<article class="card">'
            f'<h2>{esc(s["title"])} '
            f'{_badge(SEVERITY_LABELS.get(s["severity"], s["severity"]))}'
            "</h2>"
            f'<p>{esc(s["detail"])}</p>'
            f'<p class="muted">Source : {esc(s["source_table"])} '
            f'#{esc(s["source_id"])} — score {esc(s["score"])}/100'
            + (f' — échéance {esc(s["due"])}' if s.get("due") else "")
            + "</p>"
            f'<p class="actions"><a class="btn ghost small" '
            f'href="{esc(_safe_link(s["link"]))}">{esc(s["action"])}'
            "</a></p></article>"
            for s in suggestions)
        body = f'<div class="grid">{items}</div>'
    else:
        body = ('<p class="empty">Aucune suggestion pour le moment : '
                "rien d'urgent dans vos données réelles. Tout est en "
                "ordre.</p>")
    return (
        _head("Suggestions de 7874", "Ce qui mérite votre attention",
              "Calcul déterministe sur vos données réelles, chaque "
              "suggestion cite sa source. Rien n'est inventé.",
              notice, error)
        + body + experience_assets())


# ------------------------------------------------------------------- résumé
def summary_page(user, csrf, result=None, text="", notice="", error=""):
    """Formulaire de résumé extractif et résultat, lecture vocale incluse."""
    result_html = ""
    if result:
        title = result.get("title") or "Votre texte"
        source = result.get("source") or "texte fourni"
        result_html = (
            '<article class="card"><h2>'
            f'{esc(title)}</h2>'
            f'<p class="muted">{esc(result["label"])} — source : '
            f'{esc(source)} — {esc(result["sentence_count"])} phrase(s), '
            f'{esc(result["word_count"])} mot(s) dans l\'original.</p>'
            f'<p id="v65-summary-text">{esc(result["summary"])}</p>'
            + _speech_buttons(speak_id="v65-summary-text")
            + "</article>")
    return (
        _head("Résumés extractifs", "L'essentiel, mot pour mot",
              "Sans IA : les phrases les plus significatives sont "
              "extraites telles quelles et étiquetées extractives.",
              notice, error)
        + '<form method="post" action="/v65/resume" class="card">'
        + _csrf(csrf)
        + '<label for="v65-text">Texte à résumer</label>'
          f'<textarea id="v65-text" name="text" rows="8" '
          f'maxlength="200000">{esc(text)}</textarea>'
        + _speech_buttons(dictate_id="v65-text")
        + '<label for="v65-kind">Ou fiche existante (type)</label>'
          '<select id="v65-kind" name="kind">'
          '<option value="">— texte ci-dessus —</option>'
          '<option value="document">Document d\'archives</option>'
          '<option value="decision">Décision</option>'
          '<option value="note">Note</option>'
          '<option value="objectif">Objectif</option></select>'
          '<label for="v65-ref">Numéro de la fiche</label>'
          '<input id="v65-ref" name="ref_id" inputmode="numeric">'
          '<label for="v65-max">Phrases du résumé (1 à 12)</label>'
          '<input id="v65-max" name="max_sentences" type="number" '
          'min="1" max="12" value="3">'
          '<p class="actions"><button type="submit" class="btn">'
          "Résumer</button></p></form>"
        + result_html + experience_assets())


# -------------------------------------------------------- recherche sémantique
def semantic_page(user, csrf, search=None, query="", notice="",
                  error=""):
    """Recherche par le sens (Ollama local) ou repli lexical étiqueté."""
    results_html = ""
    if search is not None:
        if search["mode"] == "semantique-ollama":
            mode = (f'Recherche sémantique locale — modèle Ollama '
                    f'« {search["model"]} » sur cette machine.')
        else:
            mode = ("Repli lexical honnête (pas d'embeddings) : "
                    + (search["reason"] or "Ollama indisponible."))
        if search["results"]:
            items = "".join(
                '<article class="card"><h2>'
                f'{esc(r["title"])}</h2>'
                f'<p class="muted">{esc(KIND_LABELS.get(r["kind"], r["kind"]))}'
                f' #{esc(r["ref_id"])} — {esc(r["status"])} — '
                f'proximité {esc(r["score"])}</p>'
                f'<p>{esc(r["extract"])}</p>'
                f'<p class="actions"><a class="btn ghost small" '
                f'href="{esc(_safe_link(r["link"]))}">Ouvrir</a></p>'
                "</article>"
                for r in search["results"])
            results_html = f'<div class="grid">{items}</div>'
        else:
            results_html = ('<p class="empty">Aucun résultat dans vos '
                            "données visibles pour cette recherche.</p>")
        results_html = (f'<p class="muted" role="status">{esc(mode)}</p>'
                        + results_html)
    return (
        _head("Recherche sémantique locale", "Chercher par le sens",
              "Embeddings Ollama en loopback uniquement ; si Ollama "
              "est absent, repli lexical clairement étiqueté.",
              notice, error)
        + '<form method="get" action="/v65/recherche" class="card">'
          '<label for="v65-q">Votre recherche</label>'
          f'<input id="v65-q" name="q" data-search-input '
          f'value="{esc(query)}" maxlength="500">'
        + _speech_buttons(dictate_id="v65-q")
        + '<p class="actions"><button type="submit" class="btn">'
          "Rechercher</button></p></form>"
        + results_html + experience_assets())


# --------------------------------------------------------------- récurrences
def _options(values, current="", labels=None):
    labels = labels or {}
    return "".join(
        f'<option value="{esc(v)}"{" selected" if str(v) == str(current) else ""}>'
        f'{esc(labels.get(v, v))}</option>' for v in values)


def recurrence_page(user, csrf, rules, equipment, can_manage,
                    generated=None, notice="", error=""):
    """Règles récurrentes : liste, création et génération idempotente."""
    generated_html = ""
    if generated is not None:
        generated_html = (
            f'<p class="muted" role="status">Génération terminée : '
            f'{esc(len(generated["created"]))} occurrence(s) créée(s), '
            f'{esc(generated["skipped"])} déjà présente(s) '
            "(idempotence).</p>")
    if rules:
        rows = ""
        for rule in rules:
            toggle = ""
            if can_manage:
                label = "Désactiver" if rule["enabled"] else "Activer"
                toggle = (
                    '<form method="post" '
                    'action="/v65/recurrences/basculer" class="inline">'
                    + _csrf(csrf)
                    + f'<input type="hidden" name="rule_id" '
                      f'value="{esc(rule["id"])}">'
                      f'<button type="submit" class="btn ghost small">'
                      f'{esc(label)}</button></form>')
            rows += (
                f'<tr><th scope="row">{esc(rule["title"])}</th>'
                f'<td>{esc(TARGET_LABELS.get(rule["target_kind"], rule["target_kind"]))}</td>'
                f'<td>{esc(rule["description"])}</td>'
                f'<td>{"Active" if rule["enabled"] else "Inactive"}</td>'
                f'<td>{esc(", ".join(rule["next"]) or "—")}</td>'
                f'<td>{esc(rule["generated"])}</td>'
                f"<td>{toggle}</td></tr>")
        listing = (
            "<table><thead><tr><th scope=\"col\">Règle</th>"
            "<th scope=\"col\">Cible</th><th scope=\"col\">Rythme</th>"
            "<th scope=\"col\">État</th>"
            "<th scope=\"col\">Prochaines occurrences</th>"
            "<th scope=\"col\">Déjà générées</th><th scope=\"col\">"
            "</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>")
    else:
        listing = ('<p class="empty">Aucune règle récurrente pour le '
                   "moment.</p>")
    form = ""
    if can_manage:
        equipment_options = "".join(
            f'<option value="{esc(e["id"])}">{esc(e["name"])}</option>'
            for e in equipment)
        weekday_options = "".join(
            f'<option value="{i}">{esc(name)}</option>'
            for i, name in enumerate(WEEKDAYS_FR))
        form = (
            '<form method="post" action="/v65/recurrences" class="card">'
            "<h2>Nouvelle règle</h2>" + _csrf(csrf)
            + '<label for="v65-rule-title">Titre</label>'
              '<input id="v65-rule-title" name="title" maxlength="200" '
              "required>"
              '<label for="v65-rule-target">Cible</label>'
              '<select id="v65-rule-target" name="target_kind">'
            + _options(TARGET_KINDS, "tache", TARGET_LABELS)
            + '</select>'
              '<label for="v65-rule-equipment">Équipement '
              "(maintenance uniquement)</label>"
              '<select id="v65-rule-equipment" name="equipment_id">'
              '<option value="">— aucun —</option>'
            + equipment_options
            + '</select>'
              '<label for="v65-rule-frequency">Fréquence</label>'
              '<select id="v65-rule-frequency" name="frequency">'
            + _options(FREQUENCIES, "hebdomadaire")
            + '</select>'
              '<label for="v65-rule-interval">Tous les N (1 à 52)</label>'
              '<input id="v65-rule-interval" name="interval_n" '
              'type="number" min="1" max="52" value="1">'
              '<label for="v65-rule-weekday">Jour (hebdomadaire)</label>'
              '<select id="v65-rule-weekday" name="weekday">'
            + weekday_options
            + '</select>'
              '<label for="v65-rule-monthday">Jour du mois '
              "(mensuelle, borné au dernier jour)</label>"
              '<input id="v65-rule-monthday" name="month_day" '
              'type="number" min="1" max="31" value="1">'
              '<label for="v65-rule-start">Début (AAAA-MM-JJ)</label>'
              '<input id="v65-rule-start" name="start_date" '
              'placeholder="2026-12-14" required>'
              '<label for="v65-rule-until">Fin (optionnelle)</label>'
              '<input id="v65-rule-until" name="until_date" '
              'placeholder="2027-12-31">'
              '<label for="v65-rule-priority">Priorité</label>'
              '<select id="v65-rule-priority" name="priority">'
            + _options(PRIORITIES, "Normale")
            + '</select>'
              '<label for="v65-rule-notes">Notes</label>'
              '<textarea id="v65-rule-notes" name="notes" rows="3" '
              'maxlength="1000"></textarea>'
              '<p class="actions"><button type="submit" class="btn">'
              "Créer la règle</button></p></form>"
              '<form method="post" action="/v65/recurrences/generer" '
              'class="card"><h2>Générer les occurrences dues</h2>'
            + _csrf(csrf)
            + '<p class="muted">Idempotent : relancer ne crée jamais '
              "de doublon.</p>"
              '<label for="v65-horizon">Horizon (jours à venir)</label>'
              '<input id="v65-horizon" name="horizon_days" '
              'type="number" min="0" max="366" value="0">'
              '<label for="v65-catchup">Rattrapage (jours passés)</label>'
              '<input id="v65-catchup" name="catchup_days" '
              'type="number" min="0" max="366" value="0">'
              '<p class="actions"><button type="submit" class="btn">'
              "Générer</button></p></form>")
    else:
        form = ('<p class="muted">Votre rôle peut consulter les '
                "récurrences ; leur gestion revient à l'Empereur et "
                "aux administrateurs.</p>")
    return (
        _head("Planification récurrente", "Vos rythmes impériaux",
              "Quotidien, hebdomadaire ou mensuel ; génération "
              "idempotente de tâches, interventions et rapports.",
              notice, error)
        + generated_html + listing + form + experience_assets())


# ------------------------------------------------------------------- rappels
def reminders_page(user, csrf, groups, dispatched=None, notice="",
                   error=""):
    """Rappels regroupés par urgence, envoi en notifications groupées."""
    dispatched_html = ""
    if dispatched is not None:
        dispatched_html = (
            f'<p class="muted" role="status">Envoi terminé : '
            f'{esc(len(dispatched["created"]))} notification(s) '
            f'groupée(s) créée(s), {esc(dispatched["skipped"])} '
            "doublon(s) évité(s).</p>")
    if groups:
        cards = ""
        for group in groups:
            lines = "".join(f"<li>{esc(item['title'])}</li>"
                            for item in group["items"])
            cards += (
                '<article class="card">'
                f'<h2>{esc(group["label"])} ({esc(group["count"])}) '
                f'{_badge("critique" if group["urgency"] >= 85 else "haute" if group["urgency"] >= 65 else "normale")}'
                "</h2>"
                f"<ul>{lines}</ul>"
                f'<p class="actions"><a class="btn ghost small" '
                f'href="{esc(_safe_link(group["link"]))}">Ouvrir</a></p>'
                "</article>")
        body = f'<div class="grid">{cards}</div>'
    else:
        body = ('<p class="empty">Aucun rappel pour le moment. Tout '
                "est en ordre.</p>")
    return (
        _head("Rappels intelligents", "Regroupés, sans doublon",
              "Une notification par groupe et par jour si vous "
              "demandez l'envoi.", notice, error)
        + dispatched_html + body
        + '<form method="post" action="/v65/rappels/envoyer" '
          'class="card">' + _csrf(csrf)
        + '<p class="actions"><button type="submit" class="btn">'
          "M'envoyer ces rappels en notifications</button></p></form>"
        + experience_assets())


# ------------------------------------------------------- tableaux et bureau
def _widgets_html(widgets):
    return '<div class="grid">' + "".join(
        '<article class="card">'
        f'<h2><a href="{esc(_safe_link(w["link"]))}">{esc(w["label"])}'
        "</a></h2>"
        f'<p class="stat">{esc(w["value"])}</p>'
        f'<p class="muted">{esc(w["detail"])}</p></article>'
        for w in widgets) + "</div>"


def dashboard_page(user, csrf, dashboard, notice="", error=""):
    """Tableau de bord filtré selon le rôle et les permissions réelles."""
    top = dashboard.get("top_suggestions") or []
    top_html = ""
    if top:
        lines = "".join(
            f'<li>{esc(s["title"])} '
            f'{_badge(SEVERITY_LABELS.get(s["severity"], s["severity"]))}'
            "</li>" for s in top)
        top_html = ('<section class="card"><h2>Suggestions '
                    "prioritaires de 7874</h2>"
                    f"<ul>{lines}</ul>"
                    '<p class="actions"><a class="btn ghost small" '
                    'href="/v65/suggestions">Tout voir</a></p></section>')
    return (
        _head("Tableau de bord", f"Votre tableau, {dashboard['role']}",
              "Widgets filtrés selon vos permissions réelles, "
              f"au {dashboard['day']}.", notice, error)
        + _widgets_html(dashboard["widgets"]) + top_html
        + experience_assets())


def emperor_desk_page(user, csrf, desk, notice="", error=""):
    """Bureau de l'Empereur : synthèse complète, section par section."""
    suggestions = "".join(
        f'<li>{esc(s["title"])} — {esc(s["detail"])}</li>'
        for s in desk["suggestions"]) \
        or "<li>Aucune suggestion urgente, Votre Majesté.</li>"
    reminders = "".join(
        f'<li>{esc(g["label"])} : {esc(g["count"])} élément(s), '
        f'urgence {esc(g["urgency"])}/100.</li>'
        for g in desk["reminders"]) or "<li>Aucun rappel.</li>"
    goals = "".join(
        f'<li>{esc(g["title"])} ({esc(g["project"])}) : '
        f'{esc(g["progress"])} %'
        + (f', cible {esc(g["target_date"])}' if g["target_date"]
           else "") + "</li>"
        for g in desk["goals"]) or "<li>Aucun objectif en cours.</li>"
    events = "".join(
        f'<li>{esc(e["title"])} — '
        f'{esc(str(e["starts_at"])[:16].replace("T", " "))} '
        f'({esc(e["kind"])})</li>'
        for e in desk["events"]) or "<li>Aucun événement à venir.</li>"
    maintenance = "".join(
        f'<li>{esc(m["name"])} : entretien {esc(m["due_label"])} '
        f'({esc(m["next_service"])}), criticité '
        f'{esc(m["criticality"])}, statut {esc(m["status"])}.</li>'
        for m in desk["maintenance"]) \
        or "<li>Aucun entretien planifié.</li>"
    decisions = "".join(
        f'<li>{esc(d["title"])} — {esc(d["status"])}, datée du '
        f'{esc(d["decision_date"])}.</li>'
        for d in desk["pending_decisions"]) \
        or "<li>Aucune décision en attente.</li>"
    recurrences = "".join(
        f'<li>{esc(r["description"])} Prochaine : '
        f'{esc(r["next"][0] if r["next"] else "—")}.</li>'
        for r in desk["recurrences"]) \
        or "<li>Aucune récurrence active.</li>"

    def section(title, lines, speak_id):
        """Aide locale : voir le contexte de la fonction englobante."""
        return (f'<section class="card"><h2>{esc(title)}</h2>'
                f'<ul id="{esc(speak_id)}">{lines}</ul>'
                + _speech_buttons(speak_id=speak_id) + "</section>")

    return (
        _head("Bureau de l'Empereur", "Votre bureau, Votre Majesté",
              f"État du {desk['day']}, préparé par 7874 depuis vos "
              "données réelles.", notice, error)
        + _widgets_html(desk["widgets"])
        + section("Suggestions de 7874", suggestions, "v65-desk-sugg")
        + section("Rappels regroupés", reminders, "v65-desk-rappels")
        + section("Objectifs en cours", goals, "v65-desk-objectifs")
        + section("Prochains événements", events, "v65-desk-events")
        + section("Maintenance à venir", maintenance, "v65-desk-maint")
        + section("Décisions en attente", decisions, "v65-desk-dec")
        + section("Récurrences actives", recurrences, "v65-desk-rec")
        + '<p class="actions"><a class="btn" href="/v65/presentation">'
          "Présenter le rapport en plein écran</a></p>"
        + experience_assets())


# ------------------------------------------------- présentation plein écran
_PRESENTATION_CSS = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#0b0b10;color:#f2ead2;
font-family:Georgia,'Times New Roman',serif;min-height:100vh;
display:flex;flex-direction:column}
header{padding:2rem 4rem 0}
.kicker{letter-spacing:.35em;text-transform:uppercase;color:#d4af37;
font-size:.8rem}
h1{font-size:2.6rem;margin:.4rem 0}
.sub{color:#b8ad8d}
main{flex:1;padding:1rem 4rem;display:flex;align-items:center}
.slide{display:none;width:100%}
.slide.active{display:block}
.slide h2{font-size:2.2rem;color:#d4af37;margin-top:0}
.slide li{font-size:1.35rem;line-height:1.55;margin:.45rem 0}
footer{padding:1rem 4rem 2rem;display:flex;gap:1rem;align-items:center;
flex-wrap:wrap}
button,a.btn{background:#1a1a24;color:#f2ead2;border:1px solid #d4af37;
border-radius:.4rem;padding:.55rem 1.1rem;font-size:1rem;cursor:pointer;
text-decoration:none}
button:focus-visible,a.btn:focus-visible{outline:3px solid #d4af37;
outline-offset:2px}
#progress{flex:1;height:.45rem;background:#26262f;border-radius:1rem;
overflow:hidden;min-width:8rem}
#progress-bar{height:100%;background:#d4af37;width:0;transition:width .25s}
.muted{color:#b8ad8d}
kbd{border:1px solid #555;border-bottom-width:3px;border-radius:.3rem;
padding:0 .35rem;font-family:inherit}
@media (max-width:700px){header,main,footer{padding-left:1.2rem;
padding-right:1.2rem}h1{font-size:1.8rem}.slide h2{font-size:1.5rem}
.slide li{font-size:1.05rem}}
@media (prefers-reduced-motion:reduce){#progress-bar{transition:none}}
"""

_PRESENTATION_JS = """
<script nonce="__IMPERIUM_CSP_NONCE__">
(function () {
  "use strict";
  var slides = Array.prototype.slice.call(
    document.querySelectorAll(".slide"));
  var index = 0;
  var counter = document.getElementById("counter");
  var bar = document.getElementById("progress-bar");
  function show(next) {
    index = Math.max(0, Math.min(slides.length - 1, next));
    slides.forEach(function (slide, i) {
      slide.classList.toggle("active", i === index);
      slide.setAttribute("aria-hidden", i === index ? "false" : "true");
    });
    counter.textContent = (index + 1) + " / " + slides.length;
    bar.style.width = ((index + 1) / slides.length * 100) + "%";
  }
  document.getElementById("prev").addEventListener("click", function () {
    show(index - 1);
  });
  document.getElementById("next").addEventListener("click", function () {
    show(index + 1);
  });
  document.getElementById("fullscreen").addEventListener("click",
    function () {
      if (document.fullscreenElement) { document.exitFullscreen(); }
      else if (document.documentElement.requestFullscreen) {
        document.documentElement.requestFullscreen();
      }
    });
  document.getElementById("speak").addEventListener("click", function () {
    var status = document.getElementById("speech-status");
    if (!("speechSynthesis" in window)) {
      status.textContent = "Lecture vocale non prise en charge par " +
        "votre navigateur.";
      return;
    }
    window.speechSynthesis.cancel();
    var utterance = new SpeechSynthesisUtterance(
      slides[index].textContent.trim());
    utterance.lang = "fr-FR";
    window.speechSynthesis.speak(utterance);
    status.textContent = "Lecture de la section en cours…";
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "ArrowRight" || event.key === "PageDown" ||
        event.key === " ") { show(index + 1); event.preventDefault(); }
    else if (event.key === "ArrowLeft" || event.key === "PageUp") {
      show(index - 1); event.preventDefault();
    }
    else if (event.key === "Home") { show(0); event.preventDefault(); }
    else if (event.key === "End") {
      show(slides.length - 1); event.preventDefault();
    }
    else if ((event.key || "").toLowerCase() === "f") {
      document.getElementById("fullscreen").click();
    }
    else if (event.key === "Escape") {
      if (document.fullscreenElement) { document.exitFullscreen(); }
      else { window.location.href = "/v65"; }
    }
  });
  show(0);
})();
</script>
"""


def presentation_page(report):
    """Document HTML autonome plein écran (aucune ressource externe).

    Navigation : flèches, espace, Page préc./suiv., Début/Fin,
    f = plein écran, Échap = sortir puis revenir à /v65.
    """
    sections = report.get("sections") or [
        {"title": "Rapport", "lines": ["Aucune donnée à présenter."]}]
    slides = ""
    for position, section in enumerate(sections):
        lines = "".join(f"<li>{esc(line)}</li>"
                        for line in section.get("lines") or [])
        if not lines:
            lines = "<li>Rien à signaler dans cette section.</li>"
        slides += (
            f'<section class="slide{" active" if position == 0 else ""}" '
            f'aria-label="{esc(section.get("title", "Section"))}">'
            f'<h2>{esc(section.get("title", "Section"))}</h2>'
            f"<ul>{lines}</ul></section>")
    subtitle = report.get("subtitle") or ""
    return (
        "<!DOCTYPE html>\n"
        '<html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, '
        'initial-scale=1">'
        f"<title>{esc(report.get('title', 'Présentation impériale'))}"
        "</title>"
        f"<style nonce='__IMPERIUM_CSP_NONCE__'>{_PRESENTATION_CSS}</style></head><body>"
        "<header><div class=\"kicker\">IMPERIUM OS — Ordinateur "
        "Impérial 7874</div>"
        f"<h1>{esc(report.get('title', 'Présentation impériale'))}</h1>"
        + (f'<p class="sub">{esc(subtitle)}</p>' if subtitle else "")
        + "</header>"
        f"<main>{slides}</main>"
        "<footer>"
        '<button type="button" id="prev">← Précédent</button>'
        '<button type="button" id="next">Suivant →</button>'
        '<button type="button" id="fullscreen">Plein écran (f)</button>'
        '<button type="button" id="speak">Écouter la section</button>'
        '<a class="btn" href="/v65">Quitter (Échap)</a>'
        '<div id="progress" aria-hidden="true">'
        '<div id="progress-bar"></div></div>'
        '<span id="counter" aria-live="polite"></span>'
        '<span class="muted" id="speech-status" aria-live="polite">'
        "</span>"
        '<p class="muted">Clavier : <kbd>←</kbd> <kbd>→</kbd> '
        "<kbd>Espace</kbd> <kbd>Début</kbd> <kbd>Fin</kbd> "
        "<kbd>f</kbd> plein écran <kbd>Échap</kbd> quitter.</p>"
        "</footer>"
        + _PRESENTATION_JS
        + "</body></html>")
