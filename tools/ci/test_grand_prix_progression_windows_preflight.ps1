# Exercise the packaged selector, real PS5.1 session staging, refusals and cleanup.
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
$ps51 = Join-Path $env:WINDIR 'System32\WindowsPowerShell\v1.0\powershell.exe'
$front = Join-Path $root 'Lancer-Progression.ps1'
$cmd = Join-Path $root 'Lancer-Progression.cmd'
$launch = Join-Path $root 'Launch-WebeeBlocks.ps1'
if (Test-Path -LiteralPath $OutputDirectory) { throw 'Use a fresh preflight evidence directory' }
$out = (New-Item -ItemType Directory -Path $OutputDirectory).FullName
$marker = 'GP_ROUTE_WINDOWS_LAUNCHER_SESSION_STAGED_OK'
$version = & $ps51 -NoProfile -Command '$PSVersionTable.PSVersion.ToString()'
if ($LASTEXITCODE -ne 0 -or "$version" -cnotmatch '^5\.1\.') {
  throw 'Windows PowerShell 5.1 required'
}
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
  param([string]$Name,[string]$Exe,[string[]]$Arguments,[string]$Refusal='')
  $savedPreference = $ErrorActionPreference
  try {
    # Capture the actual child's status, including intended negative exits.
    $ErrorActionPreference = 'Continue'
    $log = (& $Exe @Arguments 2>&1 | Out-String)
    $code = $LASTEXITCODE
  } finally { $ErrorActionPreference = $savedPreference }
  $log | Set-Content -LiteralPath (Join-Path $out "$Name.log") -Encoding UTF8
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
$old = @($env:WEBEEBLOCKS_GP_INDEX,$env:WEBEEBLOCKS_GP_ACTIVITY,$env:WEBEEBLOCKS_GP_FPS)
try {
  $counts = @(1,1,1,3,5,5,7,12)
  $tested = 0
  for ($a=1; $a -le 8; $a++) {
    for ($v=1; $v -le $counts[$a-1]; $v++) {
      Invoke-Case -Name "A$a-V$v" -Exe $ps51 -Arguments @('-NoProfile','-ExecutionPolicy','Bypass','-File',$front,'-Activite',"$a",'-Variante',"$v",'-WebotsHome',$webotsRoot,'-ValidateOnly')
      $tested++
    }
  }
  if ($tested -ne 35) { throw 'Incomplete preflight matrix' }
  # Verify the same public .cmd entry point from a directory with spaces.
  foreach ($pair in @(@(1,1),@(8,12))) {
    Invoke-Case -Name "CMD-A$($pair[0])-V$($pair[1])" -Exe $cmd -Arguments @('-Activite',"$($pair[0])",'-Variante',"$($pair[1])",'-WebotsHome',$webotsRoot,'-ValidateOnly')
  }
  # Real public launch path (not -ValidateOnly): use the single packaged chooser,
  # replacing only the final Webots entry point in a disposable copy.
  # Fake browser binaries are sufficient; no browser or Webots is started.
  $harness = (New-Item -ItemType Directory -Path (Join-Path $out 'Chrome launch with spaces')).FullName
  foreach ($file in @('Lancer-Progression.cmd','Lancer-Progression.ps1')) {
    Copy-Item -LiteralPath (Join-Path $root $file) -Destination $harness
  }
  Set-Content -LiteralPath (Join-Path $harness 'Launch-WebeeBlocks.ps1') -Encoding UTF8 -Value @'
param([string]$WebotsHome = $env:WEBOTS_HOME)
@{browser=$env:WEBEEBLOCKS_BROWSER; executable=$env:WEBEEBLOCKS_BROWSER_EXE; profile=$env:WEBEEBLOCKS_CHROME_PROFILE;
  activity=$env:WEBEEBLOCKS_GP_ACTIVITY; index=$env:WEBEEBLOCKS_GP_INDEX;
  fps=$env:WEBEEBLOCKS_GP_FPS; webots=$WebotsHome} |
  ConvertTo-Json | Set-Content -LiteralPath (Join-Path $PSScriptRoot 'handoff.json') -Encoding UTF8
exit 0
'@
  $savedChrome = @($env:LOCALAPPDATA,$env:WEBEEBLOCKS_BROWSER_EXE,$env:WEBEEBLOCKS_CHROME_PROFILE,$env:WEBOTS_HOME,$env:WEBEEBLOCKS_BROWSER,$env:WEBEEBLOCKS_CHROME_POLICY_PRESENT)
  try {
    $env:LOCALAPPDATA = Join-Path $harness 'Local AppData'
    $env:WEBEEBLOCKS_BROWSER_EXE = $null
    $env:WEBEEBLOCKS_CHROME_PROFILE = $null
    $env:WEBOTS_HOME = $null
    $fakeChrome = Join-Path $env:LOCALAPPDATA 'Google\Chrome\Application\chrome.exe'
    New-Item -ItemType Directory -Path (Split-Path -Parent $fakeChrome) -Force | Out-Null
    New-Item -ItemType File -Path $fakeChrome | Out-Null
    $fakeFirefox = Join-Path $env:LOCALAPPDATA 'Mozilla Firefox\firefox.exe'
    New-Item -ItemType Directory -Path (Split-Path -Parent $fakeFirefox) -Force | Out-Null
    New-Item -ItemType File -Path $fakeFirefox | Out-Null
    $expectedProfile = Join-Path $env:LOCALAPPDATA 'WebeeBlocks\Chrome-R2025a'
    foreach ($browser in @('Chrome','Firefox')) {
    foreach ($case in @(@(1,1,0),@(8,12,34))) {
      $handoff = Join-Path $harness 'handoff.json'
      if (Test-Path -LiteralPath $handoff) { Remove-Item -LiteralPath $handoff }
      $chooser = Join-Path $harness 'Lancer-Progression.cmd'
      & $chooser -Activite "$($case[0])" -Variante "$($case[1])" -WebotsHome $webotsRoot -Navigateur $browser
      if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $handoff)) {
        throw 'Public progression launch did not reach the final launcher'
      }
      $observed = Get-Content -LiteralPath $handoff -Raw | ConvertFrom-Json
      if ($observed.browser -ne $browser -or [string]::IsNullOrWhiteSpace($observed.executable) -or
          -not (Test-Path -LiteralPath $observed.executable -PathType Leaf) -or
          ($browser -eq 'Chrome' -and ($observed.profile -ne $expectedProfile -or
          -not (Test-Path -LiteralPath $expectedProfile -PathType Container))) -or
          ($browser -eq 'Firefox' -and -not [string]::IsNullOrWhiteSpace($observed.profile)) -or
          $observed.activity -ne "$($case[0])" -or $observed.index -ne "$($case[2])" -or
          $observed.fps -ne '20' -or $observed.webots -ne $webotsRoot) {
        throw 'Progression launch lost browser bootstrap or exact selection'
      }
      if (@(Get-ChildItem -LiteralPath $expectedProfile -Force -Filter '.webeeblocks-write-*.tmp').Count -ne 0) {
        throw 'Chrome profile write probe leaked'
      }
      Copy-Item -LiteralPath $handoff -Destination (Join-Path $out "$browser-handoff-A$($case[0]).json")
    }
    }
    Write-Host 'GP_PROGRESSION_BROWSER_BOOTSTRAP_PASS Chrome/Firefox A1/A8 (stub, not GUI)'
  } finally {
    $env:LOCALAPPDATA = $savedChrome[0]
    $env:WEBEEBLOCKS_BROWSER_EXE = $savedChrome[1]
    $env:WEBEEBLOCKS_CHROME_PROFILE = $savedChrome[2]
    $env:WEBOTS_HOME = $savedChrome[3]
    $env:WEBEEBLOCKS_BROWSER = $savedChrome[4]
    $env:WEBEEBLOCKS_CHROME_POLICY_PRESENT = $savedChrome[5]
  }
  foreach ($pair in @(@(1,2),@(8,13))) {
    Invoke-Case -Name "REFUSE-A$($pair[0])-V$($pair[1])" -Exe $ps51 -Arguments @('-NoProfile','-ExecutionPolicy','Bypass','-File',$front,'-Activite',"$($pair[0])",'-Variante',"$($pair[1])",'-WebotsHome',$webotsRoot,'-ValidateOnly') -Refusal 'indisponible'
  }
  $env:WEBEEBLOCKS_GP_INDEX='0'
  $env:WEBEEBLOCKS_GP_ACTIVITY='8'
  $env:WEBEEBLOCKS_GP_FPS='20'
  Invoke-Case -Name 'REFUSE-mismatched-activity-index' -Exe $ps51 -Arguments @('-NoProfile','-ExecutionPolicy','Bypass','-File',$launch,'-WebotsHome',$webotsRoot,'-ValidateOnly') -Refusal 'Association activit.*parcours incoh'
  $oldExtra = $env:WEBOTS_EXTRA_PROJECT_PATH
  try {
    $env:WEBOTS_EXTRA_PROJECT_PATH = Join-Path $out 'competing project'
    Invoke-Case -Name 'REFUSE-competing-project' -Exe $ps51 -Arguments @('-NoProfile','-ExecutionPolicy','Bypass','-File',$front,'-Activite','1','-Variante','1','-WebotsHome',$webotsRoot,'-ValidateOnly') -Refusal 'Projet supplementaire Webots concurrent'
  } finally { $env:WEBOTS_EXTRA_PROJECT_PATH = $oldExtra }
  $after = Get-InstallInventory
  if (@(Compare-Object -ReferenceObject $before -DifferenceObject $after).Count -ne 0) {
    throw 'Installation file inventory changed during launch preflights'
  }
  if ((Get-FileHash -LiteralPath (Join-Path $root 'MANIFEST.sha256') -Algorithm SHA256).Hash -cne $manifest.Hash) {
    throw 'Package manifest changed during launch preflights'
  }
  @{source_sha=(Get-Content -LiteralPath (Join-Path $root 'SOURCE_SHA') -Raw).Trim(); preflights=$tested; cmd=2; refusals=4; powershell=$version; gui='UNPROVEN'} |
    ConvertTo-Json | Set-Content -LiteralPath (Join-Path $out 'result.json') -Encoding UTF8
  Write-Host 'GP_PROGRESSION_WINDOWS_PREFLIGHT_PASS 35/35 CMD=2 REFUSALS=4'
} finally {
  $env:WEBEEBLOCKS_GP_INDEX=$old[0]
  $env:WEBEEBLOCKS_GP_ACTIVITY=$old[1]
  $env:WEBEEBLOCKS_GP_FPS=$old[2]
}

# The final negative child exited nonzero by design; the harness succeeded.
exit 0
