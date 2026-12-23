# Launch the HotsSpy dashboard in its native window with no console.
# Stops any running instance first, then starts pythonw.exe detached so no
# command prompt window is allocated.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

Get-CimInstance Win32_Process |
    Where-Object { $_.CommandLine -like '*hots.py*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Milliseconds 800
Remove-Item (Join-Path $root 'data\dashboard_port.txt') -ErrorAction SilentlyContinue

Start-Process -FilePath (Join-Path $root '.venv\Scripts\pythonw.exe') `
    -ArgumentList (Join-Path $root 'hots.py')

# Poll until the dashboard responds instead of waiting a fixed amount.
$portFile = Join-Path $root 'data\dashboard_port.txt'
$deadline = (Get-Date).AddSeconds(8)
$state = $null
$port = $null
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 400
    if (Test-Path $portFile) {
        $port = (Get-Content $portFile).Trim()
        try {
            $state = Invoke-RestMethod ("http://127.0.0.1:{0}/api/state" -f $port) -TimeoutSec 2
            break
        } catch {
            $state = $null
        }
    }
}
if ($state) {
    Write-Output ("dashboard up on port $port, status: " + $state.status)
} elseif ($port) {
    Write-Output "port $port written but not answering yet"
} else {
    Write-Output "no port file yet"
}