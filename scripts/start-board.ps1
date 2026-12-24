# Starts the job board in a minimized window, so your phone can reach it. To start it at sign-in, put a
# shortcut in the shell:startup folder with this target:
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<full path to this file>"
# python, not pythonw: the board writes to its console.
$root = Split-Path $PSScriptRoot
if (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Port 8765 is in use: the job board is probably running already."
    return
}
$python = (Get-Command python -ErrorAction Stop).Source
Start-Process -FilePath $python -ArgumentList "`"$root\job-search\app\board.py`"", "--no-open" `
    -WorkingDirectory $root -WindowStyle Minimized
