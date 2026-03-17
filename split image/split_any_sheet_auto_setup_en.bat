@echo off
setlocal EnableExtensions
cd /d "%~dp0"

echo [1/4] Checking Python...
where python >nul 2>nul
if errorlevel 1 goto no_python

python --version
if errorlevel 1 goto no_python

echo.
echo [2/4] Checking pip...
python -m pip --version >nul 2>nul
if errorlevel 1 (
    echo pip was not found. Trying to install it with ensurepip...
    python -m ensurepip --upgrade
    if errorlevel 1 goto pip_failed
)

echo.
echo [3/4] Checking Pillow...
python -c "import PIL" >nul 2>nul
if errorlevel 1 (
    echo Pillow was not found. Installing...
    python -m pip install --upgrade pip
    python -m pip install pillow
    if errorlevel 1 (
        echo Standard installation failed. Trying user install...
        python -m pip install --user pillow
        if errorlevel 1 goto pillow_failed
    )
) else (
    echo Pillow is already installed. Continuing...
)

echo.
echo [4/4] Starting script...
python "%~dp0split_any_sheet.py"
goto end

:no_python
echo [ERROR] Python was not found.
echo Please install Python and enable "Add Python to PATH".
goto end

:pip_failed
echo [ERROR] pip installation failed.
echo Reinstall Python and make sure pip and PATH are enabled.
goto end

:pillow_failed
echo [ERROR] Pillow installation failed.
echo Check your internet connection, proxy/firewall settings, or Python permissions.
goto end

:end
echo.
pause
