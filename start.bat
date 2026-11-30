@echo off
chcp 65001 >nul
setlocal

set "ROOT_DIR=%~dp0"
cd /d "%ROOT_DIR%"

echo [MedCore] 正在启动后端 FastAPI (http://127.0.0.1:8000)...
where medcore >nul 2>&1
if %errorlevel%==0 (
  start "MedCore Backend" cmd /k "cd /d ""%ROOT_DIR%"" && medcore serve --port 8000"
) else if exist "%ROOT_DIR%.venv\Scripts\medcore.exe" (
  start "MedCore Backend" cmd /k "cd /d ""%ROOT_DIR%"" && .venv\Scripts\medcore.exe serve --port 8000"
) else (
  start "MedCore Backend" cmd /k "cd /d ""%ROOT_DIR%"" && conda activate medcore && medcore serve --port 8000"
)

echo [MedCore] 正在启动前端工作台 (http://localhost:3000)...
where pnpm >nul 2>&1
if %errorlevel%==0 (
  start "MedCore Frontend" cmd /k "cd /d ""%ROOT_DIR%frontend"" && pnpm dev"
) else (
  start "MedCore Frontend" cmd /k "cd /d ""%ROOT_DIR%frontend"" && npm run dev"
)

echo.
echo [MedCore] 启动完成！访问地址：
echo   - 临床工作台界面: http://localhost:3000
echo   - 后端 Swagger 文档: http://127.0.0.1:8000/docs
echo.
pause
