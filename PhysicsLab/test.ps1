param([string]$tag="run",[string]$visual="none")
$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$env:TLD_START_CAR="car05_full"
$env:LAB_RENDER=$visual
foreach ($testRole in 'host','client') {
 New-Item -ItemType Directory -Force -Path "$testRole/profile" | Out-Null
 if (!(Test-Path "$testRole/TheLongDrive.exe")) {Copy-Item -LiteralPath 'build/TheLongDrive.exe' -Destination "$testRole/TheLongDrive.exe"}
 $driver=(Join-Path $PSScriptRoot 'check.gd').Replace('\','/')
 @('[autoload]',('TldNetDriver="*'+$driver+'"'),'[application]','config/custom_user_dir_name="profile"','run/main_scene="res://addons/tld_items/tld_main_menu.tscn"','[display]','window/size/mode=0','window/vsync/vsync_mode=0') | Set-Content "$testRole/override.cfg" -Encoding utf8
}
$graphics = ((Get-Content "$env:APPDATA\TLD\settings.cfg" -Raw) -split '\[audio\]')[0]
if ($graphics.Trim().StartsWith('[video]') -and ($graphics -split '\[').Count -eq 2) {
 foreach ($roleName in 'host','client') {Set-Content "$roleName/profile/settings.cfg" -Value $graphics -Encoding Ascii}
}
function Start-LabGame([string]$role){
 $env:APPDATA="$PWD\$role"
 $env:LOCALAPPDATA=$env:APPDATA
 $env:MODE=$role
 $argsGame=if ($visual -eq $role -or ($role -eq 'host' -and $visual -in 'solo','drive')) {'--windowed --resolution 1920x1080 --disable-vsync --audio-driver Dummy'}else{'--headless'}
 if ($env:LAB_RENDER_THREADS -eq "1" -and $argsGame -ne '--headless') {$argsGame+=' --render-thread separate'}
 Start-Process -FilePath "$PWD\$role\TheLongDrive.exe" -WorkingDirectory "$PWD\$role" -ArgumentList "$argsGame --quit-after 32000" -WindowStyle Hidden -RedirectStandardOutput "$tag.$role.out" -RedirectStandardError "$tag.$role.err" -PassThru
}
$p=Start-LabGame host
try {
 if ($visual -eq "solo") {
  if (!$p.WaitForExit(140000)) {throw 'Solo timeout'}
  Write-Output "Solo $($p.ExitCode)"
  return
 }
 for ($i=0;$i -lt 65;$i++) {
  Start-Sleep -Seconds 1
  if ($p.HasExited -or (Select-String '^HOST ' "$tag.host.out" -Quiet)) {break}
  if (Select-String 'SCRIPT ERROR' "$tag.host.err" -Quiet) {break}
 }
 if (!(Select-String '^HOST 0' "$tag.host.out" -Quiet)) {throw "No host $($p.ExitCode)"}
 $c=Start-LabGame client
 for ($i=0;$i -lt 290;$i++){
  if ($p.WaitForExit(1000)) {break}
  if ($c.HasExited) { $p.WaitForExit(5000);break }
 }
 $c.WaitForExit(5000)
 Write-Output "Host $($p.ExitCode) Client $($c.ExitCode)"
} finally {
 foreach ($proc in $p,$c) { if ($proc -and !$proc.HasExited) {$proc.Kill()} }
 Select-String 'PATCH|HOST |FINISH|FAIL |RESULT |SCRIPT ERROR' "$tag.*.out","$tag.*.err" | Select-Object -First 12 | ForEach-Object {$_.Line.Substring(0,[Math]::Min(190,$_.Line.Length))}
}
