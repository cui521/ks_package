@echo off
cd /d "%~dp0"
start "" python -m package.web_app --open-browser
