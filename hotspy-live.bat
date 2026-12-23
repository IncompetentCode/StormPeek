@echo off
rem Open the HotsSpy web dashboard. Detach pythonw with start so this
rem window closes immediately instead of waiting on the app.
setlocal
set PY="%~dp0.venv\Scripts\pythonw.exe"
if not exist %PY% set PY=pythonw
start "" %PY% "%~dp0hots.py" %*