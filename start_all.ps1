$ErrorActionPreference = "SilentlyContinue"
Write-Host "=== KHOI DONG HE THONG GIAM SAT MOI TRUONG (EDGE-CLOUD) ===" -ForegroundColor Cyan

# 1. Kiem tra va tu dong mo Docker Desktop neu chua chay
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[1/4] Dang mo Docker Desktop (cho khoang 15-20s)..." -ForegroundColor Yellow
    Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    do {
        Start-Sleep -Seconds 3
        docker info *> $null
    } while ($LASTEXITCODE -ne 0)
}
Write-Host "[1/4] Docker Desktop da san sang." -ForegroundColor Green

# 2. Bat container Mosquitto MQTT Broker
Write-Host "[2/4] Dang bat Mosquitto Broker..." -ForegroundColor Cyan
docker start edge-mosquitto | Out-Null

# 3. Tat tien trinh cu (tranh chay trung) va khoi dong ngam Edge + Sync Worker
Write-Host "[3/4] Dang chay ngam Edge Service & Sync Worker..." -ForegroundColor Cyan
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'edge_service|sync_worker' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

$py = "E:\NCKH\venv_nckh\Scripts\python.exe"
Start-Process -FilePath $py -ArgumentList "-u", "edge_service.py" -WorkingDirectory "E:\NCKH\edge_gateway" -WindowStyle Hidden -RedirectStandardOutput "E:\NCKH\edge_gateway\edge.log" -RedirectStandardError "E:\NCKH\edge_gateway\edge_err.log"
Start-Process -FilePath $py -ArgumentList "-u", "sync_worker.py" -WorkingDirectory "E:\NCKH\edge_gateway" -WindowStyle Hidden -RedirectStandardOutput "E:\NCKH\edge_gateway\sync.log" -RedirectStandardError "E:\NCKH\edge_gateway\sync_err.log"

Start-Sleep -Seconds 2

# 4. Mo thang Dashboard Grafana Cloud tren trinh duyet
Write-Host "[4/4] Dang mo Dashboard Grafana Cloud..." -ForegroundColor Cyan
Start-Process "https://tanpeanut949.grafana.net/d/thrntsv/cam-bien-nhiet"

Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000" -WorkingDirectory "E:\NCKH\web_dashboard" -WindowStyle Hidden