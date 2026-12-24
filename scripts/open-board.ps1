<#
.SYNOPSIS
  Start the job-search board server if it isn't running, then open it in Chrome.
#>
param([int]$Port = 8765)

$root = Split-Path $PSScriptRoot -Parent
$board = Join-Path $root 'job-search\app\board.py'
$url = "http://127.0.0.1:$Port/"

# Get-NetTCPConnection answers at once; Test-NetConnection takes seconds on a closed port.
function Test-BoardUp { [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) }
if (-not (Test-BoardUp)) {
    Write-Host "Starting board server on port $Port..."
    Start-Process -FilePath python -ArgumentList "`"$board`"", '--port', $Port, '--no-open' -WorkingDirectory $root -WindowStyle Minimized
    for ($i = 0; $i -lt 20; $i++) {
        Start-Sleep -Milliseconds 500
        if (Test-BoardUp) { break }
    }
} else {
    Write-Host "Board already running."
}

& (Join-Path $PSScriptRoot 'open-in-chrome.ps1') $url
