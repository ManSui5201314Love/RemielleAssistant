@echo off
chcp 65001 >nul
cd /d "%~dp0.."
uv run --locked --group dev --group native python deploy/build_release.py
if errorlevel 1 exit /b %errorlevel%
echo 蕾米埃尔发行包已生成到 deploy\dist。
