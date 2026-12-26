@echo off
rem Put this folder on PATH, then run "yak ui" inside your game repo.
set PYTHONUTF8=1
set "PYTHONPATH=%~dp0..;%PYTHONPATH%"
python -m gm %*
