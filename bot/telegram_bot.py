"""Telegram bot (BUILD_SPEC §5/§10).

The *business logic* lives in :class:`BotCore`, which is framework-agnostic and
fully unit-testable (no Telegram objects, no network). The thin python-telegram-bot
wiring at the bottom extracts ``(user_id, name, text)`` from updates and offloads
the blocking work (TTS + ffmpeg + playback) to a worker thread.

Flow for a text command: authorize → kill-switch → parse → (confirm if required)
→ rate-limit → build bilingual text → synthesize → play on zones → audit. Every
attempt (including unauthorized/malformed/failed) writes exactly one audit row.
"""
from __future__ import annotations

import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Callable

from bot.parser import Intent, ParseError, parse
from nlp.arabic_text import resolve_name
from nlp.dictionaries.airlines import get_airline
from nlp.dictionaries.destinations import get_destination
from templates.announcements import (
    ARRIVAL,
    DEPARTURE,
    DIRECT_VOICE,
    FINAL_CALL,
    PAGING,
    build_announcement,
)
from tts.errors import TTSError

log = logging.getLogger("bot.core")

_CONFIRM_TTL = 120.0  # seconds a pending confirmation stays valid


@dataclass
class Reply:
    text: str
    ok: bool = True
    needs_confirmation: bool = False
    confirm_token: str | None = None
    audio_path: str | None = None
    text_ar: str | None = None
    text_en: str | None = None


@dataclass
class _Pending:
    user_id: int
    user_name: str
    intent: Intent
    created: float


@dataclass
class BotCore:
    auth: object
    tts_engine: object
    audit: object
    router: object
    overrides: object = None
    default_zones: list[str] = field(default_factory=lambda: ["general"])
    clock: Callable[[], float] = time.monotonic

    def __post_init__(self):
        self._pending: dict[str, _Pending] = {}

    # -- public entry points ----------------------------------------------
    def handle_command(self, user_id: int, user_name: str, text: str) -> Reply:
        if not self.auth.is_authorized(user_id):
            self._audit_unauthorized(user_id, user_name, text)
            return Reply("⛔ غير مصرَّح لك بالبث. / You are not authorized.", ok=False)

        if self.auth.paused:
            return Reply(
                "⏸️ البث متوقف مؤقتاً بواسطة مفتاح الإيقاف. / Broadcasting is paused (kill-switch).",
                ok=False,
            )

        try:
            intent = parse(text)
        except ParseError as exc:
            self.audit.record_failure(
                error=f"parse: {exc.reason}", operator_id=user_id,
                operator_name=user_name, command_raw=text, type="malformed",
            )
            return Reply(exc.message, ok=False)

        if self.auth.needs_confirmation(intent.type):
            token = self._stage(user_id, user_name, intent)
            return Reply(
                "⚠️ تأكيد مطلوب لهذا الإعلان. / Please confirm this announcement.",
                ok=True, needs_confirmation=True, confirm_token=token,
            )

        return self._execute(user_id, user_name, intent)

    def handle_voice(self, user_id: int, user_name: str, audio_path: str) -> Reply:
        """Direct-voice passthrough — plays the operator's audio as-is (§5)."""
        if not self.auth.is_authorized(user_id):
            self._audit_unauthorized(user_id, user_name, "(voice message)")
            return Reply("⛔ غير مصرَّح لك بالبث. / You are not authorized.", ok=False)
        if self.auth.paused:
            return Reply("⏸️ البث متوقف مؤقتاً. / Broadcasting is paused.", ok=False)
        if not self.auth.check_rate_limit(user_id):
            self.audit.record_failure(
                error="rate_limited", operator_id=user_id, operator_name=user_name,
                command_raw="(voice message)", type=DIRECT_VOICE,
            )
            return Reply("🚦 تجاوزت الحد المسموح، انتظر قليلاً. / Rate limit exceeded.", ok=False)

        zones = list(self.default_zones)
        try:
            self.router.play(audio_path, zones)
        except Exception as exc:
            self.audit.record_failure(
                error=f"playback: {exc}", operator_id=user_id, operator_name=user_name,
                command_raw="(voice message)", type=DIRECT_VOICE,
                audio_path=audio_path, zones=",".join(zones),
            )
            return Reply("📢 فشل التشغيل. / Playback failed.", ok=False)

        self.audit.record_success(
            operator_id=user_id, operator_name=user_name, command_raw="(voice message)",
            type=DIRECT_VOICE, audio_path=audio_path, zones=",".join(zones),
        )
        return Reply("✅ تم بث الرسالة الصوتية. / Voice message broadcast.", audio_path=audio_path)

    def confirm(self, user_id: int, token: str) -> Reply:
        pending = self._pending.get(token)
        if not pending or pending.user_id != user_id:
            return Reply("❔ تأكيد غير صالح. / Invalid confirmation.", ok=False)
        if self.clock() - pending.created > _CONFIRM_TTL:
            self._pending.pop(token, None)
            return Reply("⌛ انتهت صلاحية التأكيد. / Confirmation expired.", ok=False)
        self._pending.pop(token, None)
        return self._execute(pending.user_id, pending.user_name, pending.intent)

    def cancel(self, user_id: int, token: str) -> Reply:
        pending = self._pending.get(token)
        if pending and pending.user_id == user_id:
            self._pending.pop(token, None)
        return Reply("🚫 تم الإلغاء. / Cancelled.", ok=True)

    def kill(self, user_id: int) -> Reply:
        if not self.auth.is_admin(user_id):
            return Reply("⛔ هذا الأمر للمشرفين فقط. / Admin only.", ok=False)
        self.auth.kill()          # sets paused + fires on_kill (router.stop)
        try:
            self.router.stop()
        except Exception:
            pass
        return Reply("🛑 تم إيقاف البث فوراً. / Broadcasting halted.", ok=True)

    def resume(self, user_id: int) -> Reply:
        if not self.auth.is_admin(user_id):
            return Reply("⛔ هذا الأمر للمشرفين فقط. / Admin only.", ok=False)
        self.auth.resume()
        return Reply("▶️ استؤنف البث. / Broadcasting resumed.", ok=True)

    def preview(self, user_id: int, user_name: str, text: str) -> Reply:
        """Dry-run (§12): generate text + audio WITHOUT broadcasting or logging
        a success. Authorization still applies."""
        if not self.auth.is_authorized(user_id):
            return Reply("⛔ غير مصرَّح لك. / Not authorized.", ok=False)
        try:
            intent = parse(text)
            text_ar, text_en = self._build_texts(intent)
        except Exception as exc:
            msg = getattr(exc, "message", str(exc))
            return Reply(msg, ok=False)
        try:
            ann = self.tts_engine.synthesize_announcement(text_ar, text_en)
        except TTSError as exc:
            return Reply(f"🔇 فشل توليد الصوت: {exc} / TTS failed.", ok=False,
                         text_ar=text_ar, text_en=text_en)
        return Reply(
            "🔎 معاينة (لم تُبث) / Preview (not broadcast).",
            ok=True, audio_path=ann.path, text_ar=text_ar, text_en=text_en,
        )

    def status(self) -> str:
        counts = self.audit.counts()
        return (
            f"paused={self.auth.paused} | broadcasts total={counts['total']} "
            f"success={counts['success']} failed={counts['failed']}"
        )

    # -- internals ---------------------------------------------------------
    def _execute(self, user_id: int, user_name: str, intent: Intent) -> Reply:
        if not self.auth.check_rate_limit(user_id):
            self.audit.record_failure(
                error="rate_limited", operator_id=user_id, operator_name=user_name,
                command_raw=intent.raw, type=intent.type,
            )
            return Reply("🚦 تجاوزت الحد المسموح، انتظر قليلاً. / Rate limit exceeded.", ok=False)

        try:
            text_ar, text_en = self._build_texts(intent)
        except Exception as exc:
            self.audit.record_failure(
                error=f"text: {exc}", operator_id=user_id, operator_name=user_name,
                command_raw=intent.raw, type=intent.type, airline=intent.airline,
                flight=intent.flight, dest=intent.dest, gate=intent.gate,
            )
            return Reply(f"⚠️ تعذّر بناء النص: {exc} / Could not build text.", ok=False)

        try:
            ann = self.tts_engine.synthesize_announcement(text_ar, text_en)
        except TTSError as exc:
            self.audit.record_failure(
                error=f"tts: {exc}", operator_id=user_id, operator_name=user_name,
                command_raw=intent.raw, type=intent.type, airline=intent.airline,
                flight=intent.flight, dest=intent.dest, gate=intent.gate,
                text_ar=text_ar, text_en=text_en,
            )
            return Reply("🔇 فشل توليد الصوت (سيتم تنبيه المشرف). / TTS failed (admin alerted).", ok=False)

        zones = list(self.default_zones)
        try:
            self.router.play(ann.path, zones)
        except Exception as exc:
            self.audit.record_failure(
                error=f"playback: {exc}", operator_id=user_id, operator_name=user_name,
                command_raw=intent.raw, type=intent.type, airline=intent.airline,
                flight=intent.flight, dest=intent.dest, gate=intent.gate,
                text_ar=text_ar, text_en=text_en, audio_path=ann.path, zones=",".join(zones),
            )
            return Reply("📢 فشل التشغيل على مكبرات الصوت. / Playback failed.", ok=False)

        self.audit.record_success(
            operator_id=user_id, operator_name=user_name, command_raw=intent.raw,
            type=intent.type, airline=intent.airline, flight=intent.flight,
            dest=intent.dest, gate=intent.gate, text_ar=text_ar, text_en=text_en,
            audio_path=ann.path, zones=",".join(zones),
        )
        return Reply(self._success_msg(intent, zones), audio_path=ann.path,
                     text_ar=text_ar, text_en=text_en)

    def _build_texts(self, intent: Intent) -> tuple[str, str]:
        if intent.type == PAGING:
            res = resolve_name(intent.name, self.overrides)
            return build_announcement(PAGING, name_ar=res.text)

        airline = get_airline(intent.airline)
        dest = get_destination(intent.dest)
        kwargs = dict(
            airline_ar=airline["ar"], airline_en=airline["en"], flight=intent.flight,
            dest_ar=dest["ar"], dest_en=dest["en"],
        )
        if intent.type in (DEPARTURE, FINAL_CALL):
            kwargs["gate"] = intent.gate
        return build_announcement(intent.type, **kwargs)

    def _stage(self, user_id: int, user_name: str, intent: Intent) -> str:
        token = secrets.token_urlsafe(8)
        self._pending[token] = _Pending(user_id, user_name, intent, self.clock())
        return token

    def _audit_unauthorized(self, user_id: int, user_name: str, text: str) -> None:
        log.warning("unauthorized command from %s (%s): %r", user_id, user_name, text)
        self.audit.record_failure(
            error="unauthorized", operator_id=user_id, operator_name=user_name,
            command_raw=text, type="unauthorized",
        )

    @staticmethod
    def _success_msg(intent: Intent, zones: list[str]) -> str:
        label = {
            DEPARTURE: "مغادرة / Departure", FINAL_CALL: "نداء أخير / Final call",
            ARRIVAL: "وصول / Arrival", PAGING: "نداء مسافر / Paging",
        }.get(intent.type, intent.type)
        return f"✅ تم البث ({label}) على {', '.join(zones)}."


# =============================================================================
# python-telegram-bot wiring (imported lazily so BotCore stays import-light)
# =============================================================================

def build_application(token: str, core: BotCore, download_dir: str):
    """Build a configured PTB Application. Requires ``python-telegram-bot``."""
    import asyncio
    import os

    from telegram import (
        InlineKeyboardButton,
        InlineKeyboardMarkup,
        Update,
    )
    from telegram.ext import (
        Application,
        CallbackQueryHandler,
        CommandHandler,
        ContextTypes,
        MessageHandler,
        filters,
    )

    os.makedirs(download_dir, exist_ok=True)

    def _who(update: Update):
        u = update.effective_user
        name = " ".join(filter(None, [getattr(u, "first_name", None), getattr(u, "last_name", None)])) or (
            getattr(u, "username", None) or str(u.id))
        return u.id, name

    async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        from bot.parser import USAGE
        await update.message.reply_text(
            "🛫 نظام إعلانات المطار.\n" + USAGE)

    async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        await update.message.reply_text(core.status())

    async def cmd_whoami(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid, name = _who(update)
        await update.message.reply_text(f"id={uid} name={name} role={core.auth.role(uid)}")

    async def cmd_kill(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid, _ = _who(update)
        await update.message.reply_text(core.kill(uid).text)

    async def cmd_resume(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid, _ = _who(update)
        await update.message.reply_text(core.resume(uid).text)

    def _confirm_kb(token: str) -> "InlineKeyboardMarkup":
        return InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ تأكيد / Confirm", callback_data=f"confirm:{token}"),
            InlineKeyboardButton("🚫 إلغاء / Cancel", callback_data=f"cancel:{token}"),
        ]])

    async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid, name = _who(update)
        text = update.message.text
        reply = await asyncio.to_thread(core.handle_command, uid, name, text)
        if reply.needs_confirmation and reply.confirm_token:
            await update.message.reply_text(reply.text, reply_markup=_confirm_kb(reply.confirm_token))
        else:
            await update.message.reply_text(reply.text)

    async def on_voice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        uid, name = _who(update)
        msg = update.message
        media = msg.voice or msg.audio
        tg_file = await ctx.bot.get_file(media.file_id)
        dest = os.path.join(download_dir, f"voice_{media.file_id}.ogg")
        await tg_file.download_to_drive(dest)
        reply = await asyncio.to_thread(core.handle_voice, uid, name, dest)
        await msg.reply_text(reply.text)

    async def on_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        query = update.callback_query
        await query.answer()
        uid = query.from_user.id
        action, _, token = (query.data or "").partition(":")
        if action == "confirm":
            reply = await asyncio.to_thread(core.confirm, uid, token)
        else:
            reply = await asyncio.to_thread(core.cancel, uid, token)
        await query.edit_message_text(reply.text)

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler(["start", "help"], cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("whoami", cmd_whoami))
    app.add_handler(CommandHandler("kill", cmd_kill))
    app.add_handler(CommandHandler("resume", cmd_resume))
    app.add_handler(CallbackQueryHandler(on_callback))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    return app


__all__ = ["BotCore", "Reply", "build_application"]
