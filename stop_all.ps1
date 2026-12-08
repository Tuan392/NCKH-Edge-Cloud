Write-Host "=== DANG TAT HE THONG GIAM SAT MOI TRUONG ===" -ForegroundColor Yellow

Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'edge_service|sync_worker' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

docker stop edge-mosquitto | Out-Null

Write-Host "[DA TAT] Da dung Edge Service, Sync Worker va Mosquitto Broker." -ForegroundColor Green