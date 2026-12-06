@echo off
rem Starts the dashboard (and so the assistant) every time you log in to Windows.
cd /d "%~dp0"
schtasks /Create /TN "ShortsAgentDashboard" /TR "\"%~dp0start_ui.bat\"" /SC ONLOGON /RL LIMITED /F
if errorlevel 1 (echo Could not create the task. Try again from a Command Prompt opened as Administrator.) else (echo Done: the dashboard starts when you log in. Remove it with remove_autostart.bat)
pause
