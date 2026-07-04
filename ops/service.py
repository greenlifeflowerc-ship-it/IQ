"""Windows service wrapper (BUILD_SPEC §3/§6).

Two supported ways to run the system as an always-on Windows service:

1. **NSSM (recommended, no extra Python deps)** — wrap the interpreter:
       nssm install AirportAnnouncer "C:\\path\\.venv\\Scripts\\python.exe" "C:\\path\\main.py"
       nssm set AirportAnnouncer AppDirectory "C:\\path"
       nssm start AirportAnnouncer
   NSSM supervises the process and restarts it on crash (complements the in-process watchdog).

2. **pywin32 service** — if ``pywin32`` is installed, this module exposes a
   ``ServiceFramework`` subclass and an install/start/stop CLI:
       python -m ops.service install
       python -m ops.service start
       python -m ops.service stop remove

``pywin32`` is imported lazily so the rest of the app runs without it (notably on
Python builds that lack a pywin32 wheel).
"""
from __future__ import annotations

import sys

try:
    import servicemanager  # type: ignore
    import win32event  # type: ignore
    import win32service  # type: ignore
    import win32serviceutil  # type: ignore
    _HAVE_PYWIN32 = True
except Exception:
    _HAVE_PYWIN32 = False


if _HAVE_PYWIN32:

    class AnnouncerService(win32serviceutil.ServiceFramework):  # pragma: no cover - needs Windows SCM
        _svc_name_ = "AirportAnnouncer"
        _svc_display_name_ = "Airport Voice-Announcement System"
        _svc_description_ = "Bilingual PA announcement bot + dashboard for the airport."

        def __init__(self, args):
            super().__init__(args)
            self._stop_event = win32event.CreateEvent(None, 0, 0, None)
            self._runner = None

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            win32event.SetEvent(self._stop_event)
            if self._runner and hasattr(self._runner, "shutdown"):
                try:
                    self._runner.shutdown()
                except Exception:
                    pass

        def SvcDoRun(self):
            servicemanager.LogMsg(
                servicemanager.EVENTLOG_INFORMATION_TYPE,
                servicemanager.PYS_SERVICE_STARTED, (self._svc_name_, ""),
            )
            import main
            self._runner = main.build_runner()
            self._runner.run()


def _cli(argv=None) -> int:
    if not _HAVE_PYWIN32:
        print(
            "pywin32 is not installed, so the native service wrapper is unavailable.\n"
            "Use NSSM instead (recommended) — see the docstring in ops/service.py and the README."
        )
        return 1
    win32serviceutil.HandleCommandLine(AnnouncerService, argv=argv or sys.argv)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(_cli())


__all__ = ["_HAVE_PYWIN32"]
