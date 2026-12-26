@echo off
setlocal
pushd "%~dp0" || exit /b 1
python.exe -I -B -S -X utf8 "codex-research-collab\scripts\collab_switch.py" --preview
if errorlevel 1 pause
popd
endlocal
