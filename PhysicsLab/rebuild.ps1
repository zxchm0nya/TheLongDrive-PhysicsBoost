#requires -Version 7.4
param([string]$SourceDir='D:\Game\The Long Drive')
$ErrorActionPreference='Stop'
$sourceDir=(Resolve-Path -LiteralPath $SourceDir).Path
if ($sourceDir.TrimEnd([IO.Path]::DirectorySeparatorChar) -eq $PSScriptRoot -or
    $sourceDir.StartsWith($PSScriptRoot+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) {
    throw 'Keep the input copy outside PhysicsLab'
}
$exe = Join-Path $sourceDir 'TheLongDrive.exe'
if ((Get-FileHash -LiteralPath $exe).Hash -ne '4fb6330eb462fd4104775a4f79d497bc94b5de98a08cd4d1f4a69bf1a4e0cbbc') {
    throw 'The original game changed. Do not apply this patch to another release.'
}
$previousSource=$env:PHYSICSLAB_SOURCE_EXE
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:PHYSICSLAB_SOURCE_EXE=$exe
    foreach ($dir in 'build','verify','compiled') {New-Item -ItemType Directory -Force -Path $dir | Out-Null}
    if (!(Test-Path 'src/addons')) {
        .\gdre.ps1 ('--recover="' + $exe + '" --scripts-only --output=src') recover
    }
    python transform.py
    if ($LASTEXITCODE -ne 0) {throw 'Transform failed'}
    $originals = Get-ChildItem modified -Recurse -Filter *.gd | ForEach-Object {
        '--compile=src/addons/' + [IO.Path]::GetRelativePath((Join-Path $PWD modified),$_.FullName).Replace('\','/')
    }
    .\gdre.ps1 (($originals -join ' ') + ' --bytecode=ebc36a7 --output=verify') verify
    .\gdre.ps1 '--compile=modified/alapok_net/net_body.gd --compile=modified/alapok_vehicle/vehicle.gd --compile=modified/alapok_vehicle/vehicle_cargo.gd --compile=modified/tld_items/tld_cacti.gd --compile=modified/alapok_save/saves.gd --compile=modified/alapok_terrain/terrain.gd --compile=modified/tld_items/tld_crows.gd --compile=modified/tld_items/tld_physics_range.gd --compile=modified/tld_items/tld_metal_cursor.gd --compile=modified/alapok_core/core_settings.gd --bytecode=ebc36a7 --output=compiled' compiled
    python assemble.py build
    if ($LASTEXITCODE -ne 0) {throw 'Assembly failed'}
    python validate.py | Tee-Object build/validation.txt
    if ($LASTEXITCODE -ne 0) {throw 'Binary check failed'}
    foreach ($lib in 'libgodotsteam.windows.template_release.x86_64.dll','libwebrtc_native.windows.template_release.x86_64.dll','steam_api64.dll') {
        $from = Join-Path $sourceDir $lib
        $to = Join-Path "$PSScriptRoot\build" $lib
        if (!(Test-Path -LiteralPath $to)) {Copy-Item -LiteralPath $from -Destination $to}
        if ((Get-FileHash -LiteralPath $from).Hash -ne (Get-FileHash -LiteralPath $to).Hash) {throw "Library mismatch $lib"}
    }
} finally {
    $env:PHYSICSLAB_SOURCE_EXE=$previousSource
    Pop-Location
}
