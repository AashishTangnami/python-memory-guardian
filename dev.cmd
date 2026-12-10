@echo off
rem Development mode in one command, in Command Prompt or PowerShell on Windows:
rem
rem   dev.cmd                    set up, build, open the VS Code development window, rebuild on change
rem   dev.cmd path\to\project    the same, with your own folder in the development window
rem   dev.cmd --check            set up and build, then run the linters and every test suite
rem   dev.cmd --help             the other options
rem
rem In PowerShell, type .\dev.cmd. On Linux and macOS, and in Git Bash or WSL, run ./dev.sh.
rem The steps are in scripts\dev.js, which both files start, so the three systems do the same thing.
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js was not found. Install Node.js 22 or later from https://nodejs.org and run this again. 1>&2
  exit /b 1
)
node "%~dp0scripts\dev.js" %*
exit /b %errorlevel%
