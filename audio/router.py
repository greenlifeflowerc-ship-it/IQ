"""Audio routing to the PA (BUILD_SPEC §9)  [HARDWARE-DEPENDENT].

Interface + implementations:
  * ``AudioRouter``   — the interface used by the bot and dashboard.
  * ``LoggingRouter`` — safe dry-run/test default (logs instead of playing).
  * ``DeviceRouter``  — plays a rendered WAV to a *specific* Windows output device
    (the audio interface feeding the PA line-in), selectable by name/index, with
    per-zone device + contact-closure relay triggers.

Zone model: ``zones`` maps a zone name → ``{device, relay}``. ``play()`` groups the
requested zones by their target device, activates each zone's relay (contact
closure = GPIO), plays once per device (device groups run concurrently), then
releases the relays. Dante/AES67 and SIP paging are documented stubs — mostly
driver/hardware config — surfaced via the same relay/zone hooks.

Playback (``sounddevice``/``soundfile``/``numpy``) is imported lazily so this module
stays import-light and the ``LoggingRouter`` path works without audio libs. The
actual device player is injectable (``play_fn``) so the routing logic is testable
without hardware.
"""
from __future__ import annotations

import abc
import logging
import threading
from typing import Callable

log = logging.getLogger("audio.router")


# =============================================================================
# Interface + dry-run implementation
# =============================================================================

class AudioRouter(abc.ABC):
    """Plays a rendered announcement file on one or more PA zones."""

    @abc.abstractmethod
    def play(self, audio_path: str, zones: list[str]) -> None:
        """Play ``audio_path`` on the given ``zones`` (blocking until done)."""

    def stop(self) -> None:
        """Immediately stop any current playback (used by the kill-switch)."""

    def list_devices(self) -> list[dict]:
        return list_output_devices()


class LoggingRouter(AudioRouter):
    """Logs playback instead of emitting audio (dry-run / ``--preview`` / tests)."""

    def __init__(self):
        self.last_played: tuple[str, list[str]] | None = None
        self.play_count = 0
        self.stopped = False

    def play(self, audio_path: str, zones: list[str]) -> None:
        self.last_played = (audio_path, list(zones))
        self.play_count += 1
        log.info("[dry-run] would play %s on zones=%s", audio_path, zones)

    def stop(self) -> None:
        self.stopped = True
        log.info("[dry-run] stop playback")


# =============================================================================
# Zone relays (contact closure / GPIO)
# =============================================================================

class ZoneRelay(abc.ABC):
    @abc.abstractmethod
    def activate(self) -> None: ...

    @abc.abstractmethod
    def deactivate(self) -> None: ...


class NullRelay(ZoneRelay):
    """No physical relay — the zone is always live (single-zone MVP / dry-run)."""

    def activate(self) -> None:  # noqa: D401
        log.debug("NullRelay.activate (no-op)")

    def deactivate(self) -> None:
        log.debug("NullRelay.deactivate (no-op)")


class SerialRelay(ZoneRelay):
    """USB/serial contact-closure relay (GPIO). Sends bytes to open/close a PA
    zone input. Wired against ``pyserial`` (optional dependency) — imported lazily
    so the app runs without the module until a serial zone is actually used."""

    def __init__(self, port: str, *, baud: int = 9600, channel: int = 1,
                 on_bytes: bytes | None = None, off_bytes: bytes | None = None):
        self.port = port
        self.baud = baud
        self.channel = channel
        # Default framing many cheap USB relay boards accept; override per board.
        self.on_bytes = on_bytes if on_bytes is not None else bytes([0xA0, channel, 0x01, 0xA1 + channel])
        self.off_bytes = off_bytes if off_bytes is not None else bytes([0xA0, channel, 0x00, 0xA0 + channel])

    def _open(self):
        try:
            import serial  # pyserial
        except ImportError as exc:  # pragma: no cover - optional dep
            raise RuntimeError(
                "pyserial is required for SerialRelay (pip install pyserial)"
            ) from exc
        return serial.Serial(self.port, self.baud, timeout=1)

    def activate(self) -> None:
        with self._open() as ser:
            ser.write(self.on_bytes)
        log.info("SerialRelay zone channel %s -> ON (%s)", self.channel, self.port)

    def deactivate(self) -> None:
        with self._open() as ser:
            ser.write(self.off_bytes)
        log.info("SerialRelay zone channel %s -> OFF (%s)", self.channel, self.port)


def make_relay(spec: dict | None) -> ZoneRelay:
    """Build a relay from a zone's ``relay`` config spec, or a NullRelay."""
    if not spec:
        return NullRelay()
    rtype = str(spec.get("type", "")).lower()
    if rtype in ("serial", "usb-serial", "contact-closure"):
        return SerialRelay(
            spec["port"], baud=spec.get("baud", 9600), channel=spec.get("channel", 1),
        )
    if rtype in ("dante", "aes67", "sip", "voip"):
        # Network-audio / SIP paging is mostly driver/PBX config; expose the hook
        # but do not fake a trigger. Document + treat as always-live for now.
        log.warning("relay type %r is a documented stub (finalize on-site); treating zone as live", rtype)
        return NullRelay()
    log.warning("unknown relay type %r; using NullRelay", rtype)
    return NullRelay()


# =============================================================================
# Device-targeted router
# =============================================================================

def list_output_devices() -> list[dict]:
    """Return available output devices as ``{index, name, channels, default}``.
    Returns ``[]`` (with a warning) if the audio backend is unavailable."""
    try:
        import sounddevice as sd
    except Exception as exc:  # pragma: no cover - depends on host audio stack
        log.warning("sounddevice unavailable: %s", exc)
        return []
    try:
        default_out = sd.default.device[1] if sd.default.device else None
        out = []
        for idx, dev in enumerate(sd.query_devices()):
            if dev.get("max_output_channels", 0) > 0:
                out.append({
                    "index": idx,
                    "name": dev.get("name", ""),
                    "channels": dev.get("max_output_channels", 0),
                    "default": idx == default_out,
                })
        return out
    except Exception as exc:  # pragma: no cover
        log.warning("could not query audio devices: %s", exc)
        return []


def _default_play(data, samplerate: int, device, on_stream: Callable | None = None) -> None:
    """Blocking playback of a numpy array to ``device`` via a sounddevice stream."""
    import numpy as np
    import sounddevice as sd

    channels = 1 if data.ndim == 1 else data.shape[1]
    stream = sd.OutputStream(
        samplerate=samplerate, device=device, channels=channels, dtype="float32",
    )
    if on_stream:
        on_stream(stream)
    stream.start()
    try:
        stream.write(np.ascontiguousarray(data, dtype="float32"))
    finally:
        try:
            stream.stop()
        except Exception:
            pass
        stream.close()


def _read_audio(path: str):
    import soundfile as sf
    return sf.read(path, dtype="float32")  # returns (data, samplerate)


class DeviceRouter(AudioRouter):
    def __init__(
        self,
        *,
        default_device: object = None,
        zones: dict | None = None,
        samplerate: int = 44100,
        play_fn: Callable | None = None,
        relay_factory: Callable[[dict | None], ZoneRelay] | None = None,
        read_fn: Callable | None = None,
    ):
        self.default_device = default_device
        self.zones = zones or {}
        self.samplerate = samplerate
        self._play_fn = play_fn or _default_play
        self._relay_factory = relay_factory or make_relay
        self._read_fn = read_fn or _read_audio
        self._relays: dict[str, ZoneRelay] = {}
        self._active: list = []
        self._lock = threading.RLock()

    @classmethod
    def from_config(cls, cfg, **overrides) -> "DeviceRouter":
        return cls(
            default_device=cfg.get("audio.output_device"),
            zones=cfg.get("audio.zones") or {},
            samplerate=cfg.get("tts.sample_rate", 44100),
            **overrides,
        )

    # -- zone resolution ---------------------------------------------------
    def _resolve_device(self, zone: str):
        zcfg = self.zones.get(zone, {}) or {}
        dev = zcfg.get("device")
        return dev if dev is not None else self.default_device

    def _relay_for(self, zone: str) -> ZoneRelay:
        if zone not in self._relays:
            zcfg = self.zones.get(zone, {}) or {}
            self._relays[zone] = self._relay_factory(zcfg.get("relay"))
        return self._relays[zone]

    def _group_by_device(self, zones: list[str]) -> dict:
        groups: dict = {}
        for z in zones:
            groups.setdefault(self._resolve_device(z), []).append(z)
        return groups

    # -- playback ----------------------------------------------------------
    def play(self, audio_path: str, zones: list[str]) -> None:
        if not zones:
            zones = ["general"]
        data, sr = self._read_fn(audio_path)
        groups = self._group_by_device(zones)

        errors: list[Exception] = []

        def run_group(device, zone_names):
            relays = [self._relay_for(z) for z in zone_names]
            for r in relays:
                r.activate()
            try:
                self._play_fn(data, sr, device, on_stream=self._register)
            except Exception as exc:  # pragma: no cover - hardware/runtime
                errors.append(exc)
                log.error("playback failed on device %r: %s", device, exc)
            finally:
                for r in relays:
                    try:
                        r.deactivate()
                    except Exception:
                        pass

        threads = [threading.Thread(target=run_group, args=(dev, names))
                   for dev, names in groups.items()]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        with self._lock:
            self._active.clear()
        if errors:
            raise errors[0]

    def _register(self, stream) -> None:
        with self._lock:
            self._active.append(stream)

    def stop(self) -> None:
        with self._lock:
            for s in list(self._active):
                try:
                    s.abort()
                except Exception:
                    pass
            self._active.clear()
        # Best-effort global stop as well.
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            pass
        log.info("playback stopped")


def build_router(cfg, *, dry_run: bool = False) -> AudioRouter:
    """Pick a router: LoggingRouter for dry-run or when no audio backend is
    available, else a DeviceRouter targeting the configured device/zones."""
    if dry_run:
        return LoggingRouter()
    if not list_output_devices():
        log.warning("no audio output devices available — using LoggingRouter (dry-run)")
        return LoggingRouter()
    return DeviceRouter.from_config(cfg)


def _cli(argv=None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Audio router / device tools")
    parser.add_argument("--list", action="store_true", help="list output devices")
    args = parser.parse_args(argv)
    if args.list:
        devices = list_output_devices()
        if not devices:
            print("No output devices found (or audio backend unavailable).")
            return 1
        print(f"{'idx':>4}  {'ch':>3}  default  name")
        for d in devices:
            print(f"{d['index']:>4}  {d['channels']:>3}  {'  *   ' if d['default'] else '      '}  {d['name']}")
        return 0
    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_cli())


__all__ = [
    "AudioRouter", "LoggingRouter", "DeviceRouter",
    "ZoneRelay", "NullRelay", "SerialRelay", "make_relay",
    "list_output_devices", "build_router",
]
