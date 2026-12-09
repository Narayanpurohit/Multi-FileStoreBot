"""Authenticated aiohttp API for the Telegram Mini App."""
import hashlib
import hmac
import json
import re
import time
from functools import wraps
from urllib.parse import parse_qsl
from aiohttp import web

from config import BOT_TOKEN, LOGGER
from database.main_db import MainDB
from database.worker_db import WorkerDB
from utils.security import encrypt_token

log = LOGGER(__name__)
main_db = MainDB()
ALLOWED_SETTINGS = {
    "auto_delete_time", "protect_content", "custom_caption",
    "start_pic", "start_message", "force_pic", "permanent_link",
}
MAX_INIT_AGE = 24 * 60 * 60


def validate_init_data(init_data: str) -> dict:
    if not init_data or len(init_data) > 16384:
        raise ValueError("Missing or invalid Telegram initData")
    values = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=True))
    received_hash = values.pop("hash", None)
    if not received_hash:
        raise ValueError("Telegram signature is missing")
    check_string = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    expected_hash = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash, received_hash):
        raise ValueError("Telegram signature verification failed")
    try:
        auth_date = int(values.get("auth_date", "0"))
        user = json.loads(values["user"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("Telegram authentication data is incomplete")
    now = int(time.time())
    if auth_date > now + 60 or now - auth_date > MAX_INIT_AGE:
        raise ValueError("Telegram authentication has expired. Reopen the Mini App.")
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise ValueError("Telegram user information is invalid")
    return user


async def require_user(request: web.Request) -> dict:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("tma "):
        raise web.HTTPUnauthorized(text="Telegram authentication required")
    try:
        user = validate_init_data(auth[4:])
    except ValueError as exc:
        raise web.HTTPUnauthorized(text=str(exc))
    if await main_db.ban_user_exist(user["id"]):
        raise web.HTTPForbidden(text="Your account is restricted")
    return user


async def owned_bot(request: web.Request, user: dict) -> dict:
    try:
        bot_id = int(request.match_info["bot_id"])
    except (KeyError, ValueError):
        raise web.HTTPBadRequest(text="Invalid bot ID")
    bot = await main_db.get_bot(bot_id)
    if not bot or bot.get("is_deleted") is True or bot.get("owner_id") != user["id"]:
        raise web.HTTPNotFound(text="Bot not found")
    return bot


def public_settings(bot: dict) -> dict:
    settings = dict(bot.get("settings") or {})
    shortener = bot.get("shortener") or {}
    return {
        "settings": settings,
        "shortener": {
            "enabled": bool(shortener.get("enabled")),
            "domain": shortener.get("domain", ""),
            "api_key_set": bool(shortener.get("api_key_encrypted")),
            "verify_expire": int(shortener.get("verify_expire", 86400) or 86400),
            "tutorial_enabled": bool(shortener.get("tutorial_enabled")),
            "tutorial_link": shortener.get("tutorial_link", ""),
        },
    }


async def bot_stats(bot_id: int) -> dict:
    db = WorkerDB(bot_id)
    return {
        "users": await db.users.count_documents({}),
        "admins": await db.admins.count_documents({}),
        "channels": await db.channels.count_documents({}),
        "banned": await db.banned.count_documents({}),
        "verified": await db.verify.count_documents({}),
    }


async def auth(request: web.Request):
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Invalid authentication payload")
        user = validate_init_data(payload.get("initData", ""))
    except (ValueError, json.JSONDecodeError, web.HTTPBadRequest) as exc:
        raise web.HTTPUnauthorized(text=str(exc))
    if await main_db.ban_user_exist(user["id"]):
        raise web.HTTPForbidden(text="Your account is restricted")
    return web.json_response({
        "ok": True,
        "user": {
            "id": user["id"],
            "first_name": user.get("first_name", "Telegram User"),
            "username": user.get("username", ""),
            "photo_url": user.get("photo_url", ""),
        },
    })


async def my_bots(request: web.Request):
    user = await require_user(request)
    if await main_db.ban_user_exist(user["id"]):
        raise web.HTTPForbidden(text="Your account is restricted")
    bots = await main_db.get_user_bots(user["id"])
    engine = request.app["worker_engine"]
    result = []
    for bot in bots:
        bot_id = int(bot["_id"])
        stats = await bot_stats(bot_id)
        result.append({
            "id": bot_id,
            "username": bot.get("bot_username", "unknown"),
            "is_active": bool(bot.get("is_active")),
            "running": engine.get_worker(bot_id) is not None,
            "created_at": bot.get("created_at").isoformat() if bot.get("created_at") else None,
            "stats": stats,
        })
    return web.json_response({"bots": result})


async def get_bot(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    bot_id = int(bot["_id"])
    engine = request.app["worker_engine"]
    return web.json_response({
        "bot": {
            "id": bot_id,
            "username": bot.get("bot_username", "unknown"),
            "is_active": bool(bot.get("is_active")),
            "running": engine.get_worker(bot_id) is not None,
            "log_channel_id": bot.get("log_channel_id"),
            "created_at": bot.get("created_at").isoformat() if bot.get("created_at") else None,
        },
        **public_settings(bot),
        "stats": await bot_stats(bot_id),
    })


async def get_settings(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    return web.json_response(public_settings(bot))


async def patch_settings(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    payload = await request.json()
    changes = payload.get("settings")
    if not isinstance(changes, dict) or not changes:
        raise web.HTTPBadRequest(text="No settings supplied")
    for key, value in changes.items():
        if key not in ALLOWED_SETTINGS:
            raise web.HTTPBadRequest(text=f"Setting not allowed: {key}")
        if key in {"protect_content", "permanent_link"}:
            if not isinstance(value, bool):
                raise web.HTTPBadRequest(text=f"{key} must be boolean")
        elif key == "auto_delete_time":
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 604800:
                raise web.HTTPBadRequest(text="Auto-delete must be between 0 and 604800 seconds")
        elif key in {"custom_caption", "start_message", "start_pic", "force_pic"}:
            if not isinstance(value, str) or len(value) > (4000 if key == "start_message" else 1024):
                raise web.HTTPBadRequest(text=f"Invalid value for {key}")
        await main_db.update_setting(int(bot["_id"]), key, value)
    if "log_channel_id" in payload:
        try:
            channel_id = int(payload["log_channel_id"])
        except (TypeError, ValueError):
            raise web.HTTPBadRequest(text="Log channel ID must be numeric")
        bot_id = int(bot["_id"])
        old_channel_id = bot.get("log_channel_id")
        if channel_id != old_channel_id:
            engine = request.app["worker_engine"]
            was_running = engine.get_worker(bot_id) is not None
            await main_db.update_log_channel(bot_id, channel_id)
            if was_running:
                await engine.stop_worker(bot_id)
                updated_doc = await main_db.get_bot(bot_id)
                try:
                    await engine.start_worker(updated_doc)
                    if engine.get_worker(bot_id) is None:
                        raise RuntimeError("Worker failed to restart")
                except Exception:
                    await main_db.update_log_channel(bot_id, old_channel_id)
                    rollback_doc = await main_db.get_bot(bot_id)
                    try:
                        await engine.start_worker(rollback_doc)
                    except Exception:
                        log.exception("Worker rollback failed after log-channel update")
                    raise web.HTTPInternalServerError(text="Log channel saved unsuccessfully; worker restart failed")
    updated = await main_db.get_bot(int(bot["_id"]))
    return web.json_response({"ok": True, **public_settings(updated), "log_channel_id": updated.get("log_channel_id")})


async def patch_shortener(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    payload = await request.json()
    bot_id = int(bot["_id"])
    allowed = {"enabled", "domain", "api_key", "verify_expire", "tutorial_enabled", "tutorial_link"}
    if not isinstance(payload, dict) or not payload or set(payload) - allowed:
        raise web.HTTPBadRequest(text="Invalid shortener fields")
    current = bot.get("shortener") or {}
    effective_key = payload.get("api_key") or current.get("api_key_encrypted")
    effective_domain = payload.get("domain", current.get("domain", ""))
    for key, value in payload.items():
        if key == "enabled":
            if not isinstance(value, bool):
                raise web.HTTPBadRequest(text="enabled must be boolean")
            if value and (not effective_key or not effective_domain):
                raise web.HTTPBadRequest(text="Set API key and domain before enabling")
        elif key == "api_key":
            if not isinstance(value, str) or len(value) < 5 or len(value) > 2048:
                raise web.HTTPBadRequest(text="API key must be 5-2048 characters")
            await main_db.update_shortener(bot_id, "api_key_encrypted", encrypt_token(value))
            continue
        elif key == "domain":
            value = str(value).strip().replace("https://", "").replace("http://", "").strip("/")
            if len(value) > 253 or not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", value) or "." not in value:
                raise web.HTTPBadRequest(text="Invalid shortener domain")
        elif key == "verify_expire":
            if isinstance(value, bool) or not isinstance(value, int) or not 3600 <= value <= 2592000:
                raise web.HTTPBadRequest(text="Verification expiry must be 1-720 hours in seconds")
        elif key == "tutorial_enabled":
            if not isinstance(value, bool):
                raise web.HTTPBadRequest(text="tutorial_enabled must be boolean")
        elif key == "tutorial_link":
            if not isinstance(value, str) or (value and not value.startswith(("https://", "http://"))):
                raise web.HTTPBadRequest(text="Tutorial link must be an HTTP(S) URL")
            if len(value) > 2048:
                raise web.HTTPBadRequest(text="Tutorial link is too long")
        await main_db.update_shortener(bot_id, key, value)
    updated = await main_db.get_bot(bot_id)
    return web.json_response({"ok": True, **public_settings(updated)["shortener"]})


async def get_channels(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    docs = await WorkerDB(int(bot["_id"])).channels.find().to_list(length=500)
    return web.json_response({"channels": [{"id": int(d["_id"]), "mode": d.get("mode", "off")} for d in docs]})


async def add_channel(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    payload = await request.json()
    try:
        channel_id = int(payload.get("channel_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Use the numeric Telegram channel ID, e.g. -1001234567890")
    mode = payload.get("mode", "off")
    if mode not in {"off", "on"}:
        raise web.HTTPBadRequest(text="Channel mode must be off or on")
    await WorkerDB(int(bot["_id"])).add_channel(channel_id, mode)
    return web.json_response({"ok": True})


async def update_channel(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    try:
        channel_id = int(request.match_info["channel_id"])
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid channel ID")
    payload = await request.json()
    mode = payload.get("mode")
    if mode not in {"off", "on"}:
        raise web.HTTPBadRequest(text="Invalid channel mode")
    await WorkerDB(int(bot["_id"])).set_channel_mode(channel_id, mode)
    return web.json_response({"ok": True})


async def delete_channel(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    try:
        channel_id = int(request.match_info["channel_id"])
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid channel ID")
    await WorkerDB(int(bot["_id"])).rem_channel(channel_id)
    return web.json_response({"ok": True})


async def get_admins(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    ids = await WorkerDB(int(bot["_id"])).get_all_admins()
    return web.json_response({"admins": ids})


async def add_admin(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    payload = await request.json()
    try:
        admin_id = int(payload.get("user_id"))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text="Telegram user ID must be numeric")
    if admin_id <= 0:
        raise web.HTTPBadRequest(text="Invalid Telegram user ID")
    await WorkerDB(int(bot["_id"])).add_admin(admin_id)
    return web.json_response({"ok": True})


async def delete_admin(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    try:
        admin_id = int(request.match_info["admin_id"])
    except ValueError:
        raise web.HTTPBadRequest(text="Invalid admin ID")
    await WorkerDB(int(bot["_id"])).del_admin(admin_id)
    return web.json_response({"ok": True})


async def statistics(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    return web.json_response(await bot_stats(int(bot["_id"])))


async def bot_action(request: web.Request):
    user = await require_user(request)
    bot = await owned_bot(request, user)
    action = request.match_info["action"]
    engine = request.app["worker_engine"]
    bot_id = int(bot["_id"])
    running = engine.get_worker(bot_id) is not None
    try:
        if action == "stop":
            await engine.stop_worker(bot_id)
            await main_db.set_bot_active(bot_id, False)
        elif action == "start":
            if not running:
                await engine.start_worker(bot)
            if engine.get_worker(bot_id) is None:
                raise RuntimeError("Worker did not start; check its token and log channel")
            await main_db.set_bot_active(bot_id, True)
        elif action == "restart":
            await engine.stop_worker(bot_id)
            await engine.start_worker(bot)
            if engine.get_worker(bot_id) is None:
                raise RuntimeError("Worker did not restart; check its token and log channel")
            await main_db.set_bot_active(bot_id, True)
        else:
            raise web.HTTPBadRequest(text="Unknown action")
    except web.HTTPException:
        raise
    except Exception:
        log.exception("Mini App worker action failed for bot %s", bot_id)
        raise web.HTTPInternalServerError(text="Worker action failed. Check bot logs.")
    return web.json_response({"ok": True, "running": engine.get_worker(bot_id) is not None})


async def index(request: web.Request):
    return web.FileResponse(request.app["web_root"] / "index.html")


def create_app(main_bot, worker_engine, web_root):
    app = web.Application(client_max_size=64 * 1024)
    app["main_bot"] = main_bot
    app["worker_engine"] = worker_engine
    from pathlib import Path
    app["web_root"] = Path(web_root)
    app.router.add_get("/health", lambda request: web.json_response({"ok": True, "service": "miniapp"}))
    app.router.add_post("/api/auth", auth)
    app.router.add_get("/api/my-bots", my_bots)
    app.router.add_get("/api/bots/{bot_id}", get_bot)
    app.router.add_get("/api/bots/{bot_id}/settings", get_settings)
    app.router.add_patch("/api/bots/{bot_id}/settings", patch_settings)
    app.router.add_patch("/api/bots/{bot_id}/shortener", patch_shortener)
    app.router.add_get("/api/bots/{bot_id}/channels", get_channels)
    app.router.add_post("/api/bots/{bot_id}/channels", add_channel)
    app.router.add_patch("/api/bots/{bot_id}/channels/{channel_id}", update_channel)
    app.router.add_delete("/api/bots/{bot_id}/channels/{channel_id}", delete_channel)
    app.router.add_get("/api/bots/{bot_id}/admins", get_admins)
    app.router.add_post("/api/bots/{bot_id}/admins", add_admin)
    app.router.add_delete("/api/bots/{bot_id}/admins/{admin_id}", delete_admin)
    app.router.add_get("/api/bots/{bot_id}/stats", statistics)
    app.router.add_post("/api/bots/{bot_id}/actions/{action}", bot_action)
    app.router.add_get("/", index)
    app.router.add_get("/index.html", index)
    app.router.add_static("/assets/", str(app["web_root"] / "assets"), show_index=False)
    return app
