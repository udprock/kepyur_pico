@echo off
setlocal
set "ADB=%~dp0platform-tools\adb.exe"
if exist "%ADB%" goto found
set "ADB=G:\program\Android\SDK\platform-tools\adb.exe"
if exist "%ADB%" goto found
where.exe adb.exe >nul 2>&1
if errorlevel 1 (
 echo Missing ADB. Extract Android platform-tools next to this script.
 pause
 exit /b 1
)
set "ADB=adb.exe"
:found
"%ADB%" devices -l
"%ADB%" get-state >nul
if errorlevel 1 (
 echo Connect exactly one headset and allow USB debugging in the headset.
 pause
 exit /b 1
)
set "LOGS=%~dp0Logs-%RANDOM%-%RANDOM%"
mkdir "%LOGS%" || exit /b 1
echo Missing receiver logs are expected for apps that have not been used.
"%ADB%" pull /sdcard/Android/data/com.kepyur.pico/files/kepyur.log "%LOGS%\pico-receiver.log"
"%ADB%" pull /sdcard/Android/data/com.kepyur.pico.flat/files/kepyur.log "%LOGS%\flat-receiver.log"
"%ADB%" logcat -d -s KepyurPico:V kepyur:V OpenXR-Loader:V > "%LOGS%\pico-xr.log"
echo Check files in "%LOGS%" before sharing.
pause
