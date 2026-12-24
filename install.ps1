# One-time setup for Windows: installs what the job search needs, with winget. Safe to re-run.
# Core (always): Python 3.12, the 'markdown' and 'pypdf' packages.
# Optional (asks): Node, for the resume PDF builder; ffmpeg + uv, for interview practice and dictation.
# Claude Code itself is not installed here: https://claude.com/claude-code
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot

function Have($cmd) { [bool](Get-Command $cmd -ErrorAction SilentlyContinue) }
function Ask($q) { (Read-Host "$q [y/N]") -match '^(y|yes)$' }
function Get-Winget($id, $cmd) {
    if (Have $cmd) { Write-Host "ok   $cmd already installed"; return }
    if (-not (Have winget)) { throw "winget is missing (it ships with Windows 11). Install $id by hand." }
    Write-Host "...  installing $id"
    winget install --id $id -e --accept-package-agreements --accept-source-agreements
    $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not (Have $cmd)) { Write-Warning "$cmd isn't on PATH yet: open a new terminal after this finishes." }
}

Get-Winget "Python.Python.3.12" "python"
if (Have python) {
    python -c "import sys; sys.exit(sys.version_info < (3, 12))"
    if ($LASTEXITCODE) { Write-Warning "Your python is older than 3.12; install 3.12+ and re-run." }
    python -m pip install --quiet markdown pypdf
    Write-Host "ok   pip packages: markdown, pypdf"
}

if (Ask "Resume PDF builder (installs Node 23.6+ and a Chromium, ~300 MB)?") {
    Get-Winget "OpenJS.NodeJS" "node"
    Push-Location "$root\job-search\resume\tools"
    try { npm run setup } finally { Pop-Location }
}

if (Ask "Interview practice and dictation (installs ffmpeg and uv)?") {
    Get-Winget "Gyan.FFmpeg" "ffmpeg"
    Get-Winget "astral-sh.uv" "uv"
    Write-Host "note The speech models download on the first /interview-review. Read-aloud voices need kokoro-v1.0.onnx and voices-v1.0.bin in job-search\interview-practice\models\ (see that folder's README)."
}

if (Ask "Add 'Job Board' to the Start menu?") {
    $lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Job Board.lnk"
    $sc = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $sc.TargetPath = "$root\scripts\open-board.cmd"
    $sc.WorkingDirectory = $root
    $sc.WindowStyle = 7 # minimized: the console only shows the board's log
    $sc.Save()
    Write-Host "ok   Start menu shortcut: $lnk"
}

if (-not (Have claude)) { Write-Warning "Claude Code isn't installed: https://claude.com/claude-code" }
Write-Host "`nDone. Open this folder in Claude Code and run /setup-workspace."
