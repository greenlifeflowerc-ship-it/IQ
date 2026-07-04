"""Tests for audio.router — zone grouping, relay triggering, device selection.

The actual device player is faked (no audio hardware); soundfile reads a real
generated WAV so the read path is exercised for real.
"""
import threading

import numpy as np
import soundfile as sf

from audio.router import (
    DeviceRouter,
    LoggingRouter,
    NullRelay,
    SerialRelay,
    build_router,
    list_output_devices,
    make_relay,
)
from config import load_config


def _make_wav(path, seconds=0.1, sr=44100):
    data = np.zeros(int(seconds * sr), dtype="float32")
    sf.write(path, data, sr)
    return str(path)


class Events:
    def __init__(self):
        self.seq = []
        self.lock = threading.Lock()

    def add(self, item):
        with self.lock:
            self.seq.append(item)


class FakeRelay(NullRelay):
    def __init__(self, tag, events):
        self.tag = tag
        self.events = events

    def activate(self):
        self.events.add(("act", self.tag))

    def deactivate(self):
        self.events.add(("deact", self.tag))


def _router(events, zones, default_device="DefaultDev"):
    def fake_play(data, sr, device, on_stream=None):
        events.add(("play", device))

    def relay_factory(spec):
        tag = (spec or {}).get("tag", "null")
        return FakeRelay(tag, events)

    return DeviceRouter(
        default_device=default_device, zones=zones, samplerate=44100,
        play_fn=fake_play, relay_factory=relay_factory,
    )


# --- device discovery ------------------------------------------------------

def test_list_output_devices_returns_list():
    devices = list_output_devices()
    assert isinstance(devices, list)
    for d in devices:
        assert {"index", "name", "channels", "default"} <= set(d)


# --- zone grouping ---------------------------------------------------------

def test_single_zone_uses_default_device(tmp_path):
    events = Events()
    r = _router(events, {"general": {"device": None}})
    r.play(_make_wav(tmp_path / "a.wav"), ["general"])
    plays = [e for e in events.seq if e[0] == "play"]
    assert plays == [("play", "DefaultDev")]


def test_same_device_zones_grouped_into_one_play(tmp_path):
    events = Events()
    zones = {
        "gateA": {"device": "DeviceX", "relay": {"tag": "A"}},
        "gateB": {"device": "DeviceX", "relay": {"tag": "B"}},
    }
    r = _router(events, zones)
    r.play(_make_wav(tmp_path / "a.wav"), ["gateA", "gateB"])
    plays = [e for e in events.seq if e[0] == "play"]
    assert plays == [("play", "DeviceX")]              # one play for the shared device
    # Both relays fired.
    assert ("act", "A") in events.seq and ("act", "B") in events.seq
    assert ("deact", "A") in events.seq and ("deact", "B") in events.seq


def test_relay_activates_before_play_and_deactivates_after(tmp_path):
    events = Events()
    zones = {
        "gateA": {"device": "DeviceX", "relay": {"tag": "A"}},
        "gateB": {"device": "DeviceX", "relay": {"tag": "B"}},
    }
    r = _router(events, zones)
    r.play(_make_wav(tmp_path / "a.wav"), ["gateA", "gateB"])
    seq = events.seq
    play_i = seq.index(("play", "DeviceX"))
    assert seq.index(("act", "A")) < play_i
    assert seq.index(("act", "B")) < play_i
    assert seq.index(("deact", "A")) > play_i
    assert seq.index(("deact", "B")) > play_i


def test_different_devices_get_separate_plays(tmp_path):
    events = Events()
    zones = {
        "gateA": {"device": "DeviceX"},
        "concourse": {"device": "DeviceY"},
    }
    r = _router(events, zones)
    r.play(_make_wav(tmp_path / "a.wav"), ["gateA", "concourse"])
    plays = sorted(e[1] for e in events.seq if e[0] == "play")
    assert plays == ["DeviceX", "DeviceY"]


def test_stop_is_safe_when_idle(tmp_path):
    events = Events()
    r = _router(events, {"general": {"device": None}})
    r.stop()  # must not raise even with nothing playing


# --- relays ----------------------------------------------------------------

def test_make_relay_variants():
    assert isinstance(make_relay(None), NullRelay)
    assert isinstance(make_relay({"type": "serial", "port": "COM3", "channel": 2}), SerialRelay)
    assert isinstance(make_relay({"type": "dante"}), NullRelay)     # documented stub
    assert isinstance(make_relay({"type": "bogus"}), NullRelay)


def test_serial_relay_frames_differ_per_state():
    relay = make_relay({"type": "serial", "port": "COM3", "channel": 1})
    assert relay.on_bytes != relay.off_bytes


# --- router factory --------------------------------------------------------

def test_build_router_dry_run_is_logging():
    cfg = load_config(path="none.yaml")
    assert isinstance(build_router(cfg, dry_run=True), LoggingRouter)


def test_build_router_falls_back_without_devices(monkeypatch):
    cfg = load_config(path="none.yaml")
    monkeypatch.setattr("audio.router.list_output_devices", lambda: [])
    assert isinstance(build_router(cfg), LoggingRouter)


def test_build_router_uses_device_when_available(monkeypatch):
    cfg = load_config(path="none.yaml")
    monkeypatch.setattr("audio.router.list_output_devices",
                        lambda: [{"index": 0, "name": "X", "channels": 2, "default": True}])
    assert isinstance(build_router(cfg), DeviceRouter)
