@echo off
setlocal
chcp 65001 >nul
echo 独立对话窗口 - 检查 DSH 桌面补丁
echo 此工具不会关闭或启动 DSH。请保持本窗口打开，直到显示结果。
echo.
python -I -B -X utf8 "%~dp0scripts\auto_adapter.py" apply
set "result=%errorlevel%"
echo.
if "%result%"=="0" (
  echo 校验通过，独立窗口补丁已就绪。你可以自行启动 DSH。
) else if "%result%"=="3" (
  echo DSH 还在使用中。请从托盘完全退出后再双击这个文件。
) else (
  echo 适配已停止。请保留上面的报错，检查 Python 和 DSH 版本。
)
echo 状态文件 "%LOCALAPPDATA%\DSH-Conversation-Window\status.json"
pause
exit /b %result%
