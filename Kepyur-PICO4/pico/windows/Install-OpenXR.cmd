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
set "APK=%~dp0Kepyur-PICO4-OpenXR-0.1.0-p8.apk"
if not exist "%APK%" set "APK=%~dp0..\..\..\dist\Kepyur-PICO4-OpenXR-0.1.0-p8.apk"
if not exist "%APK%" (
 echo Missing Kepyur-PICO4-OpenXR-0.1.0-p8.apk. Put it next to this script or in the project dist folder.
 pause
 exit /b 1
)
"%ADB%" install -r "%APK%"
if errorlevel 1 (
 echo Installation failed. See PICO.md for troubleshooting.
 pause
 exit /b 1
)
echo Installed. Launch the app from the headset library.
pause
exit /b 0
