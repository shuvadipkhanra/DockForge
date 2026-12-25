@echo off
title DockForge Full-Capability Launcher
set "WIN_DIR=%~dp0"
set "WIN_DIR=%WIN_DIR:~0,-1%"
echo Starting DockForge in WSL...
start "" cmd /c "timeout /t 4 /nobreak >nul && start http://127.0.0.1:8000"
wsl.exe bash -lc "REPO_DIR=\"$(wslpath -a '%WIN_DIR%')\" && cd \"$REPO_DIR\" && if [ ! -x ./run_dockforge.sh ]; then bash ./install_full.sh; fi && bash ./run_dockforge.sh"
pause
