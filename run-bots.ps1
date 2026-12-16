# Запуск ботов в фоне с логами в корне проекта.
# Использование: правой кнопкой -> "Выполнить с помощью PowerShell"
# или: powershell -ExecutionPolicy Bypass -File .\run-bots.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

function Start-Bot($name, $dir) {
    $python = Join-Path $root "$dir\.venv\Scripts\python.exe"
    $envFile = Join-Path $root "$dir\.env"
    if (-not (Test-Path $python)) {
        Write-Host "[$name] не найден venv: $python" -ForegroundColor Red
        return
    }
    if (-not (Test-Path $envFile)) {
        Write-Host "[$name] не найден .env: $envFile" -ForegroundColor Red
        return
    }
    $out = Join-Path $root "$name.log"
    $err = Join-Path $root "$name.err.log"
    $proc = Start-Process -FilePath $python `
        -ArgumentList "-m", "app.main" `
        -WorkingDirectory (Join-Path $root $dir) `
        -RedirectStandardOutput $out `
        -RedirectStandardError $err `
        -WindowStyle Hidden `
        -PassThru
    Set-Content -Path (Join-Path $root "$name.pid") -Value $proc.Id
    Write-Host "[$name] запущен, PID=$($proc.Id), лог: $out" -ForegroundColor Green
}

Start-Bot "tg-bot" "tg-bot"
Start-Bot "max-bot" "max-bot"

Write-Host ""
Write-Host "Логи: tg-bot.log и max-bot.log в $root"
Write-Host "Остановка: powershell -ExecutionPolicy Bypass -File .\stop-bots.ps1"
