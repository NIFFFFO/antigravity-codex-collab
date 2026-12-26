@echo off
setlocal
pushd "%~dp0" || exit /b 1
echo Antigravity x Codex for Windows   v1.1.0
echo 1. Preview a new installation
echo 2. Install v1.1.0 for this user
echo 3. Upgrade unmodified v1.0.0
echo 4. Verify installed files (offline)
echo 5. Roll back an upgrade to v1.0.0
echo 6. Exit
choice /C 123456 /N /M "Select [1-6]: "
set "pick=%errorlevel%"
set "args="
if "%pick%"=="6" goto end
if "%pick%"=="2" set "args=--install"
if "%pick%"=="3" set "args=--upgrade"
if "%pick%"=="4" set "args=--verify-files"
if "%pick%"=="5" set "args=--rollback"
python.exe -I -B -S -X utf8 deploy.py %args%
if errorlevel 1 echo Check the message above and README.md.
pause
:end
popd
endlocal
