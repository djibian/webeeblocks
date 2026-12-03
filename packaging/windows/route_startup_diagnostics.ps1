# Observation only: never sends a WWI request, changes a Runtime state,
# retries a failed launch, or interprets a missing marker as a policy cause.
function Get-WebeeBlocksStartupClassification {
  param([string]$NativeText, [string]$Name, [string]$ProcessObservation)
  $escaped = [regex]::Escape($Name)
  if ($NativeText -match "(?im)^[^\r\n]*$escaped[^\r\n]*failed to start:" -or
      $NativeText -match "(?im)^[^\r\n]*failed to start:[^\r\n]*$escaped") { return 'failed-to-start' }
  if ($NativeText -match "(?im)^[^\r\n]*$escaped[^\r\n]*controller crashed") { return 'crashed' }
  if ($NativeText -match "(?im)^[^\r\n]*$escaped[^\r\n]*controller exited with status") { return 'exited-with-status' }
  if ($NativeText -match "(?im)^[^\r\n]*$escaped[^\r\n]*controller exited successfully") { return 'exited-successfully' }
  if ($NativeText -match "(?im)^[^\r\n]*$escaped[^\r\n]*(controller directory has not been found|could not find the controller directory)" -or
      $NativeText -match "(?im)^[^\r\n]*(controller directory has not been found|could not find the controller directory)[^\r\n]*$escaped") { return 'lookup-failed' }
  return $ProcessObservation
}

function Read-WebeeBlocksStartupTail {
  param([string]$Path)
  if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return '' }
  $file = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
  try {
    $count = [int][Math]::Min(65536, $file.Length)
    if ($count -eq 0) { return '' }
    $file.Seek(-$count, [IO.SeekOrigin]::End) | Out-Null
    $buffer = New-Object byte[] $count
    $read = $file.Read($buffer, 0, $count)
    return [Text.Encoding]::UTF8.GetString($buffer, 0, $read)
  } finally { $file.Dispose() }
}

function New-WebeeBlocksStartupJournal {
  param($Session)
  $base = Split-Path -Parent (Get-WebeeBlocksSessionBase)
  $logs = Join-Path $base 'Startup-R2025a'
  [IO.Directory]::CreateDirectory($logs) | Out-Null
  if ((Get-Item -LiteralPath $logs -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    throw 'Dossier de diagnostic redirige : preparation refusee.'
  }
  $path = Join-Path $logs ("startup-" + $Session.Token + ".json")
  $source = ([IO.File]::ReadAllText((Join-Path $PSScriptRoot 'SOURCE_SHA'))).Trim()
  if ($source -cnotmatch '^[0-9a-f]{40}$') { throw 'Provenance du paquet invalide.' }
  return [PSCustomObject]@{
    Path=$path; Source=$source; Index=[int]$index; Fps=[int]$fpsText
    Stdout=(Join-Path $Session.Staging 'native-stdout.tmp')
    Stderr=(Join-Path $Session.Staging 'native-stderr.tmp')
    ReadySeen=$false
    TimingSeen=$false
    ClockSamples=@{}
    ClockInvalid=$false
    FlightSeen=$false
    EvaluatorSeen=$false
    Samples=@()
  }
}

function Get-WebeeBlocksControllerCensus {
  param([System.Diagnostics.Process]$Process)
  $answer = @{flight='observation-unavailable'; evaluator='observation-unavailable'}
  if ($null -eq $Process) { return $answer }
  try {
    $Process.Refresh()
    if ($Process.HasExited) { return @{flight='engine-exited'; evaluator='engine-exited'} }
    $engine = @(Get-CimInstance -ClassName Win32_Process -Filter "ParentProcessId=$($Process.Id) AND Name='webots-bin.exe'" -OperationTimeoutSec 2 -ErrorAction Stop)
    if ($engine.Count -ne 1) { return @{flight='engine-not-observed'; evaluator='engine-not-observed'} }
    $children = @(Get-CimInstance -ClassName Win32_Process -Filter "ParentProcessId=$($engine[0].ProcessId)" -OperationTimeoutSec 2 -ErrorAction Stop)
    foreach ($entry in @(
        @{key='flight'; name='grand_prix_route_flight.exe'; path='controllers\grand_prix_route_flight\grand_prix_route_flight.exe'},
        @{key='evaluator'; name='webeeblocks-gp-python.exe'; path='runtime\python\webeeblocks-gp-python.exe'})) {
      $found = @($children | Where-Object { $_.Name -ieq $entry.name })
      if ($found.Count -eq 0) { $answer[$entry.key]='not-observed'; continue }
      if ($found.Count -ne 1 -or [string]::IsNullOrWhiteSpace($found[0].ExecutablePath)) {
        $answer[$entry.key]='identity-unavailable'; continue
      }
      $expected = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot $entry.path))
      if ([IO.Path]::GetFullPath($found[0].ExecutablePath).Equals($expected,[StringComparison]::OrdinalIgnoreCase)) {
        $answer[$entry.key]='permanent-process-observed'
      } else { $answer[$entry.key]='unexpected-executable-path' }
    }
  } catch { }
  return $answer
}

function Update-WebeeBlocksStartupClock {
  param($Journal, [string]$NativeText)
  foreach ($match in [regex]::Matches($NativeText,'(?m)\bGP_ROUTE_STARTUP_CLOCK_V1 sample=([0-2]) time_ms=(0|[1-9][0-9]{0,9})\s*$')) {
    $sequence = [int]$match.Groups[1].Value
    $ms = [long]$match.Groups[2].Value
    if (($ms % 8) -ne 0) { $Journal.ClockInvalid=$true; continue }
    if ($Journal.ClockSamples.ContainsKey($sequence)) {
      if ($Journal.ClockSamples[$sequence] -ne $ms) { $Journal.ClockInvalid=$true }
      continue
    }
    $Journal.ClockSamples[$sequence]=$ms
  }
  $samples=$Journal.ClockSamples
  if (($samples.ContainsKey(0) -and $samples.ContainsKey(1) -and $samples[1] -le $samples[0]) -or
      ($samples.ContainsKey(1) -and $samples.ContainsKey(2) -and $samples[2] -le $samples[1]) -or
      ($samples.ContainsKey(0) -and $samples.ContainsKey(2) -and ($samples[2]-$samples[0]) -lt 1000)) {
    $Journal.ClockInvalid=$true
  }
}

function Get-WebeeBlocksStartupProgress {
  param($Journal, [bool]$LogAvailable, [string]$Phase)
  if ($Journal.ClockInvalid) { return 'clock-observation-invalid' }
  $samples=$Journal.ClockSamples
  if ($samples.ContainsKey(0) -and $samples.ContainsKey(1)) { return 'native-clock-progress-observed' }
  if ($LogAvailable -and $samples.ContainsKey(0) -and $Phase -eq 'startup-observation') {
    return 'baseline-observed-no-completed-progress-sample'
  }
  if ($Journal.TimingSeen) { return 'initialization-marker-reached' }
  return 'not-established'
}

function Save-WebeeBlocksStartupObservation {
  param($Journal, [System.Diagnostics.Process]$Process, [string]$Phase)
  if ($null -eq $Journal) { return }
  # Only bounded, whitelisted categories persist. Do not retain raw controller
  # messages, arguments, file names, browser profile paths or pupil content.
  $native = ''
  $logAvailable = (Test-Path -LiteralPath $Journal.Stdout -PathType Leaf) -and (Test-Path -LiteralPath $Journal.Stderr -PathType Leaf)
  try {
    $native = (Read-WebeeBlocksStartupTail $Journal.Stdout) + [Environment]::NewLine +
              (Read-WebeeBlocksStartupTail $Journal.Stderr)
  } catch { $logAvailable = $false }
  $Journal.ReadySeen = $Journal.ReadySeen -or ($native -match '(?m)\bWEBEEBLOCKS_RUNTIME_V2 READY\s*$')
  $Journal.TimingSeen = $Journal.TimingSeen -or ($native -match '(?m)\bGP_ROUTE_CONTROL_TIMING physics_ms=8\b')
  Update-WebeeBlocksStartupClock -Journal $Journal -NativeText $native
  $census = Get-WebeeBlocksControllerCensus -Process $Process
  $flight = Get-WebeeBlocksStartupClassification $native 'grand_prix_route_flight' $census.flight
  $evaluator = Get-WebeeBlocksStartupClassification $native 'grand_prix_route_evaluator' $census.evaluator
  if ($flight -eq 'not-observed' -and $Journal.FlightSeen) { $flight='previously-observed-now-absent' }
  if ($evaluator -eq 'not-observed' -and $Journal.EvaluatorSeen) { $evaluator='previously-observed-now-absent' }
  $Journal.FlightSeen = $Journal.FlightSeen -or ($census.flight -eq 'permanent-process-observed')
  $Journal.EvaluatorSeen = $Journal.EvaluatorSeen -or ($census.evaluator -eq 'permanent-process-observed')
  $Journal.Samples += [PSCustomObject]@{
    utc=[DateTime]::UtcNow.ToString('o'); phase=$Phase
    flight=$flight; evaluator=$evaluator
    native_log_readable=$logAvailable; native_ready_observed=$Journal.ReadySeen
    startup_timing_marker_observed=$Journal.TimingSeen
    simulation_progress= (Get-WebeeBlocksStartupProgress $Journal $logAvailable $Phase)
    native_startup_clock_ms=@($Journal.ClockSamples.GetEnumerator() | Sort-Object Name | ForEach-Object {
      [PSCustomObject]@{sample=[int]$_.Key; time_ms=[long]$_.Value}
    })
    browser_ready='not-observed-by-launcher'
  }
  $record = [PSCustomObject]@{source_sha=$Journal.Source; course_index=$Journal.Index; fps=$Journal.Fps;
    samples=$Journal.Samples}
  [IO.File]::WriteAllText($Journal.Path, ($record | ConvertTo-Json -Depth 5), [Text.UTF8Encoding]::new($false))
  if ($Phase -eq 'startup-observation' -and -not $Journal.ReadySeen) {
    Write-Host "READY natif non observe : pilote=$flight ; evaluateur=$evaluator. Cause du refus non etablie. Consultez le journal local."
  }
}

function Write-WebeeBlocksStartupObservation {
  param($Journal, [System.Diagnostics.Process]$Process, [string]$Phase)
  # A failed diagnostic is not a failed flight or reason to stop the asset
  # server while an already-open Robot Window is using it.
  try { Save-WebeeBlocksStartupObservation $Journal $Process $Phase }
  catch { Write-Warning 'Journal de demarrage indisponible : aucune conclusion technique.' }
}

function Test-WebeeBlocksStartupClassification {
  $cases = @(
    @('WARNING: grand_prix_route_flight: failed to start: executable','not-observed','failed-to-start'),
    @("WARNING: 'grand_prix_route_flight' controller crashed.",'not-observed','crashed'),
    @("INFO: 'grand_prix_route_flight' controller exited successfully.",'engine-exited','exited-successfully'),
    @("WARNING: 'grand_prix_route_flight' controller exited with status: 1.",'not-observed','exited-with-status'),
    @('WARNING: grand_prix_route_flight controller directory has not been found','not-observed','lookup-failed'),
    @('WARNING: grand_prix_route_flight: Could not find the controller directory.','not-observed','lookup-failed'),
    @('WARNING: Crazyflie "Crazyflie WebeeBlocks": The controller directory has not been found, searched the following locations:','not-observed','not-observed'),
    @('WARNING: grand_prix_route_evaluator: failed to start: python','not-observed','not-observed'),
    @('','observation-unavailable','observation-unavailable'),
    @('WEBEEBLOCKS_RUNTIME_V2 READY','permanent-process-observed','permanent-process-observed'))
  foreach ($case in $cases) {
    $actual = Get-WebeeBlocksStartupClassification $case[0] 'grand_prix_route_flight' $case[1]
    if ($actual -cne $case[2]) { throw "Startup classification regression: $actual" }
  }
  $clock=[PSCustomObject]@{ClockSamples=@{}; ClockInvalid=$false; TimingSeen=$false}
  if ((Get-WebeeBlocksStartupProgress $clock $false 'startup-observation') -cne 'not-established') { throw 'Clock unavailable must remain unknown.' }
  Update-WebeeBlocksStartupClock $clock 'GP_ROUTE_STARTUP_CLOCK_V1 sample=0 time_ms=0'
  if ((Get-WebeeBlocksStartupProgress $clock $true 'startup-observation') -cne 'baseline-observed-no-completed-progress-sample') { throw 'Missing progress diagnostic changed.' }
  if ((Get-WebeeBlocksStartupProgress $clock $false 'startup-observation') -cne 'not-established') { throw 'Unreadable native log must not prove no progress.' }
  Update-WebeeBlocksStartupClock $clock "GP_ROUTE_STARTUP_CLOCK_V1 sample=0 time_ms=0`nGP_ROUTE_STARTUP_CLOCK_V1 sample=1 time_ms=8"
  if ((Get-WebeeBlocksStartupProgress $clock $true 'startup-observation') -cne 'native-clock-progress-observed') { throw 'Positive native clock evidence missing.' }
  Update-WebeeBlocksStartupClock $clock 'GP_ROUTE_STARTUP_CLOCK_V1 sample=1 time_ms=16'
  if ((Get-WebeeBlocksStartupProgress $clock $true 'startup-observation') -cne 'clock-observation-invalid') { throw 'Contradictory clock evidence accepted.' }
}
