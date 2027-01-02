@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PY_CMD="
set "ICON_FILE=%~dp0assets\KeySteamAutoVerify.ico"
if defined KSAV_PYTHON set "PY_CMD=%KSAV_PYTHON%"
if not defined PY_CMD if exist ".venv\Scripts\python.exe" set "PY_CMD=.venv\Scripts\python.exe"
if not defined PY_CMD (
  python -c "import PyInstaller" >nul 2>nul
  if not errorlevel 1 set "PY_CMD=python"
)
if not defined PY_CMD (
  py -3.13 -c "import PyInstaller" >nul 2>nul
  if not errorlevel 1 set "PY_CMD=py -3.13"
)
if not defined PY_CMD (
  echo [失败] 没有找到安装了 PyInstaller 的 Python。
  echo        请先安装依赖，或用 KSAV_PYTHON 指定构建解释器。
  exit /b 1
)

echo ============================================
echo  KeySteam 验证码助手 - GUI 单文件打包
echo ============================================

%PY_CMD% -c "import zxingcpp, PIL.ImageGrab, requests, websocket" || exit /b 1
%PY_CMD% -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name KeySteamAutoVerify ^
  --icon "%ICON_FILE%" ^
  --add-data "%ICON_FILE%;assets" ^
  --add-data "%~dp0assets\shields.png;assets" ^
  --copy-metadata zxing-cpp ^
  --exclude-module cv2 --exclude-module numpy --exclude-module pytesseract ^
  --exclude-module PIL.AvifImagePlugin --exclude-module PIL._avif ^
  --exclude-module PIL._imagingft ^
  --exclude-module uiautomation --exclude-module comtypes ^
  --exclude-module src.browser_cookie --exclude-module cryptography ^
  --distpath dist ^
  --workpath build\gui ^
  --specpath build\gui ^
  src\gui.py

if errorlevel 1 (
  echo.
  echo [失败] 打包出错，请把上面的错误信息发给开发者。
  exit /b 1
)

echo.
echo [完成] 单文件 exe: dist\KeySteamAutoVerify.exe
endlocal
