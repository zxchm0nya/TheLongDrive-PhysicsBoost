#requires -Version 7.4
param(
 [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$')][string]$tag="run",
 [ValidateSet('none','link','host','client','drive','solo')][string]$visual="none",
 [string]$Build="$PSScriptRoot/build", [string]$Preset, [switch]$Stock,
 [switch]$DiagnosticSeparate, [switch]$PrepareOnly, [switch]$Telemetry
)
$ErrorActionPreference='Stop'
$visual=$visual.ToLowerInvariant()
$sourceHash='4fb6330eb462fd4104775a4f79d497bc94b5de98a08cd4d1f4a69bf1a4e0cbbc'
$source=(Resolve-Path -LiteralPath $Build).Path
$exe=Join-Path $source 'TheLongDrive.exe'
$sha=(Get-FileHash -LiteralPath $exe).Hash.ToLowerInvariant()
if ($Stock) {
 if ($sha -ne $sourceHash) {throw 'Unsupported stock EXE'}
} else {
 $report=Get-Content -LiteralPath (Join-Path $source 'validation.txt')
 if ($report -notcontains "Original SHA256 $sourceHash" -or $report -notcontains "Physics SHA256 $sha" -or
     $report -notcontains 'Unchanged records: 10522' -or $sha -eq $sourceHash) {throw 'Missing or mismatched build validation'}
}
if ($env:LAB_RENDER_THREADS -eq '1' -or $env:LAB_PROFILE -eq '1') {
 throw 'Unset LAB_RENDER_THREADS and LAB_PROFILE. Use -DiagnosticSeparate for regression diagnosis only.'
}
if ($DiagnosticSeparate -and $visual -in 'none','link') {throw 'Diagnostic needs a rendered role'}
if ($Preset) {
 $graphics=(Get-Content -LiteralPath $Preset -Raw).Trim()
 if ($graphics -notmatch '^\[video\]\r?\n' -or $graphics.Substring(7) -match '(?m)^\s*\[') {throw 'Expected standalone video preset'}
}
$runs=Join-Path $PSScriptRoot 'runs'
New-Item -ItemType Directory -Force -Path $runs | Out-Null
if ((Get-Item -LiteralPath $runs).Attributes -band [IO.FileAttributes]::ReparsePoint) {throw 'Linked run root'}
$run=Join-Path $runs $tag
New-Item -ItemType Directory -Path $run | Out-Null
$roles=if ($visual -eq 'solo') {@('host')} else {@('host','client')}
$libs=@('libgodotsteam.windows.template_release.x86_64.dll','libwebrtc_native.windows.template_release.x86_64.dll','steam_api64.dll')
$driver=(Join-Path $PSScriptRoot 'check.gd').Replace('\','/')
$hashes=[ordered]@{}
foreach ($role in $roles) {
 $dir=Join-Path $run $role
 New-Item -ItemType Directory -Path "$dir/profile" | Out-Null
 foreach ($file in @('TheLongDrive.exe') + $libs) {
  $from=Join-Path $source $file
  $to=Join-Path $dir $file
  Copy-Item -LiteralPath $from -Destination $to
  $expected=if ($file -eq 'TheLongDrive.exe') {$sha} else {(Get-FileHash -LiteralPath $from).Hash}
  if ((Get-FileHash -LiteralPath $to).Hash -ne $expected) {throw "Copy mismatch $file"}
  if ($file -ne 'TheLongDrive.exe') {
   if ($hashes[$file] -and $hashes[$file] -ne $expected) {throw 'Library changed during staging'}
   $hashes[$file]=$expected
  }
 }
 @('[autoload]',('TldNetDriver="*'+$driver+'"'),'[application]','config/use_custom_user_dir=true',
   'config/custom_user_dir_name="profile"','run/main_scene="res://addons/tld_items/tld_main_menu.tscn"',
   '[display]','window/size/mode=0','window/vsync/vsync_mode=0') | Set-Content -LiteralPath "$dir/override.cfg" -Encoding utf8
 if ($Preset) {
  Set-Content -LiteralPath "$dir/profile/settings.cfg" -Value $graphics -Encoding utf8
  $hashes['video']=(Get-FileHash -LiteralPath "$dir/profile/settings.cfg").Hash
 }
}
$meta=[ordered]@{sha=$sha;stock=$Stock.IsPresent;visual=$visual;diagnostic=$DiagnosticSeparate.IsPresent
 telemetry=$Telemetry.IsPresent;hashes=$hashes;driver=(Get-FileHash -LiteralPath $driver).Hash;backend=(Get-FileHash -LiteralPath "$PSScriptRoot/loop.gd").Hash}
if ($IsWindows) {
 $meta.cpu=@((Get-CimInstance Win32_Processor).Name)
 $meta.gpu=@(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion)
 $meta.ram_bytes=(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
 $meta.os=[Environment]::OSVersion.VersionString
}
$meta | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath "$run/meta.json"
if ($PrepareOnly) {Write-Output "Prepared $tag $sha"; return}
if (!$IsWindows) {throw 'Runtime requires Windows'}
function Start-LabGame([string]$role){
 $dir=Join-Path $run $role
 $childEnv=@{APPDATA=$dir;LOCALAPPDATA=$dir;MODE=$role;LAB_RENDER=$visual;TLD_START_CAR='car05_full'}
 $rendered=$visual -eq $role -or ($role -eq 'host' -and $visual -in 'solo','drive')
 $options=if ($rendered) {'--windowed --resolution 1920x1080 --disable-vsync --audio-driver Dummy'}else{'--headless'}
 if ($DiagnosticSeparate -and $rendered) {$options+=' --render-thread separate'}
 Start-Process -FilePath "$dir/TheLongDrive.exe" -WorkingDirectory $dir -Environment $childEnv -ArgumentList "$options --quit-after 60000" -RedirectStandardOutput "$run/$role.out" -RedirectStandardError "$run/$role.err" -PassThru
}
$p=$c=$job=$null
try {
 $p=Start-LabGame host
 if ($visual -ne 'solo') {
  for ($i=0;$i -lt 65;$i++) {
   Start-Sleep -Seconds 1
   if ($p.HasExited -or (Select-String '^HOST ' "$run/host.out" -Quiet)) {break}
   if (Select-String 'SCRIPT ERROR' "$run/host.err" -Quiet) {break}
  }
  if (!(Select-String '^HOST 0$' "$run/host.out" -Quiet)) {throw 'Host not ready'}
  $c=Start-LabGame client
 }
 if ($Telemetry) {
  $target=if ($visual -eq 'client') {$c} else {$p}
  $job=Start-Job -FilePath "$PSScriptRoot/telemetry.ps1" -ArgumentList $target.Id,"$run/sensors.jsonl"
 }
 if (!$p.WaitForExit(300000)) {throw 'Host timeout'}
 $p.WaitForExit()
 if ($c) {
  if (!$c.WaitForExit(15000)) {throw 'Client timeout'}
  $c.WaitForExit()
 }
 if ($p.ExitCode -ne 0 -or ($c -and $c.ExitCode -ne 0)) {throw "Host $($p.ExitCode) Client $($c.ExitCode)"}
 if ($job) {
  if (!(Wait-Job $job -Timeout 20)) {throw 'Telemetry timeout'}
  Receive-Job $job
 }
 'ok' | Set-Content -LiteralPath "$run/exits.ok"
 python "$PSScriptRoot/results.py" $run
 if ($LASTEXITCODE -ne 0) {throw 'Run rejected, inspect both logs'}
} finally {
 foreach ($proc in $p,$c) { if ($proc -and !$proc.HasExited) {$proc.Kill()} }
 if ($job) {Remove-Job $job -Force}
 Select-String 'PATCH|HOST |FINISH|FAIL |RESULT |ERROR|WARNING|buffer_update|HANDOVER' "$run/*.out","$run/*.err" | ForEach-Object {$_.Line}
}
