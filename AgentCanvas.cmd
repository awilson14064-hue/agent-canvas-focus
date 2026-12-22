@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if /i "%~1"=="--prepare" goto setup
if not exist "%PY%" goto setup
if not exist ".venv\focus-xterm\ready" goto setup
if not exist "mac\Letters.rgba" goto setup
goto run

:setup
echo Preparing Agent Canvas for Windows...
where.exe uv.exe >nul 2>&1
if errorlevel 1 goto python
if not exist "%PY%" uv.exe venv --python 3.12 .venv || goto failed
uv.exe pip install --python "%PY%" -r win\requirements.txt || goto failed
goto assets

:python
if not exist "%PY%" py.exe -3.12 -m venv .venv || goto failed
"%PY%" -m pip install -r win\requirements.txt || goto failed

:assets
"%PY%" -B -X utf8 win\prepare.py || goto failed
if /i "%~1"=="--prepare" goto done

:run
if /i "%~1"=="--install" (
    "%PY%" -B -X utf8 win\install.py || goto error
    goto done
)
if not "%~1"=="" goto console
start "" ".venv\Scripts\pythonw.exe" -B -X utf8 win\focus.py
goto done

:console
"%PY%" -B -X utf8 win\focus.py %*
if errorlevel 1 goto error
:done
popd
exit /b 0

:failed
echo Preparation failed. Install uv or 64-bit Python 3.12 with py.exe and try again.
:error
popd
if "%~1"=="" pause
exit /b 1
