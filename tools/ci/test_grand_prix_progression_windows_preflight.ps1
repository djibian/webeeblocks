# Windows CI only. Execute the exact public native launcher, not a PS product
# script. The isolated Restricted child is a witness, not a production policy change.
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$Package,
  [Parameter(Mandatory=$true)][string]$WebotsHome,
  [Parameter(Mandatory=$true)][string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = (Resolve-Path -LiteralPath $Package).Path
$webotsRoot = (Resolve-Path -LiteralPath $WebotsHome).Path
$exe = Join-Path $root 'Lancer-Progression.exe'
$ps51 = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
if (Test-Path -LiteralPath $OutputDirectory) { throw 'Use a fresh preflight evidence directory' }
$out = (New-Item -ItemType Directory -Path $OutputDirectory).FullName
$marker = 'GP_ROUTE_WINDOWS_LAUNCHER_SESSION_STAGED_OK'
$version = & $ps51 -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'
if ($LASTEXITCODE -ne 0 -or "$version" -cnotmatch '^5\.1\.') { throw 'Windows PowerShell 5.1 fixture required' }
$version | Set-Content -LiteralPath (Join-Path $out 'powershell-version.txt') -Encoding UTF8
Copy-Item -LiteralPath (Join-Path $root 'SOURCE_SHA') -Destination $out
$manifest = Get-FileHash -LiteralPath (Join-Path $root 'MANIFEST.sha256') -Algorithm SHA256
$sessionBase = Join-Path $env:LOCALAPPDATA 'WebeeBlocks\Sessions-R2025a'
function Get-InstallInventory {
  @(Get-ChildItem -LiteralPath $root -File -Recurse -Force | Sort-Object FullName | ForEach-Object {
    $_.FullName.Substring($root.Length) + ' ' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
  })
}
$before = Get-InstallInventory
$initialSessions = @(if (Test-Path -LiteralPath $sessionBase) {
  Get-ChildItem -LiteralPath $sessionBase -Force -Filter '._gp_route_session_*' | Select-Object -ExpandProperty FullName
})
function Invoke-Case {
  param([string]$Name,[string]$Executable,[string[]]$Arguments,[string]$Refusal='')
  $savedPreference = $ErrorActionPreference
  try {
    $ErrorActionPreference = 'Continue'
    $log = (& $Executable @Arguments 2>&1 | Out-String)
    $code = $LASTEXITCODE
  } finally { $ErrorActionPreference = $savedPreference }
  $log | Set-Content -LiteralPath (Join-Path $out "$Name.log") -Encoding UTF8
  # The explicit socket-reset counterexample is normal traffic. A raw
  # traceback here is a launcher regression, not a pupil/flight failure.
  if ($log -match 'Exception occurred during processing of request|Traceback \(most recent call last\)') {
    throw "Unexpected launcher traceback in $Name"
  }
  if ($Refusal) {
    if ($code -eq 0 -or $log -match $marker -or $log -notmatch $Refusal) {
      throw "Expected exact refusal in $Name (exit=$code)"
    }
  } elseif ($code -ne 0 -or ([regex]::Matches($log,$marker)).Count -ne 1) {
    throw "Missing successful session staging in $Name (exit=$code)"
  }
  if (@(Get-ChildItem -LiteralPath $root -Force -Filter '._gp_route_session_*').Count -ne 0) {
    throw "Native session staging leaked after $Name"
  }
  $currentSessions = @(if (Test-Path -LiteralPath $sessionBase) {
    Get-ChildItem -LiteralPath $sessionBase -Force -Filter '._gp_route_session_*' | Select-Object -ExpandProperty FullName
  })
  if (@($currentSessions | Where-Object { $_ -notin $initialSessions }).Count -ne 0) {
    throw "Local session staging leaked after $Name"
  }
  Write-Host "GP_PROGRESSION_PREFLIGHT_PASS $Name exit=$code"
}
$counts = @(1,1,1,3,5,5,7,12)
$tested = 0
for ($a=1; $a -le 8; $a++) {
  for ($v=1; $v -le $counts[$a-1]; $v++) {
    Invoke-Case -Name "A$a-V$v" -Executable $exe -Arguments @('-Activite',"$a",'-Variante',"$v",'-WebotsHome',$webotsRoot,'-ValidateOnly')
    $tested++
  }
}
if ($tested -ne 35) { throw 'Incomplete preflight matrix' }

# Restricted is set solely on the disposable child process. Require the actual
# effective policy, not the requested flag. Neither product nor host policy is
# changed. The only invocation of PS here is CI's observation fixture itself.
$oldFixture = @($env:WBB_TEST_EXE,$env:WBB_TEST_HOME,$env:WBB_TEST_A,$env:WBB_TEST_V)
try {
  $env:WBB_TEST_EXE = $exe
  $env:WBB_TEST_HOME = $webotsRoot
  foreach ($pair in @(@(1,1),@(8,12))) {
    $env:WBB_TEST_A = "$($pair[0])"
    $env:WBB_TEST_V = "$($pair[1])"
    $command = @'
if ((Get-ExecutionPolicy) -ne 'Restricted') { throw 'Effective Restricted fixture unavailable' }
Write-Host 'GP_EFFECTIVE_POLICY_RESTRICTED'
& $env:WBB_TEST_EXE -Activite $env:WBB_TEST_A -Variante $env:WBB_TEST_V -WebotsHome $env:WBB_TEST_HOME -ValidateOnly
exit $LASTEXITCODE
'@
    $name = "Restricted-A$($pair[0])-V$($pair[1])"
    Invoke-Case -Name $name -Executable $ps51 -Arguments @('-NoProfile','-ExecutionPolicy','Restricted','-Command',$command)
    $log = Get-Content -LiteralPath (Join-Path $out "$name.log") -Raw
    if ($log -notmatch 'GP_EFFECTIVE_POLICY_RESTRICTED') { throw 'No effective Restricted witness' }
  }
} finally {
  $env:WBB_TEST_EXE=$oldFixture[0]
  $env:WBB_TEST_HOME=$oldFixture[1]
  $env:WBB_TEST_A=$oldFixture[2]
  $env:WBB_TEST_V=$oldFixture[3]
}
foreach ($pair in @(@(1,2),@(8,13))) {
  Invoke-Case -Name "REFUSE-A$($pair[0])-V$($pair[1])" -Executable $exe -Arguments @('-Activite',"$($pair[0])",'-Variante',"$($pair[1])",'-WebotsHome',$webotsRoot,'-ValidateOnly') -Refusal 'indisponible'
}
Invoke-Case -Name 'REFUSE-mismatched-activity-index' -Executable $exe -Arguments @('-Activite','8','-Variante','1','--index','0','-WebotsHome',$webotsRoot,'-ValidateOnly') -Refusal 'Association activit.*parcours incoh'
$oldExtra = $env:WEBOTS_EXTRA_PROJECT_PATH
try {
  $env:WEBOTS_EXTRA_PROJECT_PATH = Join-Path $out 'competing project'
  Invoke-Case -Name 'REFUSE-competing-project' -Executable $exe -Arguments @('-Activite','1','-Variante','1','-WebotsHome',$webotsRoot,'-ValidateOnly') -Refusal 'Projet supplementaire Webots concurrent'
} finally { $env:WEBOTS_EXTRA_PROJECT_PATH = $oldExtra }
foreach ($fps in @(1,60)) {
  Invoke-Case -Name "FPS-$fps" -Executable $exe -Arguments @('-Activite','1','-Variante','1','--fps',"$fps",'-WebotsHome',$webotsRoot,'-ValidateOnly')
}
foreach ($fps in @(0,61)) {
  Invoke-Case -Name "REFUSE-FPS-$fps" -Executable $exe -Arguments @('-Activite','1','-Variante','1','--fps',"$fps",'-WebotsHome',$webotsRoot,'-ValidateOnly') -Refusal 'FPS de session hors plage'
}
# Run behavioral unit counterexamples using the exact embedded runtime and the
# reviewable source; this is not a GUI/READY witness.
$test = Join-Path $PSScriptRoot 'test_progression_native_launcher.py'
& (Join-Path $root 'runtime\python\webeeblocks-gp-python.exe') -I -B -X utf8 $test
if ($LASTEXITCODE -ne 0) { throw 'Native launcher behavior tests failed' }
$after = Get-InstallInventory
if (@(Compare-Object -ReferenceObject $before -DifferenceObject $after).Count -ne 0) {
  throw 'Installation file inventory changed during launch preflights'
}
if ((Get-FileHash -LiteralPath (Join-Path $root 'MANIFEST.sha256') -Algorithm SHA256).Hash -cne $manifest.Hash) {
  throw 'Package manifest changed during launch preflights'
}
@{source_sha=(Get-Content -LiteralPath (Join-Path $root 'SOURCE_SHA') -Raw).Trim(); preflights=$tested; restricted_native=2; refusals=6; fps_extremes=2; powershell_fixture=$version; gui='UNPROVEN'} |
  ConvertTo-Json | Set-Content -LiteralPath (Join-Path $out 'result.json') -Encoding UTF8
Write-Host 'GP_PROGRESSION_WINDOWS_PREFLIGHT_PASS 35/35 RESTRICTED_NATIVE=2 REFUSALS=6 FPS=2'
exit 0
