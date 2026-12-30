@echo off
rem Runs the tests, renders every view, starts the widget and measures RAM and CPU.
set "PY=py -3"
where py >nul 2>nul || set "PY=python"
%PY% "%~dp0tools\verify.py"
