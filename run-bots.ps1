# Локальный запуск ботов (Windows) без Docker.
#
# Первый запуск делает всё сам: создаёт venv, ставит зависимости,
# создаёт .env из .env.example и подсказывает, что вписать.
# Затем запускает оба бота в фоне и пишет логи в корень проекта.
#
# Использование:
#   powershell -ExecutionPolicy Bypass -File .\run-bots.ps1
#
# Повторный запуск просто перезапускает ботов (старые процессы
# с теми же PID-файлами сначала останавливаются).

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

function Get-PythonLauncher {
    foreach ($candidate in @("python", "py")) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($cmd) { return $cmd.Source }
    }
    throw "Python не найден. Установите Python 3.11+ и добавьте его в PATH."
}

function Ensure-Venv($name, $dir, $checkModules) {
    # Вывод pip/импортов в stderr не должен считаться фатальной ошибкой PowerShell
    $ErrorActionPreference = "Continue"
    $botDir = Join-Path $root $dir
    $venvPython = Join-Path $botDir ".venv\Scripts\python.exe"

    if (-not (Test-Path $venvPython)) {
        Write-Host "[$name] Первый запуск: создаю venv (1-2 минуты)..." -ForegroundColor Cyan
        $python = Get-PythonLauncher
        & $python -m venv (Join-Path $botDir ".venv")
        if ($LASTEXITCODE -ne 0) { throw "[$name] Не удалось создать venv" }
    }

    # Проверяем, что зависимости на месте (venv мог остаться пустым после копирования)
    & $venvPython -c "import $checkModules" 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[$name] Устанавливаю зависимости (1-2 минуты)..." -ForegroundColor Cyan
        & $venvPython -m pip install --quiet --upgrade pip
        & $venvPython -m pip install --quiet -r (Join-Path $botDir "requirements.txt")
        if ($LASTEXITCODE -ne 0) { throw "[$name] Не удалось установить зависимости" }
        & $venvPython -c "import $checkModules" 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "[$name] Зависимости установлены, но не импортируются" }
    }
    return $venvPython
}

function Ensure-Env($name, $dir) {
    $envPath = Join-Path $root "$dir\.env"
    if (Test-Path $envPath) { return $true }

    Copy-Item (Join-Path $root "$dir\.env.example") $envPath
    Write-Host "[$name] Создан $envPath из .env.example." -ForegroundColor Yellow
    Write-Host "[$name] Откройте его и впишите BOT_TOKEN (и при необходимости ADMIN_CHAT_ID), затем запустите скрипт снова." -ForegroundColor Yellow
    return $false
}

function Test-Token($name, $dir) {
    $envPath = Join-Path $root "$dir\.env"
    $line = Get-Content $envPath | Where-Object { $_ -match '^\s*BOT_TOKEN=' } | Select-Object -First 1
    if (-not $line) {
        Write-Host "[$name] В .env нет строки BOT_TOKEN." -ForegroundColor Red
        return $false
    }
    $value = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'")
    if (-not $value -or $value -match 'PASTE_|max_bot_access_token_here|ABC-DEF1234') {
        Write-Host "[$name] Впишите настоящий токен в BOT_TOKEN ($envPath)." -ForegroundColor Red
        return $false
    }
    return $true
}

function Start-Bot($name, $dir, $python) {
    $out = Join-Path $root "$name.log"
    $err = Join-Path $root "$name.err.log"
    $pidFile = Join-Path $root "$name.pid"

    if (Test-Path $pidFile) {
        $oldPid = Get-Content $pidFile | Select-Object -First 1
        Stop-Process -Id ([int]$oldPid) -Force -ErrorAction SilentlyContinue
        Remove-Item $pidFile -ErrorAction SilentlyContinue
    }

    $env:PYTHONUNBUFFERED = "1"
    $proc = Start-Process -FilePath $python `
        -ArgumentList "-m", "app.main" `
        -WorkingDirectory (Join-Path $root $dir) `
        -RedirectStandardOutput $out `
        -RedirectStandardError $err `
        -WindowStyle Hidden `
        -PassThru
    Set-Content -Path $pidFile -Value $proc.Id
    Write-Host "[$name] запущен, PID=$($proc.Id), лог: $out" -ForegroundColor Green
}

$bots = @(
    @{ Name = "tg-bot";  Dir = "tg-bot";  Modules = "aiogram, uvicorn, fastapi, httpx, pydantic_settings" },
    @{ Name = "max-bot"; Dir = "max-bot"; Modules = "uvicorn, fastapi, httpx, pydantic_settings" }
)

$ready = @()
foreach ($bot in $bots) {
    $name = $bot.Name
    $dir = $bot.Dir
    try {
        $python = Ensure-Venv $name $dir $bot.Modules
        if (-not (Ensure-Env $name $dir)) { continue }
        if (-not (Test-Token $name $dir)) { continue }
        $ready += @{ Name = $name; Dir = $dir; Python = $python }
    } catch {
        Write-Host "[$name] Ошибка подготовки: $($_.Exception.Message)" -ForegroundColor Red
    }
}

if ($ready.Count -eq 0) {
    Write-Host ""
    Write-Host "Ни одного бота не запущено. Заполните .env и запустите скрипт снова." -ForegroundColor Yellow
    exit 1
}

foreach ($bot in $ready) {
    Start-Bot $bot.Name $bot.Dir $bot.Python
}

Write-Host ""
Write-Host "Логи: tg-bot.log и max-bot.log в $root"
Write-Host "Остановка: powershell -ExecutionPolicy Bypass -File .\stop-bots.ps1"
