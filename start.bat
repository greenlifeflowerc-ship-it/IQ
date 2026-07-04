@echo off
rem تشغيل لوحة تحكم نظام إعلانات المطار (نافذة سطح المكتب)
rem Double-click to open the desktop control panel.
cd /d "%~dp0"
".venv\Scripts\pythonw.exe" gui.py
