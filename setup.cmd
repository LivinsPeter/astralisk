@echo off
setlocal
pushd "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" goto :install
py -3.12-64 -m venv .venv || goto :failed

:install
".venv\Scripts\python.exe" -c "import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8 else 'Expected Python 3.12 x64 in .venv')" || goto :failed
".venv\Scripts\python.exe" -m pip install -r requirements.lock.txt || goto :failed
".venv\Scripts\python.exe" -m pip install -e . || goto :failed
".venv\Scripts\python.exe" scripts\download_model.py || goto :failed
".venv\Scripts\python.exe" scripts\download_model.py --model hand || goto :failed
".venv\Scripts\python.exe" -m pip check || goto :failed
echo Ready. Run .\.venv\Scripts\python.exe -m gazeopen
popd
exit /b 0

:failed
echo Setup stopped. See NEW_USER_SETUP.md and the error above.
popd
exit /b 1
