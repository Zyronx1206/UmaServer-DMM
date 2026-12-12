@echo off
chcp 65001 >nul
title UmaServer-DMM (JP)
cd /d "%~dp0"

set "PYCMD="
for %%V in (3.12 3.13 3.14 3.11) do (
    py -%%V --version >nul 2>&1 && (
        set "PYCMD=py -%%V"
        goto :run
    )
)
where python >nul 2>&1 && set "PYCMD=python"

:run
if "%PYCMD%"=="" (
    echo [ERROR] Python 3.11 - 3.14 tidak ditemukan!
    echo Silakan install Python 3.12 terlebih dahulu: winget install Python.Python.3.12
    pause
    exit /b 1
)

echo Menjalankan UmaServer-DMM JP dengan %PYCMD% ...
echo Tekan Ctrl+C untuk menghentikan server dengan aman.
echo.
%PYCMD% server\launcher.py --region jp --client dmm %*
pause
