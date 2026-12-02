@echo off
cd /d "%~dp0"
python PLTB_Semau_GUI.py
if errorlevel 1 pause
