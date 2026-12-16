# Остановка ботов, запущенных через run-bots.ps1
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

foreach ($name in @("tg-bot", "max-bot")) {
    $pidFile = Join-Path $root "$name.pid"
    if (Test-Path $pidFile) {
        $botPid = Get-Content $pidFile | Select-Object -First 1
        try {
            Stop-Process -Id ([int]$botPid) -Force -ErrorAction Stop
            Write-Host "[$name] остановлен (PID=$botPid)" -ForegroundColor Yellow
        } catch {
            Write-Host "[$name] процесс PID=$botPid уже не работает"
        }
        Remove-Item $pidFile -ErrorAction SilentlyContinue
    } else {
        Write-Host "[$name] файл $name.pid не найден"
    }
}
