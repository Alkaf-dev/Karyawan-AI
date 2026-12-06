@echo off
REM Karyawan AI render agent: menyalakan ComfyUI (kalau belum jalan) lalu agen yang mengambil
REM tugas gambar/animasi dari server. Biarkan kedua jendela terbuka selama laptop dipakai merender.
set COMFY=%USERPROFILE%\ComfyUI
curl -s -o nul http://127.0.0.1:8188/system_stats
if errorlevel 1 start "ComfyUI" /min cmd /c "%COMFY%\start-comfyui.bat"
title Karyawan AI Render Agent
"%COMFY%\venv\Scripts\python.exe" -I "%~dp0render_agent.py"
pause
