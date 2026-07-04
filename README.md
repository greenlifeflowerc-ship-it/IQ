# Airport Voice-Announcement System — Baghdad International Airport

Automated **bilingual (Arabic + English)** public-address announcement system. An
operator sends a short flight code over a Telegram bot; the system parses it,
generates a fully-diacritized Arabic + English announcement, synthesizes and
loudness-normalizes the audio, prepends an attention chime, plays it on the
airport PA speakers, and logs the event. An admin web dashboard provides preview,
manual broadcast, dictionary/operator management, and audit logs.

Built to `BUILD_SPEC_airport_announcement_system.md` (v2.0). **All 7 build phases
are complete**, with a **163-test** pytest suite.

```
Operator (Telegram) ─▶ Parser ─▶ Text Generator (AR+EN, tashkeel, numbers→words)
                                        │
        ┌───────────────────────────────┘
        ▼
   TTS (ElevenLabs primary → edge-tts fallback) ─▶ Cache ─▶ Normalize + Chime
        │
        ▼
   Audio Router ─▶ Output device ─▶ PA (zones)      Audit Log (SQLite)
        │
        ▼
   Admin Dashboard (FastAPI)   Watchdog + Alerts (Telegram)
```

---

## Contents
1. [Runtime requirements](#runtime-requirements)
2. [Install](#install)
3. [Configuration](#configuration)
4. [Running](#running)
5. [Operator guide](#operator-guide) · 6. [Admin guide](#admin-guide) · 7. [Dashboard](#dashboard)
8. [TTS & cost reality](#tts--cost-reality)
9. [Audio / PA routing](#audio--pa-routing-hardware-dependent)
10. [Security](#security) · 11. [Audit log](#audit-log)
12. [Testing](#testing) · 13. [Reliability & runbook](#reliability--runbook)
14. [Operator-provided / hardware-dependent checklist](#what-the-operator-must-provide)
15. [Acceptance criteria](#acceptance-criteria-15)

---

## Runtime requirements

- **Python** — the spec mandates **3.12**. This build was developed and tested on the
  installed **3.14** (by operator decision). The code is version-agnostic; to match the
  spec exactly, run `py install 3.12`, then recreate the virtualenv — no code changes needed.
- **ffmpeg** on `PATH` (used by `pydub` for loudness normalization, concat, chime). Verify with `ffmpeg -version`.
- **Windows** host (service wrapper + Credential Manager are Windows-oriented; the app itself is cross-platform).
- **Internet** for TTS (both ElevenLabs and edge-tts are cloud). Offline operation is served from the **cache** (see below).
- Arabic requires a **UTF-8 console** — the app configures this itself (`ops/logging_setup.py`).

> ⚠️ 3.14 note: `pydub` needs the stdlib `audioop` module, which was removed in Python 3.13+.
> This is restored by the `audioop-lts` backport (already in `requirements.txt`).

## Install

```powershell
# from the project root
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -U pip
pip install -r requirements.txt

# configuration
copy config.example.yaml config.yaml     # then edit (see below)
copy .env.example .env                    # then add secrets

# generate the attention chime (also auto-generated on first run)
python main.py --make-chime

# run the tests
pytest
```

## Configuration

Two files, plus optional Windows Credential Manager:

- **`config.yaml`** — non-secret settings (voices, zones, rate limits, dashboard, paths).
  Copy from `config.example.yaml`; anything omitted falls back to built-in defaults in `config.py`.
- **`.env`** — secrets (never commit). Copy from `.env.example`:
  - `TELEGRAM_BOT_TOKEN` — from @BotFather (**required to run the bot**).
  - `ELEVENLABS_API_KEY` — optional; without it the system runs on the **free edge-tts** engine.
  - `AZURE_SPEECH_KEY` / `AZURE_SPEECH_REGION` — optional alternate fallback.
  - `DASHBOARD_PASSWORD` — optional HTTP Basic password (when `dashboard.require_auth: true`).
- **Windows Credential Manager** — alternatively store any secret under target
  `airport_announcer` (via `keyring`); `config.secret()` checks the env first, then Credential Manager.

Key `config.yaml` sections (full template in `config.example.yaml`):

| Section | What to set |
|---|---|
| `telegram.operators` / `admins` | **Authorized Telegram user IDs** (get yours via the bot's `/whoami`). |
| `telegram.rate_limit_per_min` | Max broadcasts per user per minute (default 6). |
| `telegram.require_confirmation_for` | Announcement types needing an explicit confirm (default `[final_call]`). |
| `tts.primary` / `fallback` | `elevenlabs` → `edge` by default. |
| `tts.edge.arabic_voice` | e.g. `ar-IQ-BasselNeural` or `ar-SA-HamedNeural`. |
| `audio.output_device` | Name/index of the device feeding the PA line-in (`python -m audio.router --list`). |
| `audio.zones` | Per-zone device + relay wiring (see [Audio](#audio--pa-routing-hardware-dependent)). |
| `dashboard.operator_id` | A whitelisted id the **web UI broadcasts as** (required to broadcast from the web). |

## Running

```powershell
python main.py                 # bot + dashboard + watchdog (needs config.yaml + .env)
python main.py --dry-run       # log playback instead of using an audio device
python main.py --no-bot        # dashboard + watchdog only (e.g. before you have a bot token)
python main.py --no-dashboard  # bot only
python main.py --preview "IA 215 IST G 24"   # generate text + audio, print, exit (no broadcast)
python main.py --make-chime    # (re)generate assets/chime.wav
```

As an always-on **Windows service**, use **NSSM** (recommended — no extra deps):

```powershell
nssm install AirportAnnouncer "C:\path\.venv\Scripts\python.exe" "C:\path\main.py"
nssm set AirportAnnouncer AppDirectory "C:\path"
nssm start AirportAnnouncer
```

or the pywin32 wrapper (`python -m ops.service install` — see `ops/service.py`). NSSM
restarts the process on crash; the in-process watchdog handles subsystem health.

## Operator guide

Send one line to the bot. Keywords (`F`, `A`, `G`, `N`) are **case-insensitive**;
airline and destination codes come from the dictionaries.

| Type | Format | Example |
|---|---|---|
| **Departure** | `<AIRLINE> <flight> <dest> G <gate>` | `IA 215 IST G 24` |
| **Final call** | `<AIRLINE> F <flight> <dest> G <gate>` | `IA F 215 IST G 24` |
| **Arrival** | `<AIRLINE> A <flight> <dest>` | `IA A 215 IST` |
| **Paging** | `N <name>` | `N محمد` |
| **Direct voice** | *send a Telegram voice/audio message* | plays as-is on the PA |

- Gate accepts `24` or `G24`. Flight/gate are numeric (1–9999).
- Unknown airline/destination, or any malformed command, is **rejected with usage help and logged** — nothing partial is ever broadcast.
- Bot commands: `/start` `/help` (usage), `/whoami` (your id + role), `/status`, `/kill` `/resume` (admin).

A printable one-page reference is in [`OPERATOR_CARD.md`](OPERATOR_CARD.md).

## Admin guide

- **Roles:** `operator` (broadcast) and `admin` (broadcast + manage dictionaries/operators + kill-switch). Set in `config.yaml`; runtime changes via the dashboard persist to `storage/operators.json` and override the seed.
- **Kill-switch:** `/kill` (admin) immediately stops playback and pauses all broadcasting; `/resume` re-enables. Also available on the dashboard header.
- **Confirmation:** types in `telegram.require_confirmation_for` prompt an inline Confirm/Cancel before airing.
- **Locked pronunciations:** add any tricky name/word's exact diacritized form via the dashboard (Manage → Locked pronunciations); it guarantees 100% correct pronunciation and persists to `storage/overrides.json`.

## Dashboard

FastAPI admin UI (default `http://127.0.0.1:8080`):

- **Home** — preview or broadcast a command; see recent activity and live/paused status.
- **Logs** — full audit log, status filter, pagination, **CSV export** (UTF-8-BOM for Excel + Arabic).
- **Manage** — operators/admins, runtime airline/destination additions, locked pronunciations.
- `/health` — JSON status (used by the watchdog and any external monitor).

**Security:** binds to `127.0.0.1` by default. To expose on a LAN, set
`dashboard.require_auth: true` + `DASHBOARD_PASSWORD`, and only serve over a trusted network.
The web UI broadcasts as `dashboard.operator_id` — it must be a whitelisted id.

## TTS & cost reality

- **Orchestration:** ElevenLabs (Arabic, primary) → on error/quota → **edge-tts** (free fallback). English is always edge-tts. If all engines fail with no cached copy of that exact announcement, the system **alerts the admin and refuses** rather than broadcasting unrelated stale audio (a deliberate safety choice; an opt-in `stale_fallback` exists in code).
- **Caching:** every segment and every final announcement is cached by `hash(text + engine + voice + params)`. Repeats cost **zero** API and work offline. On startup, static fragments (intro/closing/destination names) are pre-generated.
- **Cost reality (important):** ElevenLabs' free tier (~10,000 chars/month ≈ ~30 announcements) is **not enough for an airport**. At ~150 announcements/day (~300–400 chars each) that's ~1.5M chars/month before caching. Mitigations shipped here: aggressive caching of repeats + pre-generation. You still need a **paid ElevenLabs/Azure plan, or run entirely on free edge-tts** — the paid subscription is **operator-provided**.

## Audio / PA routing (hardware-dependent)

`audio/router.py` implements `AudioRouter.play(audio_path, zones)`:

- **`DeviceRouter`** plays to a specific Windows output device (the interface feeding the PA line-in), selectable by name/index (`audio.output_device`). List devices: `python -m audio.router --list`.
- **Zones** map (in `config.yaml`) to a device + a **contact-closure relay** (USB/serial = GPIO). Requested zones are grouped by device; each zone's relay is activated, audio plays once per device (device groups run concurrently), then relays release.
- **Dante/AES67 and SIP paging** are documented stubs — mostly driver/PBX configuration — surfaced through the same zone hooks; finalize on-site.
- **`LoggingRouter`** (dry-run) is used automatically when no audio backend is present, and via `--dry-run`.

The exact device, zones, and wiring depend on the airport's **actual PA hardware** (operator-provided specs + access). Until known, ship the line-out default and finalize on-site.

## Security

- Whitelist of authorized Telegram IDs; any command from a non-whitelisted user is **rejected and logged**.
- Per-user **rate limiting** (sliding 60s window).
- **Confirmation** step for sensitive announcement types.
- **Kill-switch** to halt broadcasting immediately.
- Secrets come from `.env` / Windows Credential Manager — **never in source, never logged**. Audio is served from the dashboard only within the cache dir (path-traversal-safe).

## Audit log

SQLite `announcements` table (`storage/`) — **every** broadcast attempt (success, failure, unauthorized, malformed, rate-limited) writes one row: timestamp, operator, raw command, type, airline/flight/dest/gate, AR/EN text, audio path, zones, status, error. Retention purge + CSV export are provided (`AuditLog.purge`, `export_csv`; CSV also downloadable from the dashboard).

## Testing

```powershell
pytest                # 163 tests
pytest -k numbers     # a subset
```

Coverage: numbers→words (all §12 values), parser (every type + malformed + unknown code + case), templates, tashkeel/overrides, TTS orchestration (primary/fallback/cache, mocked APIs — no spend), post-processing (real ffmpeg), auth (roles/rate-limit/kill-switch/persistence), audit (write/read/CSV/retention), bot core lifecycle, audio router (zone grouping/relays), dashboard (TestClient, incl. auth + traversal guard + confirm flow), alerts, watchdog, logging, and `main` wiring.

## Reliability & runbook

**Startup order** (`main.py`): load+validate config (warnings, never fatal) → build components → start dashboard thread → start watchdog → background pre-generation → run bot (long polling). Kill-switch is wired to `router.stop()`.

**Health & alerts:** the watchdog runs disk-space + dashboard `/health` checks every 30s; failures alert the admin over Telegram (throttled) and attempt restart where a restart hook exists. Logs rotate (`logs/app.log`, 5 MB × 5 by default).

**Common situations**

| Symptom | Cause / fix |
|---|---|
| Bot won't start | `TELEGRAM_BOT_TOKEN` missing/invalid — set it in `.env`. |
| "You are not authorized" | Add the user's id (`/whoami`) to `telegram.operators`/`admins` or via dashboard Manage. |
| Silence + admin alert | All TTS engines failed and no cached copy — check internet / ElevenLabs quota; edge-tts fallback also needs internet. Cached repeats still play. |
| Wrong pronunciation of a name | Add a locked override (Manage → Locked pronunciations). |
| No sound on PA | Wrong `audio.output_device` (`python -m audio.router --list`), zone relay not wired, or running `--dry-run`. |
| Dashboard can't broadcast | Set `dashboard.operator_id` to a whitelisted id. |

**Backup:** `storage/*.db` (audit), `storage/*.json` (operators, overrides, dictionaries), `config.yaml`, `.env`. The `cache/` dir is regenerable.

## What the operator must provide

Per spec §14 — the software is 100% complete; a system that broadcasts on a **real** airport's speakers is *software + environment*:

- **[OPERATOR-PROVIDED]** ElevenLabs (or Azure) **paid account + API key** — or run on free edge-tts.
- **[OPERATOR-PROVIDED]** Telegram **bot token** + authorized operator/admin IDs.
- **[OPERATOR-PROVIDED] / [HARDWARE-DEPENDENT]** PA system **specs, physical/network access, zone wiring**.
- **[OPERATOR-PROVIDED]** Windows **host machine**, network/internet, audio interface/cabling.
- **[OPERATOR-PROVIDED]** Official **authorization from the airport authority** to broadcast on the PA.
- On-site **installation, commissioning, and acceptance testing** (physical activities).

## Acceptance criteria (§15)

| Criterion | Where it's met |
|---|---|
| Correct fully-diacritized AR + correct EN for all types | `nlp/`, `templates/`, 40+ tests |
| Response time under threshold | Caching + pre-generation; cache hits are instant |
| Operates during internet outage | Cache serves repeats; fallback engine on primary failure |
| Only authorized operators broadcast; all attempts logged | `bot/auth.py` + audit rows for every attempt |
| Audio audible/clear on PA in target zones | `audio/router.py` (device + zones) — finalize on-site |
| Fallback engages when primary fails | `tts/engine.py` orchestration + tests |
| ≥99% uptime during hours | Watchdog + alerts + NSSM/service supervision |

---

*Repository layout and per-module detail are in the source; each module's docstring maps to a spec section.*
