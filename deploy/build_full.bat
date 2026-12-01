@echo off
chcp 65001 2>&1

cd %~dp0

rem Build exe
uv run pyinstaller --noconfirm --clean "RemielleAssistant-Installer.spec"
uv run pyinstaller --noconfirm --clean "RemielleAssistant-Launcher.spec"
uv run pyinstaller --noconfirm --clean "RemielleAssistant-RuntimeLauncher.spec"

set "DIST_DIR=%~dp0dist"
set "TARGET_DIR=%DIST_DIR%\RemielleAssistant"
if not exist "%TARGET_DIR%" (
    mkdir "%TARGET_DIR%"
)

copy "%DIST_DIR%\RemielleAssistant-Installer.exe" "%TARGET_DIR%"
copy "%DIST_DIR%\RemielleAssistant-Launcher.exe" "%TARGET_DIR%"

rem 集成启动器: exe + .runtime 目录
copy "%DIST_DIR%\RemielleAssistant-RuntimeLauncher\RemielleAssistant-RuntimeLauncher.exe" "%TARGET_DIR%"
xcopy /E /I /Y "%DIST_DIR%\RemielleAssistant-RuntimeLauncher\.runtime" "%TARGET_DIR%\.runtime\"

rem Copy source code for RuntimeLauncher
xcopy /E /I /Y "..\src" "%DIST_DIR%\RemielleAssistant-RuntimeLauncher\src\"

rem Copy additional resources from spec file
copy "..\config\project.yml" "%TARGET_DIR%\config\"
copy "..\config\repository.yml" "%TARGET_DIR%\config\"
xcopy /E /I /Y "..\assets\text" "%TARGET_DIR%\assets\text\"
xcopy /E /I /Y "..\assets\ui" "%TARGET_DIR%\assets\ui\"
copy "..\pyproject.toml" "%TARGET_DIR%\"
copy "..\uv.toml" "%TARGET_DIR%\"

rem Make zip files
powershell -Command "Compress-Archive -Path '%TARGET_DIR%' -DestinationPath '%DIST_DIR%\RemielleAssistant.zip' -Force"
powershell -Command "Compress-Archive -Path '%DIST_DIR%\RemielleAssistant-Launcher.exe' -DestinationPath '%DIST_DIR%\RemielleAssistant-Launcher.zip' -Force"
powershell -Command "Compress-Archive -Path '%DIST_DIR%\RemielleAssistant-RuntimeLauncher\RemielleAssistant-RuntimeLauncher.exe','%DIST_DIR%\RemielleAssistant-RuntimeLauncher\.runtime' -DestinationPath '%DIST_DIR%\RemielleAssistant-RuntimeLauncher.zip' -Force"

echo Done
pause
