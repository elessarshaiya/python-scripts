@echo off
setlocal ENABLEDELAYEDEXPANSION

set SCRIPT=shaiya_data_extractor.py

if "%~1"=="" (
    set SAH=%~dp0Data.sah
    if not exist "%SAH%" set SAH=%~dp0data.sah
) else (
    set SAH=%~1
)

if "%~2"=="" (
    set SAF=%~dp0Data.saf
    if not exist "%SAF%" set SAF=%~dp0data.saf
) else (
    set SAF=%~2
)

if "%~3"=="" (
    set OUT=%~dp0extracted_data
) else (
    set OUT=%~3
)

if "%~4"=="" (
    set MODE=extract
) else (
    set MODE=%~4
)

echo [info] SAH: %SAH%
echo [info] SAF: %SAF%
echo [info] OUT: %OUT%
echo [info] MODE: %MODE%
echo.

py "%~dp0%SCRIPT%" --sah "%SAH%" --saf "%SAF%" --out "%OUT%" --mode "%MODE%"
if errorlevel 1 (
    echo.
    echo [error] Script finished with an error.
    pause
    exit /b 1
)

echo.
echo [info] Done.
pause
exit /b 0
