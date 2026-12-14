@echo off
title Color My Idea
if not defined COMFYUI_DIR set "COMFYUI_DIR=D:\AI\ComfyUI\ComfyUI_windows_portable"
echo Starting Color My Idea. Close this window when you are done.
"%COMFYUI_DIR%\python_embeded\python.exe" -s "%~dp0app\server.py" %*
pause
