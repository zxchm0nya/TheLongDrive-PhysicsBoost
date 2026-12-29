param([string]$options,[string]$tag="recover")
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$env:APPDATA=$PWD.Path
$env:LOCALAPPDATA=$PWD.Path
$p=Start-Process -FilePath "$PWD\tools\gdre_tools.exe" -WindowStyle Hidden -ArgumentList "--headless $options" -RedirectStandardOutput "$tag.log" -RedirectStandardError "$tag.err" -PassThru
if (!$p.WaitForExit(100000)) {$p.Kill();throw 'GDRE timed out'}
$p.ExitCode
Get-Content "$tag.log" -Tail 17
Get-Content "$tag.err" -First 9
if ($p.ExitCode -ne 0) {throw "GDRE failed with code $($p.ExitCode)"}
