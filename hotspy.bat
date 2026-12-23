@echo off
rem Run HotsSpy with the project virtualenv when present.
setlocal
set PY="%~dp0.venv\Scripts\python.exe"
if not exist %PY% set PY=python
%PY% "%~dp0hots.py" %*