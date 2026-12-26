@echo off
rem TagForge - sestaveni EXE primo ve Windows. Potreba: Python 3.12+, NSIS a MinGW-w64 (winget install NSIS.NSIS, winget install BrechtSanders.WinLibs.POSIX.UCRT)
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%PATH%;%ProgramFiles(x86)%\NSIS"
where python >nul 2>&1 || ( echo Chybi Python & exit /b 1 )
where makensis >nul 2>&1 || ( echo Chybi NSIS: winget install NSIS.NSIS & exit /b 1 )
where x86_64-w64-mingw32-gcc >nul 2>&1 || ( echo Chybi MinGW-w64: winget install BrechtSanders.WinLibs.POSIX.UCRT & exit /b 1 )
python packaging\windows\build_exe.py dist || exit /b 1
endlocal
