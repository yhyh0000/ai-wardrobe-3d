@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ====================================================
echo   3D 智能电子衣柜 (AI Wardrobe 3D) 一键启动
echo ====================================================

if not exist ".env" (
    if exist ".env.example" (
        copy /y ".env.example" ".env" >nul
        echo [初始化] 已自动生成 .env 配置文件（使用默认配置即可直接体验）
    )
)

if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        set "line=%%A"
        if not "!line!"=="" if not "!line:~0,1!"=="#" (
            set "%%A=%%B"
        )
    )
)

if not defined PORT set "PORT=8000"

if not exist ".venv\Scripts\python.exe" (
    echo [首次运行] 正在创建 Python 虚拟环境并安装依赖...
    python -m venv .venv
    if errorlevel 1 (
        echo [错误] 未检测到 Python，请先安装 Python 3.10+ 并勾选 Add to PATH
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip -q
    ".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
    if errorlevel 1 (
        echo [错误] 依赖安装失败，请检查网络后重试
        pause
        exit /b 1
    )
)

echo [启动中] 后端地址: http://127.0.0.1:%PORT%
echo [提示]   浏览器访问 http://127.0.0.1:%PORT% 可直接预览，按 Ctrl+C 停止
cd /d "%~dp0backend"
"..\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port %PORT% --reload
pause
