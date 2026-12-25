# 律隐盾 v1.5.10 · 打包脚本（Windows）
# 用法: 在 v1.5.10 目录下执行 build.bat
# 产物: dist\律隐盾_v1.5.10.exe
# 注意: 如需清理旧构建，请手动删除 build/ 和 dist/ 目录

@echo off
chcp 65001 >nul
echo ============================================
echo  律隐盾 v1.5.10 打包
echo ============================================

cd /d %~dp0

echo [1/3] 安装依赖...
pip install flask requests pyinstaller -q

echo [2/3] PyInstaller 打包...
pyinstaller -F -w --clean --noconfirm ^
  --name "律隐盾_v1.5.10" ^
  --add-data "engine;engine" ^
  --add-data "templates;templates" ^
  --add-data "license_check.py;." ^
  --add-data "batch_restore_blueprint.py;." ^
  launcher.py

echo.
echo 打包完成: dist\律隐盾_v1.5.10.exe
echo 首次启动会自动解压引擎到 ~\.lyinshield\engine\
pause
