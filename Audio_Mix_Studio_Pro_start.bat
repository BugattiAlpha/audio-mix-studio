@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo 仮想環境が見つかりません。
    echo 次のコマンドでセットアップしてください:
    echo   py -3.12 -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    echo （uv を使う場合は README の手順を参照）
    pause
    exit /b 1
)

set "PYTHONPATH=%~dp0src"
".venv\Scripts\python.exe" -m audio_mix_studio %*
if errorlevel 1 (
    echo.
    echo Audio Mix Studio Pro が異常終了しました。上のメッセージを確認してください。
    pause
    exit /b 1
)
