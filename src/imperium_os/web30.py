"""Routes web v3.0 d'IMPERIUM OS (déléguées par web.py).

Sécurité : authentification et CSRF déjà vérifiés par web.py avant
délégation (sauf WebAuthn login, à défi éphémère). Permissions vérifiées
dans le service v3.0. Aucune ressource externe.
"""
from __future__ import annotations

import ipaddress
import json
import re
import secrets
import ssl
from http import HTTPStatus
from pathlib import Path

from . import views, views30
from .empire30 import V3Error
from .identity import IdentityError
from .hardening60 import host_allowed
from .qr_webauthn import (b64url_encode, qr_svg,
                          validate_expected_origin, verify_assertion,
                          verify_registration)
from .security import hash_token

# Données de chaque page V3.0 ; la permission est vérifiée dans le
# service (IdentityError = page refusée côté handle_get).
def _data_for(app, user, path, query, handler):
    v3 = app.v3
    if path == "/memory":
        return v3.knowledge_search(user, query.get("q", ""))
    if path == "/bridge":
        return v3.bridge_state(user)
    if path == "/journal":
        return {"entries": v3.list_journal(user)}
    if path == "/guardians":
        return v3.guardians_state(user)
    if path == "/council":
        return v3.council_state(user)
    if path == "/actions":
        return v3.list_actions(user)
    if path == "/tasks":
        return v3.tasks_state(user)
    if path == "/notes":
        return v3.notes_state(user)
    if path == "/inbox":
        return v3.inbox_state(user)
    if path == "/import":
        return {"report": None}
    if path == "/trash":
        return v3.trash_state(user)
    if path == "/territories":
        return v3.territories_state(user)
    if path == "/economy":
        return v3.economy_state(user)
    if path == "/units":
        return v3.units_state(user)
    if path == "/intel":
        return v3.intel_state(user)
    if path == "/constitution":
        return v3.constitution_state(user)
    if path == "/simulation":
        return v3.simulation_state(user)
    if path == "/weather":
        return v3.weather_state(user)
    if path == "/system30":
        return v3.system30_state(user)
    if path == "/install-guide":
        # Permission system30.manage vérifiée dans le service.
        return v3.install_guide_state(user)
    if path == "/remote":
        host = handler.headers.get("Host", "127.0.0.1:8787")
        url = f"http://{host}/remote"
        try:
            svg = qr_svg(url, 200)
        except ValueError:
            svg = ""
        return v3.remote_state(user, url=url, qr_svg=svg)
    if path == "/throne":
        return v3.throne_state(user)
    if path == "/security30":
        return v3.security30_state(user)
    if path == "/atelier":
        return v3.atelier_state(user)
    if path == "/nova":
        return v3.nova_state(user)
    return {}


def handle_get(app, handler, user, csrf, path, query, cookies) -> bool:
    """Routes GET V3.0 : True si traitée, False si ce n'est pas une route V3.0.
    Routes GET V3.0 : True si traitée, False si ce n'est pas une route V3.0."""
    if path.startswith("/remote/file/"):
        try:
            row = app.v3.shared_file_get(user, int(path.rsplit("/", 1)[1]))
        except (ValueError, IdentityError):
            return False
        handler.send_bytes(bytes(row["data"]), row["content_type"],
                           disposition=f'attachment; filename="{Path(row["name"]).name}"')
        return True
    if path == "/memory/search":
        try:
            result = app.v3.knowledge_search(user, query.get("q", ""))
        except IdentityError:
            handler.send_json({"error": "Accès refusé."}, HTTPStatus.FORBIDDEN)
            return True
        handler.send_json(result)
        return True
    if path not in views30.PAGES:
        return False
    title, page_fn = views30.PAGES[path]
    try:
        data = _data_for(app, user, path, query, handler)
    except IdentityError:
        handler.forbidden(user)
        return True
    handler.page(user, csrf, title, page_fn(user, csrf, data),
                 cookies=cookies)
    return True


def _render(app, handler, user, csrf, path, notice="", error="",
            extra=None, status=HTTPStatus.OK):
    title, page_fn = views30.PAGES[path]
    try:
        data = _data_for(app, user, path, {}, handler)
    except IdentityError:
        data = {}
    if extra:
        data = {**data, **extra}
    handler.page(user, csrf, title,
                 page_fn(user, csrf, data, notice=notice, error=error),
                 status)


def parse_multipart(handler) -> tuple[dict, dict]:
    """Parse multipart/form-data minimal (champs + un fichier)."""
    content_type = handler.headers.get("Content-Type", "")
    # Le boundary s'arrête au premier « ; » (paramètres suivants ignorés).
    m = re.search(r"boundary=([^;]+)", content_type)
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        handler.close_connection = True  # corps illisible, non consommé
        return {}, {}
    if not m or length <= 0 or length > 10 * 1024 * 1024:
        if length > 0:
            # Corps non consommé : fermer plutôt que laisser le
            # keep-alive relire ces octets comme une nouvelle requête.
            handler.close_connection = True
        return {}, {}
    boundary = m.group(1).strip().strip('"').encode()
    raw = handler.rfile.read(length)
    form, files = {}, {}
    for part in raw.split(b"--" + boundary):
        if b"\r\n\r\n" not in part:
            continue
        head, body = part.split(b"\r\n\r\n", 1)
        # Retirer uniquement le CRLF final du multipart, jamais les octets
        # du fichier lui-même (V5 : corruption binaire corrigée).
        if body.endswith(b"\r\n"):
            body = body[:-2]
        name_m = re.search(rb'name="([^"]+)"', head)
        if not name_m:
            continue
        name = name_m.group(1).decode("utf-8", "replace")
        file_m = re.search(rb'filename="([^"]*)"', head)
        if file_m and file_m.group(1):
            type_m = re.search(rb"Content-Type:\s*([^\r\n]+)", head)
            files[name] = {
                "filename": file_m.group(1).decode("utf-8", "replace"),
                "content_type": type_m.group(1).decode("utf-8", "replace")
                if type_m
                else "application/octet-stream",
                "data": body}
        else:
            form[name] = body.decode("utf-8", "replace")
    return form, files


def handle_post(app, handler, user, csrf, path, form, files=None) -> bool:
    """Routes POST V3.0 (CSRF déjà vérifié) : True si traitée, False sinon."""
    files = files or {}
    v3, ip = app.v3, handler.ip
    f = form.get
    try:
        # -- Pont Impérial -------------------------------------------------
        if path == "/bridge/folder":
            if not user.can("bridge.manage"):
                handler.forbidden(user); return True
            v3.set_setting(user, "bridge_folder", f("folder", "").strip())
            _render(app, handler, user, csrf, "/bridge",
                    notice="Dossier du Pont enregistré.")
        elif path == "/bridge/export":
            result = v3.bridge_export(user, ip)
            _render(app, handler, user, csrf, "/bridge",
                    notice=f"Export du Pont : {result['summary']}"
                           + (f" Fichier : {result['path']}" if result["path"] else ""),
                    extra={"export_json": result["json"]})
        elif path == "/bridge/import":
            payload = f("payload", "").strip()
            result = (v3.bridge_import(user, payload, ip) if payload
                      else v3.bridge_import_folder(user, ip))
            _render(app, handler, user, csrf, "/bridge",
                    notice=result["summary"])
        elif re.fullmatch(r"/bridge/conflict/\d+/resolve", path):
            v3.resolve_conflict(user, int(path.split("/")[3]),
                                f("choice", "local"), ip)
            _render(app, handler, user, csrf, "/bridge",
                    notice="Conflit arbitré et consigné.")
        # -- Journal ---------------------------------------------------------
        elif path == "/journal/generate":
            result = v3.generate_journal(user, f("day", ""), ip)
            _render(app, handler, user, csrf, "/journal",
                    notice=f"Chronique du {result['day']} générée "
                           f"({result['events']} événements).")
        # -- Gardiens / Conseil ---------------------------------------------
        elif path == "/guardians/mission":
            v3.create_mission(user, f("guardian", ""), f("title", ""),
                              f("detail", ""), ip)
            _render(app, handler, user, csrf, "/guardians",
                    notice="Mission assignée au Gardien.")
        elif re.fullmatch(r"/guardians/mission/\d+/run", path):
            result = v3.run_mission(user, int(path.split("/")[3]), ip)
            _render(app, handler, user, csrf, "/guardians",
                    notice=f"Mission : {result['status']} "
                           f"(source {result['source']}).")
        elif path == "/council":
            v3.council_ask(user, f("question", ""), ip)
            _render(app, handler, user, csrf, "/council",
                    notice="Le Conseil a été consulté.")
        elif re.fullmatch(r"/council/\d+/decide", path):
            v3.council_decide(user, int(path.split("/")[2]),
                              f("decision", ""), ip)
            _render(app, handler, user, csrf, "/council",
                    notice="Décision impériale enregistrée au registre.")
        # -- Actions préparées ------------------------------------------------
        elif re.fullmatch(r"/actions/\d+/(approve|reject)", path):
            result = v3.decide_action(user, int(path.split("/")[2]),
                                      path.endswith("/approve"), ip)
            _render(app, handler, user, csrf, "/actions",
                    notice=f"Action {result['status'].lower()}."
                           + (f" {result.get('result', '')}" if result.get("result") else ""))
        # -- Bureau / notes -----------------------------------------------------
        elif path == "/tasks":
            v3.create_task(user, f("title", ""), f("category", "Empire"),
                           f("due_at", ""), f("priority", "Normale"),
                           f("notes", ""), ip)
            _render(app, handler, user, csrf, "/tasks", notice="Tâche créée.")
        elif re.fullmatch(r"/tasks/\d+/done", path):
            v3.complete_task(user, int(path.split("/")[2]), ip)
            _render(app, handler, user, csrf, "/tasks", notice="Tâche terminée.")
        elif re.fullmatch(r"/tasks/\d+/delete", path):
            v3.delete_task(user, int(path.split("/")[2]), ip)
            _render(app, handler, user, csrf, "/tasks",
                    notice="Tâche mise à la corbeille (récupérable).")
        elif path == "/notes":
            v3.create_note(user, f("title", ""), f("body", ""),
                           f("category", "Note"), ip)
            _render(app, handler, user, csrf, "/notes", notice="Note enregistrée.")
        # -- Boîte de réception / import ---------------------------------------
        elif path == "/inbox":
            upload = files.get("file") or files.get("document") or {}
            if upload:
                v3.inbox_add(user, "fichier", f("title", ""),
                             filename=upload["filename"],
                             data=upload["data"], ip=ip)
            else:
                v3.inbox_add(user, "texte", f("title", ""), f("content", ""), ip=ip)
            _render(app, handler, user, csrf, "/inbox", notice="Dépôt reçu et analysé.")
        elif path == "/inbox/text":
            content = f("content", "") or f("link", "")
            kind = "lien" if content.strip().startswith("http") else "texte"
            v3.inbox_add(user, kind, f("title", ""), content, ip=ip)
            _render(app, handler, user, csrf, "/inbox", notice="Dépôt reçu et analysé.")
        elif re.fullmatch(r"/inbox/\d+/archive", path):
            result = v3.inbox_archive(user, int(path.split("/")[2]), ip)
            _render(app, handler, user, csrf, "/inbox",
                    notice=f"Classé en {result['category']}.")
        elif re.fullmatch(r"/inbox/\d+/reminder", path):
            v3.inbox_reminder(user, int(path.split("/")[2]), ip)
            _render(app, handler, user, csrf, "/inbox",
                    notice="Rappel créé au Bureau de l'Empereur.")
        elif path == "/import":
            folder = f("folder", "").strip()
            if folder:
                report = v3.import_folder(user, folder, ip)
            else:
                docs = []
                for chunk in re.split(r"\n-{3,}\n", f("documents", "")):
                    lines = chunk.strip().splitlines()
                    if lines:
                        docs.append({"title": lines[0].lstrip("# ").strip(),
                                     "content": chunk.strip()})
                report = v3.import_documents(user, docs, ip)
            _render(app, handler, user, csrf, "/import",
                    notice=(f"Import : {report['imported']} importé(s), "
                            f"{report['duplicates']} doublon(s) ignoré(s)."),
                    extra={"report": report})
        # -- Corbeille / annulation ---------------------------------------------
        elif re.fullmatch(r"/trash/\d+/restore", path):
            v3.restore_trash(user, int(path.split("/")[2]), ip)
            _render(app, handler, user, csrf, "/trash", notice="Élément restauré.")
        elif path == "/undo":
            result = v3.undo_last(user, ip)
            _render(app, handler, user, csrf, "/trash",
                    notice=f"Action annulée : {result['undone']}")
        elif re.fullmatch(r"/archives/\d+/trash", path):
            v3.trash_document(user, int(path.split("/")[2]), ip)
            handler.redirect("/trash")
        # -- Empire gouverné -------------------------------------------------------
        elif path == "/territories":
            v3.create_territory(user, f("name", ""), f("kind", ""),
                                f("governor", ""), f("status", "À définir"),
                                f("alert", ""), f("notes", ""), ip)
            _render(app, handler, user, csrf, "/territories",
                    notice="Territoire enregistré.")
        elif re.fullmatch(r"/territories/\d+/delete", path):
            v3.delete_territory(user, int(path.split("/")[2]), ip)
            _render(app, handler, user, csrf, "/territories",
                    notice="Territoire retiré.")
        elif path == "/economy/account":
            # Solde validé avant création : un solde illisible ne doit
            # pas laisser un compte créé derrière l'erreur affichée.
            balance = (float(f("balance").replace(",", "."))
                       if f("balance") else 0)
            aid = v3.economy_account(user, f("name", ""), f("kind", "Budget"), ip)
            if balance != 0:
                v3.economy_entry(user, aid, "Solde initial", f("balance"), ip)
            _render(app, handler, user, csrf, "/economy", notice="Compte créé.")
        elif path == "/economy/entry":
            v3.economy_entry(user, int(f("account_id", "0")), f("label", ""),
                             f("amount", "0"), ip)
            _render(app, handler, user, csrf, "/economy",
                    notice="Écriture enregistrée.")
        elif path == "/units":
            v3.create_unit(user, f("name", ""), f("commander", ""),
                           int(f("effectif", "0") or 0), ip)
            _render(app, handler, user, csrf, "/units", notice="Unité créée.")
        elif path == "/units/order":
            v3.unit_order(user, int(f("unit_id", "0")), f("title", ""), ip)
            _render(app, handler, user, csrf, "/units",
                    notice="Ordre de mission émis.")
        elif re.fullmatch(r"/units/order/\d+/done", path):
            v3.complete_order(user, int(path.split("/")[3]), ip)
            _render(app, handler, user, csrf, "/units", notice="Ordre terminé.")
        elif path == "/intel":
            v3.intel_upsert(user, f("subject", ""), f("threat", "À évaluer"),
                            f("summary", ""), f("evidence", ""),
                            f("status", "À VÉRIFIER"), ip)
            _render(app, handler, user, csrf, "/intel",
                    notice="Dossier de renseignement enregistré (statut affiché).")
        elif path == "/constitution/amendment":
            v3.propose_amendment(user, int(f("article", "0")), f("title", ""),
                                 f("body", ""), ip)
            _render(app, handler, user, csrf, "/constitution",
                    notice="Amendement proposé (PROPOSÉ).")
        elif re.fullmatch(r"/constitution/amendment/\d+/(adopt|reject)", path):
            v3.decide_amendment(user, int(path.split("/")[3]),
                                path.endswith("/adopt"), ip)
            _render(app, handler, user, csrf, "/constitution",
                    notice="Amendement tranché et consigné.")
        elif path == "/simulation/event":
            v3.simulation_event(user, ip)
            _render(app, handler, user, csrf, "/simulation",
                    notice="SIMULATION — événement généré.")
        elif re.fullmatch(r"/simulation/event/\d+/decide", path):
            v3.simulation_decide(user, int(path.split("/")[3]),
                                 f("decision", ""), ip)
            _render(app, handler, user, csrf, "/simulation",
                    notice="SIMULATION — décision consignée à la chronique simulée.")
        elif path == "/simulation/crisis":
            crisis = v3.crisis_simulation(user, f("scenario", "chancelier"))
            _render(app, handler, user, csrf, "/simulation",
                    extra={"crisis": crisis})
        elif path == "/weather":
            v3.weather_set(user, f("condition", ""), f("temperature", ""), ip)
            _render(app, handler, user, csrf, "/weather",
                    notice="Ciel de la capitale enregistré (saisie manuelle).")
        # -- Machine ----------------------------------------------------------------
        elif path == "/system30/backup-now":
            result = v3.backup_now(user, ip=ip)
            _render(app, handler, user, csrf, "/system30",
                    notice=f"Sauvegarde créée : {result['name']}")
        elif path == "/system30/update-check":
            updates = v3.update_check(user)
            _render(app, handler, user, csrf, "/system30",
                    notice=updates["status"], extra={"updates": updates})
        elif path == "/system30/update-apply":
            manifest = f("manifest_json", "").strip() or None
            policy = f("update_policy", "permissive").strip() or "permissive"
            if manifest is not None:
                # Manifeste fourni : vérification stricte toujours
                # (signature/empreinte invalide = refus), clé locale.
                policy = "strict"
            result = v3.update_apply(user, f("confirm", ""), ip=ip,
                                     manifest=manifest, policy=policy)
            _render(app, handler, user, csrf, "/system30",
                    notice=f"Mise à jour appliquée ({result['files']} "
                           f"fichiers, paquet {result['signature_status']}). "
                           + result["note"],
                    extra={"update_result": result})
        elif path == "/system30/update-key-generate":
            result = v3.generate_update_signing_key(user, ip=ip)
            _render(app, handler, user, csrf, "/system30",
                    notice=f"Clé locale de signature générée "
                           f"(key_id {result['key_id']}, emplacement "
                           f"{result['key_location']}). {result['note']}")
        elif path == "/system30/model-install":
            result = app.assistant.pull_model(user, f("model", ""), ip)
            _render(app, handler, user, csrf, "/system30",
                    notice=f"Modèle {result['model']} installé via Ollama.")
        elif path == "/system30/restore":
            result = v3.restore_backup(user, f("backup", ""), f("confirm", ""), ip)
            _render(app, handler, user, csrf, "/system30", notice=result["note"])
        elif path == "/system30/encrypted-backup":
            data = v3.encrypted_backup(user, f("password", ""), ip)
            handler.send_bytes(data, "application/json",
                               disposition='attachment; filename="imperium-sauvegarde-chiffree.json"')
        elif path == "/settings/models":
            if not user.can("settings.manage"):
                handler.forbidden(user); return True
            model_re = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-:/]{0,79}$")
            # Tout valider avant d'écrire : sinon un champ invalide
            # laissait les précédents déjà enregistrés malgré l'erreur.
            pending = []
            for key in ("ollama_model_fast", "ollama_model_write",
                        "ollama_model_vision"):
                value = f(key, "").strip()
                if value and not model_re.match(value):
                    raise V3Error(f"Nom de modèle invalide : {value}")
                pending.append((key, value))
            timeout_value = f("ollama_timeout", "").strip()
            if timeout_value:
                try:
                    seconds = int(timeout_value)
                except ValueError:
                    raise V3Error("Délai Ollama invalide (secondes).")
                if not 30 <= seconds <= 1800:
                    raise V3Error("Délai Ollama : 30 à 1800 secondes.")
                pending.append(("ollama_timeout", str(seconds)))
            for key, value in pending:
                v3.set_setting(user, key, value)
            handler.redirect("/settings")
        # -- Télécommande -------------------------------------------------------------
        elif path == "/remote/clipboard":
            v3.clipboard_set(user, f("text", ""), ip)
            _render(app, handler, user, csrf, "/remote",
                    notice="Presse-papier partagé mis à jour.")
        elif path == "/remote/file":
            upload = files.get("file") or {}
            if not upload:
                raise V3Error("Aucun fichier reçu.")
            v3.shared_file_add(user, upload["filename"], upload["data"],
                               upload["content_type"], ip)
            _render(app, handler, user, csrf, "/remote",
                    notice="Fichier partagé déposé.")
        # -- Sécurité d'État ------------------------------------------------------------
        elif path == "/security30/siege":
            v3.siege_on(user, f("confirm", ""), f("totp_code", ""), ip)
            _render(app, handler, user, csrf, "/security30",
                    notice="MODE SIÈGE ACTIVÉ : accès EMPEREUR seul.")
        elif path == "/security30/siege/off":
            v3.siege_off(user, f("confirm", ""), f("totp_code", ""), ip)
            _render(app, handler, user, csrf, "/security30",
                    notice="Mode siège levé.")
        # -- Atelier -----------------------------------------------------------------------
        elif path == "/atelier/vision":
            upload = files.get("image") or files.get("file") or {}
            if not upload:
                raise V3Error("Aucune image reçue.")
            result = v3.vision_analyze(user, upload["filename"],
                                       upload["data"], ip)
            _render(app, handler, user, csrf, "/atelier",
                    extra={"result": result["result"]})
        elif path == "/atelier/poster":
            poster = v3.poster_svg(user, f("title", ""), f("subtitle", ""))
            _render(app, handler, user, csrf, "/atelier",
                    notice="Affiche SVG procédurale générée (pas d'IA).",
                    extra={"poster_svg": poster})
        elif path == "/atelier/translate":
            result = v3.translate(user, f("text", ""), f("target", "anglais"), ip)
            _render(app, handler, user, csrf, "/atelier",
                    extra={"result": result["result"]})
        elif path == "/atelier/signature":
            v3.signature_save(user, f("data_url", ""), ip)
            _render(app, handler, user, csrf, "/atelier",
                    notice="Signature impériale enregistrée, apposable aux documents.")
        else:
            return False
    except IdentityError as exc:
        # Réaffiche la page d'origine quand elle existe, sinon erreur générique.
        page = next((p for p in views30.PAGES if path.startswith(p)), None)
        if page:
            _render(app, handler, user, csrf, page, error=str(exc),
                    status=HTTPStatus.BAD_REQUEST)
        else:
            handler.page(user, csrf, "Erreur",
                         f"<h1>Action <span class='gold'>refusée</span></h1>"
                         f"<p class='sub'>{views.esc(str(exc))}</p>",
                         HTTPStatus.BAD_REQUEST)
    except (ValueError, KeyError) as exc:
        handler.page(user, csrf, "Erreur",
                     "<h1>Action <span class='gold'>refusée</span></h1>"
                     f"<p class='sub'>{views.esc(str(exc))}</p>",
                     HTTPStatus.BAD_REQUEST)
    return True


# -- WebAuthn (JSON, défi éphémère) -------------------------------------------

def _challenge(app, handler, purpose: str, user_id=None) -> str:
    token = secrets.token_urlsafe(32)
    challenge = b64url_encode(secrets.token_bytes(32))
    # Purge des défis expirés (> 10 min) : pas de gonflement de la base.
    app.db.execute(
        "DELETE FROM settings WHERE key LIKE 'webauthn_%'"
        " AND updated_at < datetime('now', '-10 minutes')")
    # Défi d'enregistrement lié au compte : un défi émis pour un compte
    # ne peut pas servir à enregistrer une clé sur un autre compte.
    stored = f"{user_id}:{challenge}" if user_id is not None else challenge
    app.v3.set_setting(_SystemActor(), f"webauthn_{purpose}_{hash_token(token)}",
                       stored)
    handler._webauthn_cookie = token
    return challenge


class _SystemActor:
    """Acteur interne pour écrire les défis WebAuthn sans compte utilisateur.
    Acteur interne pour écrire les défis WebAuthn sans compte utilisateur."""
    username = "systeme"


def _pop_challenge(app, handler, purpose: str, user_id=None) -> str:
    token = handler.cookies().get("imperium_webauthn", "")
    key = f"webauthn_{purpose}_{hash_token(token)}"
    stored = app.v3.setting(key)
    app.db.execute("DELETE FROM settings WHERE key = ?", (key,))
    if user_id is not None:
        prefix, sep, challenge = (stored or "").partition(":")
        if not sep or prefix != str(user_id):
            return ""
        return challenge
    return stored


def _is_tls(handler) -> bool:
    """Vrai si la connexion réelle est TLS (jamais un en-tête forwardé :
    X-Forwarded-Proto/Host sont falsifiables, aucun proxy de confiance
    n'est configuré — ils sont donc ignorés)."""
    connection = getattr(handler, "connection", None)
    return isinstance(connection, ssl.SSLSocket) \
        or type(connection).__name__ == "SSLSocket"


def _origin_rp(handler) -> tuple[str, str]:
    """Origine WebAuthn attendue + RP ID, dérivés de la requête réelle.

    - HTTPS (socket TLS) : ``https://hôte[:port]`` — l'ancien code
      forçait ``http://`` et rendait WebAuthn inutilisable sous HTTPS.
    - HTTP : uniquement loopback (localhost, *.localhost, 127.0.0.0/8,
      ::1), seul contexte sécurisé navigateur sans TLS ; un hôte LAN ou
      .local en HTTP clair est refusé proprement.
    - Port par défaut (443/80) omis, comme la sérialisation d'origine
      du navigateur dans clientDataJSON.
    - En-tête Origin présent mais différent de l'origine dérivée :
      refus (origine incohérente). Absent : toléré (clients non
      navigateur), le clientDataJSON signé reste vérifié exactement.
    Lève ValueError (refus propre 400 côté handle_webauthn).
    """
    host_header = (handler.headers.get("Host") or "").strip()
    if not host_allowed(host_header):
        raise ValueError("Hôte WebAuthn refusé.")
    host = host_header.lower()
    if host.startswith("["):
        end = host.find("]")
        hostname, rest = host[1:end], host[end + 1:]
        port = int(rest[1:]) if rest else None
    elif host.count(":") == 1:
        hostname, _, port_text = host.partition(":")
        port = int(port_text)
    else:
        hostname, port = host, None
    hostname = hostname.rstrip(".")
    scheme = "https" if _is_tls(handler) else "http"
    if scheme == "http":
        loopback = hostname == "localhost" \
            or hostname.endswith(".localhost")
        if not loopback:
            try:
                loopback = ipaddress.ip_address(hostname).is_loopback
            except ValueError:
                loopback = False
        if not loopback:
            raise ValueError(
                "WebAuthn exige HTTPS, ou HTTP sur localhost uniquement.")
    if (scheme == "https" and port == 443) \
            or (scheme == "http" and port == 80):
        port = None
    host_part = f"[{hostname}]" if ":" in hostname else hostname
    origin = f"{scheme}://{host_part}" + (f":{port}" if port else "")
    origin = validate_expected_origin(origin, hostname)
    origin_header = handler.headers.get("Origin")
    if origin_header is not None \
            and origin_header.strip().lower() != origin:
        raise ValueError("Origine WebAuthn incohérente : refusée.")
    return origin, hostname


def handle_webauthn(app, handler, user, path, payload: dict) -> bool:
    """Endpoints JSON WebAuthn. user peut être None pour la connexion."""
    # Mot de passe d'enrôlement extrait avant fusion de "response" :
    # il ne doit ni être écrasé par le payload imbriqué, ni journalisé.
    enrollment_password = payload.get("password", "")
    if not isinstance(enrollment_password, str):
        enrollment_password = ""
    if isinstance(payload.get("response"), dict):
        payload = {**payload, **payload["response"]}
    payload.pop("password", None)
    try:
        origin, rp_id = _origin_rp(handler)
        if path == "/webauthn/register/options":
            if user is None:
                handler.send_json({"error": "Connexion requise."},
                                  HTTPStatus.UNAUTHORIZED)
                return True
            # Enrôlement = re-saisie du mot de passe exigée, dès l'émission
            # du défi : une session volée ne peut pas enregistrer sa clé.
            app.identity.verify_current_password(
                user, enrollment_password, handler.ip)
            challenge = _challenge(app, handler, "register",
                                   user_id=user.id)
            _send_json_with_challenge_cookie(handler, {
                "challenge": challenge,
                "rp": {"id": rp_id, "name": "IMPERIUM OS"},
                "user": {"id": b64url_encode(str(user.id).encode()),
                         "name": user.username,
                         "displayName": user.display_name},
                "pubKeyCredParams": [{"type": "public-key", "alg": -7}],
                "authenticatorSelection": {"userVerification": "required",
                                           "residentKey": "preferred"},
                "attestation": "none", "timeout": 60000})
            return True
        if path == "/webauthn/register":
            if user is None:
                handler.send_json({"error": "Connexion requise."},
                                  HTTPStatus.UNAUTHORIZED)
                return True
            # Re-vérifié à l'enregistrement même (le défi seul ne suffit
            # pas), avant de consommer le défi pour permettre un réessai.
            app.identity.verify_current_password(
                user, enrollment_password, handler.ip)
            challenge = _pop_challenge(app, handler, "register",
                                       user_id=user.id)
            result = verify_registration(
                payload.get("attestationObject", ""),
                payload.get("clientDataJSON", ""), challenge, origin, rp_id)
            app.v3.webauthn_store(user, result["credential_id"],
                                  result["public_key_x"],
                                  result["public_key_y"],
                                  result["sign_count"],
                                  payload.get("label", "Clé biométrique"),
                                  handler.ip)
            handler.send_json({"ok": True,
                               "message": "Clé biométrique enregistrée."})
            return True
        if path == "/webauthn/login/options":
            challenge = _challenge(app, handler, "login")
            _send_json_with_challenge_cookie(handler, {
                "challenge": challenge, "rpId": rp_id,
                "userVerification": "required", "timeout": 60000})
            return True
        if path == "/webauthn/login":
            challenge = _pop_challenge(app, handler, "login")
            credential_id = payload.get("id", "")
            row = app.v3.webauthn_credential(credential_id)
            if row is None:
                raise ValueError("Clé inconnue.")
            new_count = verify_assertion(
                int(row["public_key_x"]), int(row["public_key_y"]),
                payload.get("authenticatorData", ""),
                payload.get("clientDataJSON", ""),
                payload.get("signature", ""), challenge, origin, rp_id,
                int(row["sign_count"]))
            app.v3.webauthn_touch(credential_id, new_count)
            account = app.identity.get_user(row["user_id"])
            if account is None or not account.is_active:
                raise ValueError("Compte inactif.")
            token = app.identity._open_session(
                account, handler.ip, handler.headers.get("User-Agent", ""))
            app.db.audit("connexion.webauthn", account.id, account.username,
                         "Connexion biométrique WebAuthn réussie.", handler.ip)
            body = json.dumps({"ok": True, "redirect": "/dashboard"}).encode()
            handler.send_response(HTTPStatus.OK)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(body)))
            handler._security_headers()
            for cookie in handler._session_cookies(token, account):
                handler.send_header("Set-Cookie", cookie)
            handler.end_headers()
            handler._write(body)
            return True
    except (ValueError, KeyError, IdentityError) as exc:
        handler.send_json({"error": str(exc) or "WebAuthn refusé."},
                          HTTPStatus.BAD_REQUEST)
        return True
    return False


def _send_json_with_challenge_cookie(handler, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode()
    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler._security_headers()
    token = getattr(handler, "_webauthn_cookie", "")
    if token:
        handler.send_header(
            "Set-Cookie",
            f"imperium_webauthn={token}; Path=/; Max-Age=300; "
            "HttpOnly; SameSite=Lax"
            + ("; Secure" if _is_tls(handler) else ""))
    handler.end_headers()
    handler._write(body)
