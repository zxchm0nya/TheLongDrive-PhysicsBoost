#requires -Version 7.4
param([string]$options,[string]$tag="recover")
$ErrorActionPreference="Stop"
$profileDir=Join-Path $PSScriptRoot 'gdre-profile'
New-Item -ItemType Directory -Force -Path $profileDir | Out-Null
$out=Join-Path $PSScriptRoot "$tag.log"
$err=Join-Path $PSScriptRoot "$tag.err"
$p=Start-Process -FilePath "$PSScriptRoot/tools/gdre_tools.exe" -WorkingDirectory $PSScriptRoot `
    -Environment @{APPDATA=$profileDir;LOCALAPPDATA=$profileDir} -ArgumentList "--headless $options" `
    -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
if (!$p.WaitForExit(100000)) {$p.Kill();throw 'GDRE timed out'}
$p.WaitForExit()
Get-Content -LiteralPath $out -Tail 17
Get-Content -LiteralPath $err -First 9
if ($p.ExitCode -ne 0) {throw "GDRE failed with code $($p.ExitCode)"}
