<#
.SYNOPSIS
  Open URLs in the Chrome profile signed in to a specific Google account.

.DESCRIPTION
  Looks up the profile folder for -Account in Chrome's "Local State" (so it keeps
  working if profile folder numbers change), then launches Chrome with
  --profile-directory=<that folder>. URLs come from -Url and/or from every
  http(s) link found in -File (e.g. job-search/data/job-search-links.md).

.EXAMPLE
  .\scripts\open-in-chrome.ps1 https://www.linkedin.com/jobs/
.EXAMPLE
  .\scripts\open-in-chrome.ps1 -File job-search\data\job-search-links.md
.EXAMPLE
  .\scripts\open-in-chrome.ps1 -Account you@gmail.com -Url https://mail.google.com/
.EXAMPLE
  .\scripts\open-in-chrome.ps1 -List      # show every profile and its account
#>
param(
    [Parameter(Position = 0, ValueFromRemainingArguments = $true)]
    [string[]]$Url = @(),
    [string]$File,
    [string]$Account = $env:CHROME_ACCOUNT,
    [switch]$NewWindow,
    [switch]$List
)

$ErrorActionPreference = 'Stop'
# No -Account and no CHROME_ACCOUNT: use the first email in the Browser section of the active workspace's rules.md.
if (-not $Account -and -not $List) {
    $repo = Split-Path -Parent $PSScriptRoot
    $rules = (& python (Join-Path $repo 'job-search\app\tracker.py') workspace rules) | Select-Object -First 1
    if ($rules -and (Test-Path $rules)) {
        $browser = ((Get-Content $rules -Raw -Encoding UTF8) -split '(?m)^# ' | Where-Object { $_ -like 'Browser*' } | Select-Object -First 1)
        $m = [regex]::Match([string]$browser, '[\w.+-]+@[\w-]+\.[\w.-]+')
        if ($m.Success) { $Account = $m.Value }
    }
    if (-not $Account) { throw "No Chrome account: pass -Account, set CHROME_ACCOUNT, or write the account's email in the Browser section of rules.md." }
}
$userData = Join-Path $env:LOCALAPPDATA 'Google\Chrome\User Data'
$localState = Join-Path $userData 'Local State'
if (-not (Test-Path $localState)) { throw "Chrome 'Local State' not found at $localState" }

$profiles = (Get-Content $localState -Raw -Encoding UTF8 | ConvertFrom-Json).profile.info_cache.PSObject.Properties |
    ForEach-Object { [pscustomobject]@{ Folder = $_.Name; Name = $_.Value.name; Account = $_.Value.user_name } }

if ($List) { $profiles | Sort-Object Folder | Format-Table -AutoSize; return }

$match = $profiles | Where-Object { $_.Account -eq $Account } | Select-Object -First 1
if (-not $match) { throw "No Chrome profile signed in as '$Account'. Run with -List to see profiles." }

$chrome = @(
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) { throw 'chrome.exe not found in the standard install paths.' }

$urls = @($Url | Where-Object { $_ })
if ($File) {
    $text = Get-Content $File -Raw -Encoding UTF8
    $urls += [regex]::Matches($text, 'https?://[^\s<>()`"''\]]+') | ForEach-Object { $_.Value.TrimEnd('.', ',', ';', ':') }
}
$urls = $urls | Select-Object -Unique

$chromeArgs = @("--profile-directory=`"$($match.Folder)`"")
if ($NewWindow) { $chromeArgs += '--new-window' }
$chromeArgs += $urls | ForEach-Object { "`"$_`"" }

Write-Host ("Opening {0} URL(s) in '{1}' ({2}, {3})" -f $urls.Count, $match.Name, $match.Account, $match.Folder)
Start-Process -FilePath $chrome -ArgumentList $chromeArgs
