@echo off
REM VDWall: exe + installer (VDWall_Setup.exe) banata hai. Windows par chalao.
cd /d "%~dp0"

python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :err

REM --onedir: installer ke liye best (jaldi start hota hai, antivirus false-alarm kam)
python -m PyInstaller --noconfirm --clean --noconsole --onedir --name VDWall vdwall.py
if errorlevel 1 goto :err
echo.
echo [OK] App ban gaya: dist\VDWall\VDWall.exe

set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" goto :inno
set "ISCC=%LocalAppData%\Programs\Inno Setup 6\ISCC.exe"
if exist "%ISCC%" goto :inno
echo.
echo Inno Setup nahi mila. Install karo (free): https://jrsoftware.org/isdl.php
echo phir ye bat dobara chalao, ya installer.iss ko Inno Setup me khol kar Compile dabao.
goto :end

:inno
"%ISCC%" installer.iss
if errorlevel 1 goto :err
echo.
echo [OK] Installer ready: installer_output\VDWall_Setup.exe
goto :end

:err
echo.
echo [ERROR] Kuch fail hua, upar ka message dekho.
:end
pause
