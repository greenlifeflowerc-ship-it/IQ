"""لوحة تحكم سطح المكتب — Desktop control panel (Tkinter).

نافذة مرتّبة تفتحها فتقدر:
  • تدخل توكن بوت تيليغرام ورقم حسابك (ID) وتحفظهم.
  • تكتب أمر الإعلان وتضغط Enter → يشتغل الإعلان محلياً على السماعات
    "كأنك أرسلته من البوت" حتى لو ما ربطت البوت.
  • تشغّل/توقف بوت تيليغرام اختيارياً، وتشوف سجل الإعلانات.

يعيد استخدام نفس مكوّنات النظام (BotCore / TTSEngine / الصوت المضبوط Hamed).
يُشغَّل بـ:  start.bat   أو   .venv\\Scripts\\pythonw.exe gui.py
"""
from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, scrolledtext, ttk

from bot.telegram_bot import build_application
from config import ROOT, load_config
from main import build_system

GUI_ACTOR = 10_000_001
GUI_NAME = "لوحة التحكم"

# لوحة ألوان نظيفة
NAVY = "#12325a"; BG = "#eef1f6"; CARD = "#ffffff"
ACCENT = "#2f6fed"; ACCENT_D = "#2159c9"
OK = "#1a9e5f"; DANGER = "#d1394a"; WARN = "#c47f17"
INK = "#1c2733"; MUTED = "#6b7785"; LINE = "#dce1e8"; CHIP = "#e8effc"

EXAMPLES = [
    ("🛫 مغادرة", "IA 215 IST G 24"),
    ("🛬 وصول", "IA A 215 IST"),
    ("📣 نداء أخير", "IA F 215 IST G 24"),
    ("👤 نداء مسافر", "N محمد"),
]


def _write_env_var(key: str, value: str) -> None:
    path = os.path.join(ROOT, ".env")
    lines = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    out, found = [], False
    for ln in lines:
        if ln.strip().startswith(key + "="):
            out.append(f"{key}={value}"); found = True
        else:
            out.append(ln)
    if not found:
        out.append(f"{key}={value}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(out) + "\n")


class ControlPanel:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.cfg = load_config()
        self.cfg.validate()
        self.ctx = build_system(self.cfg, dry_run=False)
        self.ctx.auth.admins.add(GUI_ACTOR)

        self.bot_thread = None
        self.bot_app = None
        self.bot_loop = None

        root.title("نظام إعلانات مطار بغداد الدولي")
        root.geometry("820x660")
        root.minsize(720, 600)
        root.configure(bg=BG)

        self._setup_styles()
        self._build_ui()
        self._refresh_status()
        self._warm_up()

    # ─────────────────────────────────────────────── styles
    def _setup_styles(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("TNotebook", background=BG, borderwidth=0)
        st.configure("TNotebook.Tab", padding=(20, 9), font=("Segoe UI", 10))
        st.map("TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", ACCENT)])
        st.configure("Card.TFrame", background=CARD)
        st.configure("BG.TFrame", background=BG)
        st.configure("Primary.TButton", background=ACCENT, foreground="white",
                     font=("Segoe UI", 12, "bold"), padding=(20, 11), borderwidth=0)
        st.map("Primary.TButton", background=[("active", ACCENT_D)])
        st.configure("Ghost.TButton", background="#f1f4f9", foreground=INK,
                     font=("Segoe UI", 10), padding=(14, 9), borderwidth=0)
        st.map("Ghost.TButton", background=[("active", "#e2e8f1")])
        st.configure("Danger.TButton", background="#fdecec", foreground=DANGER,
                     font=("Segoe UI", 10), padding=(14, 9), borderwidth=0)
        st.map("Danger.TButton", background=[("active", "#f8dada")])
        st.configure("Chip.TButton", background=CHIP, foreground=ACCENT,
                     font=("Segoe UI", 9), padding=(11, 6), borderwidth=0)
        st.map("Chip.TButton", background=[("active", "#d7e4fc")])
        st.configure("Save.TButton", background=OK, foreground="white",
                     font=("Segoe UI", 10, "bold"), padding=(16, 9), borderwidth=0)
        st.map("Save.TButton", background=[("active", "#158048")])
        st.configure("Big.TEntry", padding=8)

    # ─────────────────────────────────────────────── layout
    def _build_ui(self):
        # header
        h = tk.Frame(self.root, bg=NAVY, height=64)
        h.pack(fill="x"); h.pack_propagate(False)
        tk.Label(h, text="🛫  مطار بغداد الدولي — نظام الإعلانات",
                 bg=NAVY, fg="white", font=("Segoe UI", 15, "bold")).pack(side="left", padx=18)
        self.pill_state = tk.Label(h, font=("Segoe UI", 9, "bold"), padx=10, pady=3)
        self.pill_state.pack(side="right", padx=(4, 16))
        self.pill_bot = tk.Label(h, font=("Segoe UI", 9, "bold"), padx=10, pady=3)
        self.pill_bot.pack(side="right", padx=4)

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True, padx=14, pady=(12, 4))
        self._tab_announce(nb)
        self._tab_settings(nb)
        self._tab_log(nb)

        self.status = tk.Label(self.root, text="", anchor="w", bg="#e4e8ef", fg=MUTED,
                               font=("Segoe UI", 9), padx=12, pady=5)
        self.status.pack(fill="x", side="bottom")

    def _card(self, parent):
        outer = tk.Frame(parent, bg=LINE)
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        return outer, inner

    def _tab_announce(self, nb):
        tab = tk.Frame(nb, bg=BG); nb.add(tab, text="📢  بث إعلان")
        pad = tk.Frame(tab, bg=BG); pad.pack(fill="both", expand=True, padx=16, pady=14)

        # --- input card
        oc, c = self._card(pad); oc.pack(fill="x")
        inner = tk.Frame(c, bg=CARD); inner.pack(fill="x", padx=18, pady=16)
        tk.Label(inner, text="اكتب أمر الإعلان ثم اضغط Enter", bg=CARD, fg=INK,
                 font=("Segoe UI", 12, "bold")).pack(anchor="w")

        self.cmd = tk.Entry(inner, font=("Consolas", 16), relief="flat",
                            bg="#f5f7fb", fg=INK, insertbackground=INK)
        self.cmd.pack(fill="x", pady=(10, 4), ipady=9)
        self.cmd.bind("<Return>", lambda e: self.broadcast())
        self.cmd.focus()

        chips = tk.Frame(inner, bg=CARD); chips.pack(fill="x", pady=(4, 2))
        tk.Label(chips, text="أمثلة سريعة:", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left")
        for label, tpl in EXAMPLES:
            ttk.Button(chips, text=label, style="Chip.TButton",
                       command=lambda t=tpl: self._fill(t)).pack(side="left", padx=4)

        btns = tk.Frame(inner, bg=CARD); btns.pack(fill="x", pady=(14, 2))
        ttk.Button(btns, text="📢  بث", style="Primary.TButton",
                   command=self.broadcast).pack(side="left")
        ttk.Button(btns, text="🔎  معاينة", style="Ghost.TButton",
                   command=self.preview).pack(side="left", padx=8)
        self.kill_btn = ttk.Button(btns, text="🛑  إيقاف الطوارئ", style="Danger.TButton",
                                   command=self.toggle_kill)
        self.kill_btn.pack(side="right")

        # --- result card
        oc2, c2 = self._card(pad); oc2.pack(fill="both", expand=True, pady=(14, 0))
        r = tk.Frame(c2, bg=CARD); r.pack(fill="both", expand=True, padx=18, pady=16)
        self.res_status = tk.Label(r, text="جاهز — اكتب أمراً وابدأ.", bg=CARD, fg=MUTED,
                                   font=("Segoe UI", 11, "bold"), anchor="w")
        self.res_status.pack(fill="x")
        self.res_ar = tk.Label(r, text="", bg=CARD, fg=INK, font=("Segoe UI", 16),
                               wraplength=700, justify="right", anchor="e")
        self.res_ar.pack(fill="x", pady=(12, 6))
        self.res_en = tk.Label(r, text="", bg=CARD, fg=MUTED, font=("Segoe UI", 11),
                               wraplength=700, justify="left", anchor="w")
        self.res_en.pack(fill="x")

    def _tab_settings(self, nb):
        tab = tk.Frame(nb, bg=BG); nb.add(tab, text="⚙️  الإعدادات")
        oc, c = self._card(tab); oc.pack(fill="x", padx=16, pady=14)
        f = tk.Frame(c, bg=CARD); f.pack(fill="x", padx=20, pady=18)

        tk.Label(f, text="توكن بوت تيليغرام (من @BotFather)", bg=CARD, fg=INK,
                 font=("Segoe UI", 11, "bold")).grid(row=0, column=0, sticky="w", columnspan=2)
        self.token = tk.Entry(f, font=("Consolas", 11), show="•", relief="flat",
                              bg="#f5f7fb", width=54)
        self.token.grid(row=1, column=0, sticky="we", pady=(6, 2), ipady=6)
        cur = self.cfg.secret("TELEGRAM_BOT_TOKEN")
        if cur:
            self.token.insert(0, cur)
        self.show_tok = tk.IntVar()
        tk.Checkbutton(f, text="إظهار", variable=self.show_tok, bg=CARD, fg=MUTED,
                       activebackground=CARD, selectcolor=CARD,
                       command=lambda: self.token.config(show="" if self.show_tok.get() else "•")
                       ).grid(row=1, column=1, padx=8)

        tk.Label(f, text="رقم حسابك في تيليغرام (ID) — يصير أدمن", bg=CARD, fg=INK,
                 font=("Segoe UI", 11, "bold")).grid(row=2, column=0, sticky="w", pady=(16, 0), columnspan=2)
        self.uid = tk.Entry(f, font=("Consolas", 11), relief="flat", bg="#f5f7fb", width=28)
        self.uid.grid(row=3, column=0, sticky="w", pady=(6, 2), ipady=6)
        admins = self.cfg.get("telegram.admins") or []
        if admins:
            self.uid.insert(0, str(admins[0]))

        ttk.Button(f, text="💾  حفظ الإعدادات", style="Save.TButton",
                   command=self.save_settings).grid(row=4, column=0, sticky="w", pady=(18, 6))
        tk.Frame(f, bg=LINE, height=1).grid(row=5, column=0, columnspan=2, sticky="we", pady=12)

        tk.Label(f, text="بوت تيليغرام (اختياري — خانة البث تشتغل بدونه)", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 10)).grid(row=6, column=0, sticky="w", columnspan=2)
        self.bot_btn = ttk.Button(f, text="▶️  تشغيل بوت تيليغرام", style="Ghost.TButton",
                                  command=self.toggle_bot)
        self.bot_btn.grid(row=7, column=0, sticky="w", pady=8)
        f.columnconfigure(0, weight=1)

        tk.Label(tab, text="ملاحظة: لا تشغّل البوت من هنا ومن main.py بنفس الوقت.",
                 bg=BG, fg=WARN, font=("Segoe UI", 9)).pack(anchor="w", padx=22)

    def _tab_log(self, nb):
        tab = tk.Frame(nb, bg=BG); nb.add(tab, text="📜  السجل")
        top = tk.Frame(tab, bg=BG); top.pack(fill="x", padx=16, pady=(12, 4))
        ttk.Button(top, text="🔄 تحديث", style="Ghost.TButton",
                   command=self.refresh_log).pack(side="left")
        tk.Label(top, text="آخر الإعلانات", bg=BG, fg=MUTED).pack(side="left", padx=10)
        self.log = scrolledtext.ScrolledText(tab, height=20, font=("Consolas", 10),
                                             wrap="none", state="disabled", relief="flat", bg=CARD)
        self.log.pack(fill="both", expand=True, padx=16, pady=(6, 14))
        self.refresh_log()

    # ─────────────────────────────────────────────── actions
    def _fill(self, text):
        self.cmd.delete(0, "end"); self.cmd.insert(0, text); self.cmd.focus()

    def _run_bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def _set_status(self, text, color=MUTED):
        self.res_status.config(text=text, fg=color)

    def broadcast(self):
        cmd = self.cmd.get().strip()
        if not cmd:
            return
        self._set_status("⏳ جاري التوليد والتشغيل ...", ACCENT)
        self.res_ar.config(text=""); self.res_en.config(text="")

        def work():
            reply = self.ctx.core.handle_command(GUI_ACTOR, GUI_NAME, cmd)
            if reply.needs_confirmation and reply.confirm_token:
                self.root.after(0, lambda: self._ask_confirm(reply.confirm_token, cmd))
            else:
                self.root.after(0, lambda: self._show_reply(reply, clear=reply.ok))
        self._run_bg(work)

    def _ask_confirm(self, token, cmd):
        if messagebox.askyesno("تأكيد", f"إعلان يتطلب تأكيداً:\n\n{cmd}\n\nهل تبثّه؟"):
            self._set_status("⏳ جاري البث ...", ACCENT)
            self._run_bg(lambda: self.root.after(
                0, lambda: self._show_reply(self.ctx.core.confirm(GUI_ACTOR, token), clear=True)))
        else:
            self._set_status("🚫 أُلغي.", DANGER)

    def preview(self):
        cmd = self.cmd.get().strip()
        if not cmd:
            return
        self._set_status("⏳ جاري المعاينة (بدون بث) ...", ACCENT)

        def work():
            reply = self.ctx.core.preview(GUI_ACTOR, GUI_NAME, cmd)
            if reply.ok and reply.audio_path:
                self._play_file(reply.audio_path)
            self.root.after(0, lambda: self._show_reply(reply, clear=False, tag="🔎 معاينة"))
        self._run_bg(work)

    def _play_file(self, path):
        try:
            import soundfile as sf
            import sounddevice as sd
            data, sr = sf.read(path, dtype="float32")
            sd.play(data, sr); sd.wait()
        except Exception as exc:
            self.root.after(0, lambda: self._append_log(f"تعذّر التشغيل: {exc}"))

    def _show_reply(self, reply, clear=False, tag="📢 بث"):
        self._set_status(f"{tag} — {reply.text}", OK if reply.ok else DANGER)
        self.res_ar.config(text=reply.text_ar or "")
        self.res_en.config(text=reply.text_en or "")
        if clear:
            self.cmd.delete(0, "end")
        self.refresh_log(); self._refresh_status()

    def toggle_kill(self):
        if self.ctx.auth.paused:
            self.ctx.auth.resume(); self._set_status("▶️ استؤنف البث.", OK)
        else:
            self.ctx.auth.kill(); self._set_status("🛑 أُوقف البث. اضغط ثانية للاستئناف.", DANGER)
        self._refresh_status()

    def save_settings(self):
        token = self.token.get().strip(); uid = self.uid.get().strip()
        if token:
            _write_env_var("TELEGRAM_BOT_TOKEN", token)
            os.environ["TELEGRAM_BOT_TOKEN"] = token
        if uid:
            try:
                self.ctx.auth.add_admin(int(uid))
            except ValueError:
                messagebox.showerror("خطأ", "رقم الحساب لازم يكون أرقاماً فقط."); return
        messagebox.showinfo("تم", "حُفظت الإعدادات ✅"); self._refresh_status()

    def toggle_bot(self):
        if self.bot_thread and self.bot_thread.is_alive():
            self.stop_bot()
        else:
            self.start_bot()

    def start_bot(self):
        token = os.environ.get("TELEGRAM_BOT_TOKEN") or self.cfg.secret("TELEGRAM_BOT_TOKEN")
        if not token:
            messagebox.showerror("خطأ", "أدخل توكن البوت واحفظه أولاً (تبويب الإعدادات)."); return

        def run():
            import asyncio
            loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
            self.bot_loop = loop
            try:
                self.bot_app = build_application(
                    token, self.ctx.core, os.path.join(self.ctx.cache_dir, "voice"))
                self.root.after(0, self._refresh_status)
                self.bot_app.run_polling(stop_signals=None, close_loop=False)
            except Exception as exc:
                self.root.after(0, lambda: self._append_log(f"البوت توقف: {exc}"))
            finally:
                self.bot_app = None
                self.root.after(0, self._refresh_status)

        self.bot_thread = threading.Thread(target=run, daemon=True, name="tgbot")
        self.bot_thread.start()
        self.root.after(500, self._refresh_status)

    def stop_bot(self):
        app, loop = self.bot_app, self.bot_loop
        if app and loop:
            try:
                loop.call_soon_threadsafe(app.stop_running)
            except Exception:
                pass
        self.root.after(700, self._refresh_status)

    # ─────────────────────────────────────────────── helpers
    def _warm_up(self):
        """تسخين اتصال edge في الخلفية ليكون أول إعلان أسرع."""
        def w():
            try:
                self.ctx.tts.synthesize_english("ready")
            except Exception:
                pass
        self._run_bg(w)

    def _bot_running(self):
        return bool(self.bot_thread and self.bot_thread.is_alive() and self.bot_app)

    def _append_log(self, msg):
        self.log.config(state="normal"); self.log.insert("1.0", msg + "\n")
        self.log.config(state="disabled")

    def refresh_log(self):
        rows = self.ctx.audit.recent(limit=40)
        self.log.config(state="normal"); self.log.delete("1.0", "end")
        for r in rows:
            self.log.insert("end",
                f"{r['ts_utc']}  {r['status']:7}  {r['type']:12}  "
                f"{(r['operator_name'] or r['operator_id'] or ''):14}  {r['command_raw'] or ''}\n")
        self.log.config(state="disabled")

    def _pill(self, widget, text, fg, bg):
        widget.config(text=text, fg=fg, bg=bg)

    def _refresh_status(self):
        c = self.ctx.audit.counts()
        voice = self.cfg.get("tts.edge.arabic_voice")
        eng = self.cfg.get("tts.primary")
        self.status.config(text=f"الصوت: {voice}   |   المحرّك: {eng}   |   "
                                f"إعلانات: {c['total']}  (نجاح {c['success']} / فشل {c['failed']})")
        if self.ctx.auth.paused:
            self._pill(self.pill_state, "⏸ متوقف", "#7a4a00", "#ffd8a8")
        else:
            self._pill(self.pill_state, "● مباشر", "#0a5c33", "#c3f0d6")
        if self._bot_running():
            self._pill(self.pill_bot, "🤖 البوت يعمل", "#0a5c33", "#c3f0d6")
            self.bot_btn.config(text="⏹️  إيقاف بوت تيليغرام")
        else:
            self._pill(self.pill_bot, "🤖 البوت متوقف", "#555", "#dfe4ec")
            self.bot_btn.config(text="▶️  تشغيل بوت تيليغرام")
        self.kill_btn.config(text="▶️  استئناف البث" if self.ctx.auth.paused else "🛑  إيقاف الطوارئ")


def main():
    root = tk.Tk()
    ControlPanel(root)
    root.mainloop()


if __name__ == "__main__":
    main()
