# Run in a child job so CIM latency does not block the game launcher.
param([int]$TargetId,[string]$Destination)
$ErrorActionPreference='Stop'
$game=Get-Process -Id $TargetId
while (!$game.HasExited) {
 $game.Refresh()
 if ($game.HasExited) {break}
 $row=[ordered]@{unix_ms=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds();process_ram_bytes=$game.WorkingSet64
                 cpu_pct=@{};gpu_engine_pct=@{};gpu_dedicated_bytes=@{};unavailable=@()}
 foreach ($sensor in 'cpu','engine','memory','ram') {
  try {
   switch ($sensor) {
    cpu {
     foreach ($x in Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor) {
      $row.cpu_pct[$x.Name]=$x.PercentProcessorTime
     }
    }
    engine {
     foreach ($x in Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine -Filter "Name LIKE 'pid_$($TargetId)_%'") {
      if ($x.Name.StartsWith("pid_${TargetId}_")) {$row.gpu_engine_pct[$x.Name.Substring("pid_${TargetId}_".Length)]=$x.UtilizationPercentage}
     }
    }
    memory {
     foreach ($x in Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory -Filter "Name LIKE 'pid_$($TargetId)_%'") {
      if ($x.Name.StartsWith("pid_${TargetId}_")) {$row.gpu_dedicated_bytes[$x.Name.Substring("pid_${TargetId}_".Length)]=$x.DedicatedUsage}
     }
    }
    ram {$row.available_mb=(Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory).AvailableMBytes}
   }
  } catch {
   $row.unavailable+=$sensor
   Write-Warning "Sensor unavailable: $sensor"
  }
 }
 $row.end_ms=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
 $row | ConvertTo-Json -Depth 4 -Compress | Add-Content -LiteralPath $Destination
 Start-Sleep -Milliseconds 1000
}
