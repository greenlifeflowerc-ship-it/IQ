"""Admin dashboard (BUILD_SPEC §5 step 5): preview, manual broadcast, manage
dictionaries/operators/overrides, and view/export logs.

Reuses :class:`bot.telegram_bot.BotCore` so the web path and the Telegram path
share identical broadcast logic, auth, and audit logging. ``create_app`` is a
factory so it can be driven by FastAPI's TestClient without a live server.

Security: optional HTTP Basic auth (``dashboard.require_auth`` + ``DASHBOARD_PASSWORD``).
Bind to 127.0.0.1 by default; only expose on a LAN behind auth. Audio is served
only from within the cache directory (path-traversal-safe).

Note: this module deliberately does NOT use ``from __future__ import annotations``.
FastAPI resolves endpoint/dependency type hints (e.g. ``Request``) at request time
via the module globals; because the FastAPI types are imported *inside*
``create_app``, stringized annotations would fail to resolve. Real annotations
keep the special ``Request`` handling working.
"""
import os
import secrets

from bot.telegram_bot import BotCore


def create_app(
    *,
    core: BotCore,
    auth,
    audit,
    tts_engine,
    config,
    overrides=None,
    dict_store=None,
    actor_id: int,
    actor_name: str = "dashboard-web",
):
    from fastapi import Depends, FastAPI, Form, HTTPException, Request, status
    from fastapi.responses import (
        HTMLResponse,
        PlainTextResponse,
        RedirectResponse,
        Response,
    )
    from fastapi.staticfiles import StaticFiles
    from fastapi.templating import Jinja2Templates

    here = os.path.dirname(os.path.abspath(__file__))
    templates = Jinja2Templates(directory=os.path.join(here, "templates"))
    cache_dir = os.path.realpath(config.get("paths.cache_dir"))

    app = FastAPI(title="Airport Announcements — Admin", docs_url=None, redoc_url=None)
    static_dir = os.path.join(here, "static")
    if os.path.isdir(static_dir):
        app.mount("/static", StaticFiles(directory=static_dir), name="static")

    # -- optional HTTP Basic auth -----------------------------------------
    require_auth = bool(config.get("dashboard.require_auth"))
    auth_user = config.get("dashboard.auth_user", "admin")
    auth_pass = config.secret("DASHBOARD_PASSWORD")

    def _check_auth(request: Request):
        if not require_auth:
            return
        header = request.headers.get("authorization", "")
        ok = False
        if header.lower().startswith("basic "):
            import base64
            try:
                decoded = base64.b64decode(header[6:]).decode("utf-8")
                user, _, pw = decoded.partition(":")
                ok = (
                    secrets.compare_digest(user, auth_user)
                    and auth_pass is not None
                    and secrets.compare_digest(pw, auth_pass)
                )
            except Exception:
                ok = False
        if not ok:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers={"WWW-Authenticate": "Basic"},
                detail="Authentication required",
            )

    auth_dep = Depends(_check_auth)

    # -- helpers -----------------------------------------------------------
    def _base_ctx(request: Request, **extra):
        ctx = {
            "request": request,
            "paused": auth.paused,
            "counts": audit.counts(),
            "actor_ok": auth.is_authorized(actor_id),
            "primary": config.get("tts.primary"),
            "fallback": config.get("tts.fallback"),
        }
        ctx.update(extra)
        return ctx

    def _audio_name(path: str | None) -> str | None:
        return os.path.basename(path) if path else None

    # -- routes ------------------------------------------------------------
    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "paused": auth.paused,
            "counts": audit.counts(),
        }

    @app.get("/", response_class=HTMLResponse, dependencies=[auth_dep])
    def index(request: Request):
        rows = audit.recent(limit=10)
        return templates.TemplateResponse(
            request, "index.html", _base_ctx(request, rows=rows, result=None))

    @app.post("/preview", response_class=HTMLResponse, dependencies=[auth_dep])
    def preview(request: Request, command: str = Form(...)):
        reply = core.preview(actor_id, actor_name, command)
        rows = audit.recent(limit=10)
        result = {
            "mode": "preview", "ok": reply.ok, "text": reply.text,
            "text_ar": reply.text_ar, "text_en": reply.text_en,
            "audio": _audio_name(reply.audio_path), "command": command,
        }
        return templates.TemplateResponse(
            request, "index.html", _base_ctx(request, rows=rows, result=result))

    @app.post("/broadcast", response_class=HTMLResponse, dependencies=[auth_dep])
    def broadcast(request: Request, command: str = Form(...)):
        reply = core.handle_command(actor_id, actor_name, command)
        if reply.needs_confirmation and reply.confirm_token:
            return templates.TemplateResponse(
                request, "confirm.html",
                _base_ctx(request, token=reply.confirm_token, command=command,
                          message=reply.text))
        rows = audit.recent(limit=10)
        result = {
            "mode": "broadcast", "ok": reply.ok, "text": reply.text,
            "text_ar": reply.text_ar, "text_en": reply.text_en,
            "audio": _audio_name(reply.audio_path), "command": command,
        }
        return templates.TemplateResponse(
            request, "index.html", _base_ctx(request, rows=rows, result=result))

    @app.post("/confirm", response_class=HTMLResponse, dependencies=[auth_dep])
    def confirm(request: Request, token: str = Form(...)):
        reply = core.confirm(actor_id, token)
        rows = audit.recent(limit=10)
        result = {
            "mode": "broadcast", "ok": reply.ok, "text": reply.text,
            "text_ar": reply.text_ar, "text_en": reply.text_en,
            "audio": _audio_name(reply.audio_path), "command": "(confirmed)",
        }
        return templates.TemplateResponse(
            request, "index.html", _base_ctx(request, rows=rows, result=result))

    @app.post("/kill", dependencies=[auth_dep])
    def kill():
        core.kill(actor_id) if auth.is_admin(actor_id) else auth.kill()
        return RedirectResponse("/", status_code=303)

    @app.post("/resume", dependencies=[auth_dep])
    def resume():
        auth.resume()
        return RedirectResponse("/", status_code=303)

    @app.get("/logs", response_class=HTMLResponse, dependencies=[auth_dep])
    def logs(request: Request, page: int = 1, status_filter: str = ""):
        page = max(1, page)
        per = 25
        rows = audit.recent(
            limit=per, offset=(page - 1) * per,
            **({"status": status_filter} if status_filter else {}),
        )
        return templates.TemplateResponse(
            request, "logs.html",
            _base_ctx(request, rows=rows, page=page, status_filter=status_filter,
                      has_next=len(rows) == per))

    @app.get("/logs/export.csv", dependencies=[auth_dep])
    def export_csv():
        data = audit.export_csv(None)
        return Response(
            content=data, media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=announcements.csv"},
        )

    @app.get("/audio", dependencies=[auth_dep])
    def audio(name: str):
        from fastapi.responses import FileResponse
        full = os.path.realpath(os.path.join(cache_dir, os.path.basename(name)))
        if not full.startswith(cache_dir + os.sep) or not os.path.exists(full):
            raise HTTPException(status_code=404, detail="not found")
        media = "audio/wav" if full.lower().endswith(".wav") else "audio/mpeg"
        return FileResponse(full, media_type=media)

    # -- management --------------------------------------------------------
    @app.get("/manage", response_class=HTMLResponse, dependencies=[auth_dep])
    def manage(request: Request, msg: str = ""):
        added = dict_store.added() if dict_store else {"airlines": {}, "destinations": {}}
        ovr = overrides.all() if overrides else {}
        return templates.TemplateResponse(
            request, "manage.html",
            _base_ctx(request, msg=msg,
                      operators=sorted(auth.operators), admins=sorted(auth.admins),
                      added=added, overrides=ovr))

    def _redir_manage(msg: str):
        return RedirectResponse(f"/manage?msg={msg}", status_code=303)

    @app.post("/manage/operator", dependencies=[auth_dep])
    def op_manage(action: str = Form(...), user_id: int = Form(...), role: str = Form("operator")):
        if action == "add":
            auth.add_admin(user_id) if role == "admin" else auth.add_operator(user_id)
            return _redir_manage(f"added {role} {user_id}")
        auth.remove_admin(user_id)
        auth.remove_operator(user_id)
        return _redir_manage(f"removed {user_id}")

    @app.post("/manage/airline", dependencies=[auth_dep])
    def airline_manage(action: str = Form(...), code: str = Form(...),
                       ar: str = Form(""), en: str = Form("")):
        if not dict_store:
            return _redir_manage("no dictionary store")
        try:
            if action == "add":
                dict_store.add_airline(code, ar, en)
                return _redir_manage(f"added airline {code.upper()}")
            dict_store.remove_airline(code)
            return _redir_manage(f"removed airline {code.upper()}")
        except ValueError as exc:
            return _redir_manage(f"error: {exc}")

    @app.post("/manage/destination", dependencies=[auth_dep])
    def dest_manage(action: str = Form(...), code: str = Form(...),
                    ar: str = Form(""), en: str = Form("")):
        if not dict_store:
            return _redir_manage("no dictionary store")
        try:
            if action == "add":
                dict_store.add_destination(code, ar, en)
                return _redir_manage(f"added destination {code.upper()}")
            dict_store.remove_destination(code)
            return _redir_manage(f"removed destination {code.upper()}")
        except ValueError as exc:
            return _redir_manage(f"error: {exc}")

    @app.post("/manage/override", dependencies=[auth_dep])
    def override_manage(action: str = Form(...), text: str = Form(...),
                        value: str = Form("")):
        if not overrides:
            return _redir_manage("no override store")
        try:
            if action == "add":
                overrides.set(text, value)
                return _redir_manage(f"locked pronunciation for {text}")
            overrides.remove(text)
            return _redir_manage(f"removed override for {text}")
        except ValueError as exc:
            return _redir_manage(f"error: {exc}")

    return app


__all__ = ["create_app"]
