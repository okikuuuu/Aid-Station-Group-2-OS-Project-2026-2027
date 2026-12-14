# =====================================================================
# Aid Station Resource Management - Live Global Tunnel Launcher
# Automatically connects your laptop server to the worldwide web (4G/5G)
# =====================================================================

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectDir

# Find Python binary
$pyPath = "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe"
if (-not (Test-Path $pyPath)) {
    $pyCmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($pyCmd) { $pyPath = $pyCmd.Source } else { $pyPath = "python" }
}

Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host "  RUNNING AID STATION LIVE GLOBAL EVENT SYSTEM                          " -ForegroundColor Yellow
Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "[1/3] Starting local database & multi-threaded server on port 5000..." -ForegroundColor Green

$serverProcess = Start-Process -FilePath $pyPath -ArgumentList "app.py", "5000" -PassThru -NoNewWindow
Start-Sleep -Seconds 2

Write-Host "[2/3] Launching Cloudflare Global Tunnel (No account needed)..." -ForegroundColor Green
$logFile = Join-Path $projectDir "tunnel_live.log"
if (Test-Path $logFile) { Remove-Item -Force $logFile }

$cloudflaredPath = Join-Path $projectDir "cloudflared.exe"
if (-not (Test-Path $cloudflaredPath)) {
    Write-Host "[ERROR] cloudflared.exe not found in project directory!" -ForegroundColor Red
    Stop-Process -Id $serverProcess.Id -Force
    exit 1
}

$tunnelProcess = Start-Process -FilePath $cloudflaredPath -ArgumentList "tunnel", "--url", "http://127.0.0.1:5000", "--logfile", $logFile -PassThru -NoNewWindow

Write-Host "[3/3] Generating secure global HTTPS web address for mobile phones..." -ForegroundColor Green

$publicUrl = $null
$attempts = 0
while ($attempts -lt 25 -and -not $publicUrl) {
    Start-Sleep -Seconds 1
    $attempts++
    if (Test-Path $logFile) {
        $lines = Get-Content $logFile -ErrorAction SilentlyContinue
        foreach ($line in $lines) {
            if ($line -match "https://[a-zA-Z0-9-]+\.trycloudflare\.com") {
                $publicUrl = $matches[0]
                break
            }
        }
    }
}

Clear-Host
Write-Host "========================================================================" -ForegroundColor Green
Write-Host "   MARATHON / RUNNING EVENT SYSTEM IS LIVE AND ONLINE!                  " -ForegroundColor Yellow
Write-Host "========================================================================" -ForegroundColor Green
Write-Host ""
if ($publicUrl) {
    Write-Host "  PUBLIC LINK FOR VOLUNTEERS (STATIONS A, B, AND C):" -ForegroundColor White
    Write-Host ""
    Write-Host "  >>>  $publicUrl  <<<" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Send this link to all volunteers via WhatsApp, SMS, or Telegram!" -ForegroundColor Yellow
    Write-Host "  Volunteers can be 50 km away on normal 4G/5G mobile phone data." -ForegroundColor Yellow
} else {
    Write-Host "  Local URL: http://localhost:5000" -ForegroundColor Cyan
    Write-Host "  (Tunnel is initializing in background... check tunnel_live.log)" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "------------------------------------------------------------------------" -ForegroundColor DarkGray
Write-Host "  YOUR CONTROLS ON THIS LAPTOP (STATION D):" -ForegroundColor White
Write-Host "  - Master Terminal: http://localhost:5000" -ForegroundColor Cyan
Write-Host "  - Master Password: AdminOnly1234@" -ForegroundColor Magenta
Write-Host "  - Database File:   aid_station.db (Saving all data live)" -ForegroundColor White
Write-Host "------------------------------------------------------------------------" -ForegroundColor DarkGray
Write-Host ""
Write-Host "  [PRESS CTRL + C OR CLOSE THIS WINDOW TO STOP THE SYSTEM]" -ForegroundColor Red
Write-Host "========================================================================" -ForegroundColor Green

# Open browser to Station D on this laptop
Start-Process "http://localhost:5000"

try {
    while ($true) {
        Start-Sleep -Seconds 5
        if ($serverProcess.HasExited -or $tunnelProcess.HasExited) {
            break
        }
    }
} finally {
    Write-Host "`nStopping server and tunnel processes..." -ForegroundColor Yellow
    if ($serverProcess -and -not $serverProcess.HasExited) {
        Stop-Process -Id $serverProcess.Id -Force
    }
    if ($tunnelProcess -and -not $tunnelProcess.HasExited) {
        Stop-Process -Id $tunnelProcess.Id -Force
    }
    if (Test-Path $logFile) { Remove-Item -Force $logFile }
    Write-Host "Shutdown complete." -ForegroundColor Green
}
