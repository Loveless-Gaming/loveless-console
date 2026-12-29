@echo off
rem Makes Windows keep a small crash dump (minidump) when any program crashes, so the console can name the module
rem that crashed. Writes three values in one registry key (Windows Error Reporting > LocalDumps).
rem Undo: Enable-CrashDumps.bat off
rem Other programs keep their own settings in the same key. Those are never changed or removed.
setlocal
set "KEY=HKLM\SOFTWARE\Microsoft\Windows\Windows Error Reporting\LocalDumps"
set "DO=on"
if /i "%~1"=="off" set "DO=off"
set "SELF=%~f0"
net session >nul 2>nul || (
  echo Asking for administrator rights ^(the setting lives under HKEY_LOCAL_MACHINE^)...
  powershell -NoProfile -Command "Start-Process -FilePath $env:SELF -ArgumentList $env:DO -Verb RunAs"
  exit /b
)

rem FOUND = a general setting is there. OURS = it is exactly the one this file writes.
set "FOUND="
set "OURS="
for %%V in (DumpFolder DumpType DumpCount) do reg query "%KEY%" /v %%V >nul 2>nul && set "FOUND=1"
reg query "%KEY%" /v DumpFolder 2>nul | "%SystemRoot%\System32\find.exe" /i "%%LOCALAPPDATA%%\CrashDumps" >nul && (
  reg query "%KEY%" /v DumpType 2>nul | "%SystemRoot%\System32\findstr.exe" /e /i "0x1" >nul && (
    reg query "%KEY%" /v DumpCount 2>nul | "%SystemRoot%\System32\findstr.exe" /e /i "0xa" >nul && set "OURS=1"
  )
)
if "%DO%"=="off" goto off

if defined FOUND if not defined OURS (
  echo Another program already set how Windows keeps crash dumps, so nothing was changed.
  goto end
)
reg add "%KEY%" /v DumpFolder /t REG_EXPAND_SZ /d "%%LOCALAPPDATA%%\CrashDumps" /f >nul
reg add "%KEY%" /v DumpType /t REG_DWORD /d 1 /f >nul
reg add "%KEY%" /v DumpCount /t REG_DWORD /d 10 /f >nul
echo Done. Windows now keeps the last 10 small crash dumps in %%LOCALAPPDATA%%\CrashDumps
echo ^(a few MB each^). Run "Enable-CrashDumps.bat off" to undo.
goto end

:off
if not defined OURS (
  echo The setting this file makes is not there, so nothing was changed.
  goto end
)
for %%V in (DumpFolder DumpType DumpCount) do reg delete "%KEY%" /v %%V /f >nul 2>nul
rem Remove the key itself only when nothing is left in it.
reg query "%KEY%" 2>nul | "%SystemRoot%\System32\find.exe" "\" >nul && (
  echo This file's setting is gone. Other programs have their own crash dump settings, and those were left alone.
  echo Because of those, Windows may still keep some dumps.
  goto end
)
reg delete "%KEY%" /f >nul 2>nul
echo Crash dumps are off again.

:end
pause
