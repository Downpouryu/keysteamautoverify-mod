@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================
echo  KeySteam 验证码助手 - GUI 单文件打包
echo ============================================

python -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name KeySteamAutoVerify ^
  --collect-all uiautomation ^
  --collect-all comtypes ^
  --hidden-import websocket ^
  --hidden-import cryptography ^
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
