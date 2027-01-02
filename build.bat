@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================
echo  KeySteam 验证码自动化 - 打包
echo ============================================

if not defined KSAV_PYTHON if exist ".venv\Scripts\python.exe" set "KSAV_PYTHON=.venv\Scripts\python.exe"
if not defined KSAV_PYTHON set "KSAV_PYTHON=python"
%KSAV_PYTHON% -c "import zxingcpp, PIL.ImageGrab, requests, websocket" || exit /b 1
%KSAV_PYTHON% -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --console ^
  --name KeySteamAutoVerify-cli ^
  --copy-metadata zxing-cpp ^
  --exclude-module cv2 --exclude-module numpy --exclude-module pytesseract ^
  --exclude-module PIL.AvifImagePlugin --exclude-module PIL._avif ^
  --exclude-module uiautomation --exclude-module comtypes ^
  --exclude-module src.browser_cookie --exclude-module cryptography ^
  --distpath dist ^
  --workpath build ^
  --specpath build ^
  src\main.py

if errorlevel 1 (
  echo.
  echo [失败] 打包出错
  exit /b 1
)

echo.
echo [完成] 输出: dist\KeySteamAutoVerify-cli.exe
endlocal
