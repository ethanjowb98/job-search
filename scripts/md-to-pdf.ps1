<#
.SYNOPSIS
    Convert Markdown file(s) to PDF. Thin wrapper around md_to_pdf.py.

.EXAMPLE
    .\scripts\md-to-pdf.ps1 job-search\README.md

.EXAMPLE
    .\scripts\md-to-pdf.ps1 -All job-search

.EXAMPLE
    .\scripts\md-to-pdf.ps1 job-search\README.md -Output C:\temp\readme.pdf
#>
param(
    [Parameter(Mandatory=$true, ValueFromRemainingArguments=$true)]
    [string[]]$Inputs,

    [string]$Output,

    [switch]$All
)

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyScript = Join-Path $scriptDir "md_to_pdf.py"

$pyArgs = @()
if ($All) { $pyArgs += "--all" }
if ($Output) { $pyArgs += "-o"; $pyArgs += $Output }
$pyArgs += $Inputs

python $pyScript @pyArgs
