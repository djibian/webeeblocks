"""Assemble an *experimental* Windows variable Grand Prix from reviewed closures.

The teacher's scene, flight source, native oracles and R2025a PROTOs are not
modified. The U delivery is an input *dependency*, never variable-course proof.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.grand_prix.package_windows_u import verified_files, digest, replace_once
from tools.grand_prix.course_active_world_v2 import active_course_world, free_flight_world
from tools.grand_prix.free_flight import FREE_FLIGHT_IDENTIFIER
from tools.grand_prix.route_courses_v2 import reference_course

# #970 was squash-merged: this *integrated commit* is the main ancestor,
# unlike the private Ready/Draft branch SHA. The evaluator implementation
# and native entrypoint blobs matched the reviewed PR HEAD at integration.
# Preserve the source-level classroom-static-v1 guard below as a second gate.
PR970_SHA = "efd20edc4b35dd7e23aa2d2486f438f0667bf8d6"
NAME = "WebeeBlocks-Grand-Prix-Variable-Windows-R2025a"
DEFAULT_FPS = 20
FPS_MIN = 1
FPS_MAX = 60
FPS = (DEFAULT_FPS,)  # only pre-attested base worlds; FPS variants are isolated at launch
WEBOTS_SOURCE_SHA = "c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b"


# Native evaluator entry point plus its transitive Python dependencies.
# Includes lazy progression admission and the optional step-wall diagnostic.
EVALUATOR_MODULES = (
    "a7_retreat", "classroom_context", "corridor_sweep_v2", "course_footprint_v2",
    "evaluator_live_data_v2", "evaluator_native_contacts_v2",
    "evaluator_native_kinematics_v2", "evaluator_observation_v2",
    "evaluator_publisher_v2", "evaluator_scene_identity_v2", "free_flight",
    "native_collider_contract_v2", "native_field_lookup_v2",
    "native_scene_snapshot_v2", "native_sfbbool_v2", "oracle_attempt_v2",
    "oracle_course_progress_v2", "oracle_free_flight", "oracle_gate_progress_v2", "oracle_leg_cursor_v2",
    "oracle_low_v2", "oracle_terminal_dwell_v2", "oracle_u", "progression_courses",
    "route_courses_v2", "route_evaluator_wire_v2", "route_flight_observation_v2",
    "route_open_h_v2", "route_solid_v2", "route_terminal_v2", "route_v2",
    "simulation_time", "step_wall_probe",
)


def exact_sha():
    sha = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                  text=True).strip()
    if re.fullmatch(r"[0-9a-f]{40}", sha) is None:
        raise ValueError("Exact source SHA required")
    subprocess.run(["git", "-C", str(ROOT), "merge-base", "--is-ancestor",
                    PR970_SHA, sha], check=True)
    source = (ROOT / "tools/grand_prix/evaluator_publisher_v2.py").read_text(encoding="utf-8")
    if (source.count("SCENE_POLICY_CLASSROOM_STATIC = 'classroom-static-v1'") != 1 or
            "scene_policy=\'classroom-static-v1\'" not in source):
        raise ValueError("Exact #970 classroom-static-v1 admission entry missing")
    return sha


def copy_controller(output, classroom=None):
    binary = ROOT / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe"
    if not binary.is_file() or not binary.stat().st_size:
        raise ValueError("The real native route Windows pilot must be compiled first")
    target = output / "controllers/grand_prix_route_flight"
    target.mkdir(parents=True)
    shutil.copyfile(binary, target / binary.name)
    if classroom is not None:
        ini = classroom / "controllers/crazyflie_runtime_v2/runtime.ini"
        if "WEBOTS_LIBRARY_PATH" not in ini.read_text(encoding="utf-8"):
            raise ValueError("Classroom DLL runtime contract missing")
        shutil.copyfile(ini, target / "runtime.ini")
    else:
        # Exact Windows DLL/plugin paths, independently exercised by P2.
        (target / "runtime.ini").write_bytes(
            b"[environment variables with paths]\r\n"
            b"WEBOTS_LIBRARY_PATH = $(WEBOTS_HOME)/lib/controller:$(WEBOTS_HOME)/msys64/mingw64/bin\r\n"
            b"QT_PLUGIN_PATH = $(WEBOTS_HOME)/msys64/mingw64/share/qt6/plugins\n")


def pinned_python_payload(support):
    """Read the pinned raw CPython archive, not an intermediate product.

    The reusable CI's historical --python-support argument names the old U
    evaluator directory. Its builder stores the original archive beside that
    directory. Resolve this exact legacy spelling without reading that tree.
    New callers pass the archive itself.
    """
    lock = json.loads((ROOT / "packaging/windows/grand_prix_python_lock.json").read_text(encoding="utf-8"))
    archive = Path(support)
    if archive.name == "WebeeBlocks-Grand-Prix-Evaluator-Windows-R2025a":
        archive = archive.parent / lock["filename"]
    raw = archive.read_bytes()
    if len(raw) != lock["size"] or hashlib.sha256(raw).hexdigest() != lock["sha256"]:
        raise ValueError("Pinned embedded Python archive checksum/size mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        names = zf.namelist()
        if (len(set(names)) != len(names) or
                any(not re.fullmatch(r"[A-Za-z0-9_.-]+", n) or n in (".", "..") for n in names) or
                len({n.lower() for n in names}) != len(names) or
                "python.exe" not in names or "python312._pth" not in names or
                "webeeblocks-gp-python.exe" in names):
            raise ValueError("Unexpected embedded Python archive inventory")
        payload = {name: zf.read(name) for name in names}
    payload["webeeblocks-gp-python.exe"] = payload.pop("python.exe")
    payload["python312._pth"] = b"python312.zip\n.\n"
    return payload, lock["sha256"]


def copy_evaluator(output):
    # Runtime is staged separately; the route evaluator uses only its own
    # reviewed source closure, not historical U evaluator code.
    target = output / "runtime/python"
    if not (target / "webeeblocks-gp-python.exe").is_file():
        raise ValueError("Embedded Python executable missing")
    if (target / "python312._pth").read_text() != "python312.zip\n.\n":
        raise ValueError("Embedded Python isolation changed")
    controller = output / "controllers/grand_prix_route_evaluator"
    controller.mkdir(parents=True)
    shutil.copyfile(
        ROOT / "controllers/grand_prix_route_evaluator/grand_prix_route_evaluator.py",
        controller / "evaluator_impl.py")
    shutil.copyfile(ROOT / "packaging/windows/grand_prix_route_evaluator_bootstrap.py",
                    controller / "grand_prix_route_evaluator.py")
    (controller / "runtime.ini").write_text(
        "[python]\nCOMMAND = $(WEBEEBLOCKS_GP_PYTHON_DIR)/webeeblocks-gp-python.exe\nOPTIONS = -I\n",
        encoding="utf-8")
    # The shipped evaluator is the *exact* reviewable source on this SHA,
    # not a generated fork. Restrict the embedded directory to this read-only
    # project-namespace closure; source is small and supports audit/debug.
    gp_src = ROOT / "tools/grand_prix"
    gp_dst = output / "tools/grand_prix"
    gp_dst.mkdir(parents=True)
    for module in EVALUATOR_MODULES:
        name = f"{module}.py"
        shutil.copyfile(gp_src / name, gp_dst / name)
    shutil.copyfile(ROOT / "packaging/windows/grand_prix_python_lock.json",
                    output / "PYTHON-SOURCE.json")


def pinned_webots_source(webots_source):
    source = Path(webots_source).resolve(strict=True)
    actual = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if actual != WEBOTS_SOURCE_SHA:
        raise ValueError("Webots PROTO source is not the pinned R2025a commit")
    return source


def stage_native_webots_protos(output, classroom, source):
    """Ship pinned R2025a PROTO + asset closure; do not rewrite physics."""
    protos = output / "protos"
    if not (protos / "Crazyflie.proto").is_file():
        raise ValueError("Verified local Crazyflie native PROTO missing")
    sources = {
        "TexturedBackground.proto":
            "objects/backgrounds/protos/TexturedBackground.proto",
        "TexturedBackgroundLight.proto":
            "objects/backgrounds/protos/TexturedBackgroundLight.proto",
        "Floor.proto": "objects/floors/protos/Floor.proto",
        "Parquetry.proto": "appearances/protos/Parquetry.proto",
    }
    for name, subpath in sources.items():
        path = source / "projects" / subpath
        content = path.read_text(encoding="utf-8")
        if not content.startswith("#VRML_SIM R2025a utf8"):
            raise ValueError("Mismatched official R2025a PROTO: " + name)
        if name == "Floor.proto":
            old = 'EXTERNPROTO "webots://projects/appearances/protos/Parquetry.proto"'
            if content.count(old) != 1:
                raise ValueError("Floor default appearance closure changed")
            content = content.replace(old, 'EXTERNPROTO "Parquetry.proto"')
        elif name == "TexturedBackground.proto":
            old = "'webots://projects/default/worlds/textures/cubic'"
            if content.count(old) != 1:
                raise ValueError("Official background skybox resource changed")
            content = content.replace(old, "'textures/cubic'")
        (protos / name).write_text(content, encoding="utf-8")
    parquetry = protos / "textures/parquetry"
    parquetry.mkdir(parents=True)
    for kind in ("base_color", "roughness", "normal", "occlusion"):
        file = f"chequered_parquetry_{kind}.jpg"
        textures = (classroom / "worlds/textures/parquetry" if classroom is not None
                    else source / "projects/appearances/protos/textures/parquetry")
        shutil.copyfile(textures / file, parquetry / file)
    cubic = protos / "textures/cubic"
    cubic.mkdir(parents=True)
    for direction in ("back", "bottom", "front", "left", "right", "top"):
        for extension in ("jpg", "hdr"):
            file = f"mountains_{direction}.{extension}"
            shutil.copyfile(
                source / "projects/default/worlds/textures/cubic" / file,
                cubic / file)


def configure_windows_route_fps(scene, fps):
    """Compose only native viewport FPS for the Windows 1..60 slider trial.

    The shared Linux/historical composer and all 8-ms physics stay unchanged.
    """
    if type(fps) is not int or fps < FPS_MIN or fps > FPS_MAX:
        raise ValueError("Unsupported experimental Windows Grand Prix FPS")
    anchor = ("DEF WEBEEBLOCKS_DEDICATED_RUNTIME_WORLD WorldInfo { "
              "basicTimeStep 8 randomSeed 1 ")
    if (scene.count(anchor) != 1 or scene.count("WorldInfo {") != 1 or
            " FPS " in scene.split("}", 1)[0]):
        raise RuntimeError("Unexpected native WorldInfo; refusing FPS composition")
    return scene.replace(anchor, anchor + f"FPS {fps} ", 1)


def windows_course_world(course, fps):
    return windows_context_world(active_course_world(course), course.identifier, fps)

def windows_free_flight_world(fps):
    return windows_context_world(free_flight_world(), FREE_FLIGHT_IDENTIFIER, fps)

def windows_context_world(source, identifier, fps):
    scene = configure_windows_route_fps(source, fps)
    # Keep every original PROTO node and its geometry. Only bind imports to
    # pinned, verified local R2025a copies, instead of absent installer projects.
    external = {
        "Crazyflie": "robots/bitcraze/crazyflie/protos",
        "TexturedBackground": "objects/backgrounds/protos",
        "TexturedBackgroundLight": "objects/backgrounds/protos",
        "Floor": "objects/floors/protos",
    }
    for name, location in external.items():
        old = f'EXTERNPROTO "webots://projects/{location}/{name}.proto"'
        new = f'EXTERNPROTO "../protos/{name}.proto"'
        if scene.count(old) != 1:
            raise ValueError("Canonical native Webots PROTO reference changed: " + name)
        scene = scene.replace(old, new)
    if (scene.count('controller "grand_prix_route_flight"') != 1 or
            scene.count('controller "grand_prix_route_evaluator"') != 1 or
            scene.count('window "grand_prix_route_v2"') != 1 or
            scene.count('controllerArgs [ "' + identifier + '" ]') != 2 or
            scene.count("basicTimeStep 8") != 1 or
            scene.count("FPS " + str(fps) + " ") != 1):
        raise ValueError("Variable-route native scene identity/timestep altered")
    if re.search(r'"(?:https?|webots)://', scene):
        raise ValueError("No remote or missing-project resources in distributed scenes")
    # 'webots://' resolves exclusively in the installed, verified R2025a tree.
    # Keeping the genuine Floor PROTO is required by native attestation.
    if scene.count("Floor {") != 1:
        raise ValueError("Native Floor PROTO must remain intact")
    return scene


def route_world(course_index, fps):
    course = reference_course(course_index)
    return windows_course_world(course, fps), course.identifier


def write_world(worlds, index, fps, scene):
    label = f"grand_prix_route_v2_{index:02d}_fps{fps}"
    (worlds / (label + ".wbt")).write_text(scene, encoding="utf-8")
    shutil.copyfile(ROOT / "worlds/.crazyflie_runtime_v2.wbproj",
                    worlds / ("." + label + ".wbproj"))


def write_starter(path, activity_id, starter=None):
    if starter is None:
        starter = {
            "format": "webeeblocks-project", "version": 1,
            "activity": {"id": activity_id, "semantics": "webeeblocks-ast-v1"},
            "workspace": {"blocks": {"languageVersion": 0, "blocks": []}}
        }
    else:
        starter = {**starter, "activity": {**starter["activity"], "id": activity_id}}
    path.write_text(json.dumps(starter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def launch_script(text):
    old = "$world = Join-Path $PSScriptRoot 'worlds\\crazyflie_runtime_v2.wbt'"
    new = (
        "$indexText = if ($env:WEBEEBLOCKS_GP_INDEX) { $env:WEBEEBLOCKS_GP_INDEX } else { '5' }\n"
        "$fpsText = if ($env:WEBEEBLOCKS_GP_FPS) { $env:WEBEEBLOCKS_GP_FPS } else { '20' }\n"
        "if ($indexText -cnotmatch '^(?:[0-9]|10|11)$' -or $fpsText -cnotmatch '^(?:[1-9]|[1-5][0-9]|60)$') {\n"
        "  throw 'Configuration Grand Prix ou FPS incorrects : index 0..11, FPS 1..60.'\n"
        "}\n"
        "$index = [int]$indexText\n"
        "$env:WEBEEBLOCKS_GP_PYTHON_DIR = Join-Path $PSScriptRoot 'runtime\\python'\n"
        "$world = Join-Path $PSScriptRoot (('worlds\\grand_prix_route_v2_{0:D2}_fps20.wbt' -f $index))")
    text = replace_once(text, old, new)
    # The .cmd invokes Windows PowerShell 5.1, where Get-Content -Raw
    # decodes UTF-8-without-BOM world files using the system ANSI codepage.
    # Native scene attestation compares the copied UTF-8 text byte-equivalently.
    # Decode both canonical scene/perspective explicitly, without relaxing
    # the existing copy comparison or native identity gate.
    text = replace_once(text,
        "$worldText = Get-Content -LiteralPath $world -Raw",
        "$worldText = [IO.File]::ReadAllText($world, [Text.Encoding]::UTF8)")
    text = replace_once(text,
        "$worldPerspectiveText = Get-Content -LiteralPath $worldPerspective -Raw",
        "$worldPerspectiveText = [IO.File]::ReadAllText($worldPerspective, [Text.Encoding]::UTF8)")
    text = replace_once(text, '$worldText -match \'"(?:https?|webots)://\'',
                        '$worldText -match \'"https?://\'')
    text = replace_once(text, "(blockly_v2_[0-9a-f]{16})", "(grand_prix_route_v2)")
    start = text.index("function New-WebeeBlocksRobotWindowSession {")
    end = text.index("function Get-WebeeBlocksContentType {")
    # Keep Webots' original window="grand_prix_route_v2" byte-for-byte. This is
    # mandatory for the #970 native identity attestation. Isolate only
    # session data, keeping native controllers and static assets permanent.
    replacement = r"""
function Get-WebeeBlocksSessionBase {
  if ([string]::IsNullOrWhiteSpace($env:LOCALAPPDATA)) {
    throw 'LOCALAPPDATA indisponible : impossible de creer une session locale.'
  }
  $local = [IO.Path]::GetFullPath($env:LOCALAPPDATA)
  $driveRoot = [IO.Path]::GetPathRoot($local)
  if ($driveRoot.StartsWith('\\') -or ([IO.DriveInfo]::new($driveRoot)).DriveType -eq [IO.DriveType]::Network) {
    throw 'LOCALAPPDATA doit etre sur un disque local.'
  }
  $base = $local
  foreach ($name in @('WebeeBlocks','Sessions-R2025a')) {
    $base = Join-Path $base $name
    [IO.Directory]::CreateDirectory($base) | Out-Null
    if ((Get-Item -LiteralPath $base -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
      throw 'Dossier de sessions redirige : preparation refusee.'
    }
  }
  return [IO.Path]::GetFullPath($base)
}

function Assert-WebeeBlocksControllerResolution {
  # Extra projects have unordered priority in R2025a. Fail closed on a
  # competing extra project, without changing preferences or security policy.
  $package = [IO.Path]::GetFullPath($PSScriptRoot)
  if ($package.Contains(';')) { throw 'Chemin installation incompatible avec WEBOTS_EXTRA_PROJECT_PATH.' }
  $paths = @($env:WEBOTS_EXTRA_PROJECT_PATH)
  # QSettings NativeFormat/UserScope falls back to organization-wide and
  # system-scope settings. Include both Windows registry views and older
  # Webots preferences, which R2025a may import. No preference is changed.
  foreach ($hive in @([Microsoft.Win32.RegistryHive]::CurrentUser,[Microsoft.Win32.RegistryHive]::LocalMachine)) {
    foreach ($view in @([Microsoft.Win32.RegistryView]::Registry64,[Microsoft.Win32.RegistryView]::Registry32)) {
      $baseKey = [Microsoft.Win32.RegistryKey]::OpenBaseKey($hive,$view)
      try {
        $organization = $baseKey.OpenSubKey('Software\Cyberbotics')
        if ($null -eq $organization) { continue }
        try {
          $keys = @('General') + @($organization.GetSubKeyNames() | Where-Object { $_ -like 'Webots-*' } | ForEach-Object { "$_\General" })
          foreach ($name in $keys) {
            $general = $organization.OpenSubKey($name)
            if ($null -eq $general) { continue }
            try { $paths += [string]$general.GetValue('extraProjectPath','') }
            finally { $general.Dispose() }
          }
        } finally { $organization.Dispose() }
      } finally { $baseKey.Dispose() }
    }
  }
  foreach ($value in $paths) {
    if ([string]::IsNullOrWhiteSpace($value)) { continue }
    foreach ($extra in $value.Split(';')) {
      if ([string]::IsNullOrWhiteSpace($extra)) { continue }
      if (-not [IO.Path]::IsPathRooted($extra) -or
          -not [IO.Path]::GetFullPath($extra).TrimEnd('\').Equals($package.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Projet supplementaire Webots concurrent : resolution des controleurs non garantie. Consultez votre administrateur.'
      }
    }
  }
  foreach ($name in @('grand_prix_route_flight','grand_prix_route_evaluator')) {
    if (Test-Path -LiteralPath (Join-Path $package "controllers\$name\build")) {
      throw 'Sortie de compilation inattendue dans le paquet distribue.'
    }
  }
}

function New-WebeeBlocksRobotWindowSession {
  param($RobotWindow, [string]$WorldText, [string]$PerspectivePath, [int]$RequestedFps)
  Assert-WebeeBlocksControllerResolution
  $token = [Guid]::NewGuid().ToString('N').Substring(0, 12)
  $staging = Join-Path (Get-WebeeBlocksSessionBase) ("._gp_route_session_" + $PID + "_" + $token)
  if (Test-Path -LiteralPath $staging) { throw 'Session deja existante.' }
  New-Item -ItemType Directory -Path $staging | Out-Null
  try {
    # Explicit data closure only. Never copy controllers, embedded Python,
    # scripts or the entire distribution into the writable session.
    New-Item -ItemType Directory -Path (Join-Path $staging 'worlds') | Out-Null
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'protos') -Destination $staging -Recurse
    $root = Join-Path $staging 'plugins\robot_windows\grand_prix_route_v2'
    New-Item -ItemType Directory -Path $root -Force | Out-Null
    [IO.File]::WriteAllBytes((Join-Path $root 'grand_prix_route_v2.html'), [IO.File]::ReadAllBytes($RobotWindow.Html))
    # powershell.exe on Windows 10/11 is Windows PowerShell 5.1/.NET Framework,
    # whose System.IO.Path lacks GetRelativePath. Both inputs must stay in the
    # single canonical "worlds" folder: never accept an external file.
    $canonicalWorldDir = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot 'worlds'))
    $sourceWorldDir = [IO.Path]::GetFullPath((Split-Path -Parent $world))
    $sourcePerspectiveDir = [IO.Path]::GetFullPath((Split-Path -Parent $PerspectivePath))
    if (-not $sourceWorldDir.Equals($canonicalWorldDir, [StringComparison]::OrdinalIgnoreCase) -or
        -not $sourcePerspectiveDir.Equals($canonicalWorldDir, [StringComparison]::OrdinalIgnoreCase)) {
      throw 'World/perspective outside canonical packaged worlds directory.'
    }
    $relativeWorld = Join-Path 'worlds' ([IO.Path]::GetFileName($world))
    $sessionWorld = Join-Path $staging $relativeWorld
    $relativePerspective = Join-Path 'worlds' ([IO.Path]::GetFileName($PerspectivePath))
    $sessionPerspective = Join-Path $staging $relativePerspective
    [IO.File]::WriteAllBytes($sessionWorld, [IO.File]::ReadAllBytes($world))
    [IO.File]::WriteAllBytes($sessionPerspective, [IO.File]::ReadAllBytes($PerspectivePath))
    $contents = [IO.File]::ReadAllText($sessionWorld, [Text.Encoding]::UTF8)
    if ($contents -cne $WorldText -or
        [regex]::Matches($contents, 'window "grand_prix_route_v2"').Count -ne 1) {
      throw 'Scene/identite native modifiee dans la session.'
    }
    # Check the packaged canonical scene first. Mutate the sole FPS field
    # only in this isolated session, before native Webots attestation/READY.
    if ($RequestedFps -lt 1 -or $RequestedFps -gt 60) {
      throw 'FPS de session hors plage 1..60.'
    }
    $anchor = 'DEF WEBEEBLOCKS_DEDICATED_RUNTIME_WORLD WorldInfo { basicTimeStep 8 randomSeed 1 FPS 20 '
    if ([regex]::Matches($contents, [regex]::Escape($anchor)).Count -ne 1 -or
        [regex]::Matches($contents, 'WorldInfo \{').Count -ne 1) {
      throw 'WorldInfo canonique inattendu : modification FPS refusee.'
    }
    $replacement = $anchor.Replace(' FPS 20 ', (' FPS ' + $RequestedFps + ' '))
    $adjusted = $contents.Replace($anchor, $replacement)
    if ($RequestedFps -ne 20) {
      $originalName = [IO.Path]::GetFileName($sessionWorld)
      if (-not $originalName.EndsWith('_fps20.wbt', [StringComparison]::Ordinal)) {
        throw 'Nom du monde canonique inattendu.'
      }
      $name = $originalName.Substring(0, $originalName.Length - 6) + $RequestedFps + '.wbt'
      $targetWorld = Join-Path (Split-Path -Parent $sessionWorld) $name
      $targetPerspective = Join-Path (Split-Path -Parent $sessionPerspective) ('.' + [IO.Path]::GetFileNameWithoutExtension($name) + '.wbproj')
      if ((Test-Path -LiteralPath $targetWorld) -or (Test-Path -LiteralPath $targetPerspective)) {
        throw 'Fichier FPS de session deja present.'
      }
      [IO.File]::WriteAllText($targetWorld, $adjusted, [Text.UTF8Encoding]::new($false))
      Copy-Item -LiteralPath $sessionPerspective -Destination $targetPerspective
      $sessionWorld = $targetWorld
      $sessionPerspective = $targetPerspective
    }
    if ([IO.File]::ReadAllText($sessionWorld, [Text.Encoding]::UTF8) -cne $adjusted -or
        [regex]::Matches($adjusted, 'FPS ' + [regex]::Escape([string]$RequestedFps) + ' ').Count -ne 1) {
      throw 'Modification FPS strictement bornee non verifiee.'
    }
    $view = [IO.File]::ReadAllText($sessionPerspective, [Text.Encoding]::UTF8)
    $clean = [regex]::Replace($view,
       '(?m)^robotWindow:\s+Crazyflie WebeeBlocks\s*\r?\n?', '')
    if ($clean -eq $view -or
        [regex]::Matches($clean, '(?m)^robotWindow:').Count -ne 0) {
      throw 'Perspective native de session non conforme.'
    }
    [IO.File]::WriteAllText($sessionPerspective, $clean, [Text.UTF8Encoding]::new($false))
    $root = Join-Path $staging 'plugins\robot_windows\grand_prix_route_v2'
    $html = Join-Path $root 'grand_prix_route_v2.html'
    if (-not (Test-Path -LiteralPath $html -PathType Leaf)) {
      throw 'Robot Window canonique absente de la session.'
    }
    return [PSCustomObject]@{
      Name = 'grand_prix_route_v2'
      Token = $token
      Root = $root
      SourceRoot = $RobotWindow.Root
      Html = $html
      World = $sessionWorld
      Perspective = $sessionPerspective
      Staging = $staging
    }
  }
  catch {
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
    throw
  }
}
function Remove-WebeeBlocksRobotWindowSession {
  param($Session)
  if ($null -eq $Session) { return }
  $parent = Get-WebeeBlocksSessionBase
  $path = [IO.Path]::GetFullPath($Session.Staging)
  if ((Split-Path -Parent $path) -ne $parent -or
      (Split-Path -Leaf $path) -notmatch '^\._gp_route_session_[0-9]+_[0-9a-f]{12}$') {
    throw 'Refus de nettoyer un dossier de session etranger.'
  }
  if (Test-Path -LiteralPath $path) {
    Remove-Item -LiteralPath $path -Recurse -Force
  }
}
"""
    text = text[:start] + replacement + "\n" + text[end:]
    start = text.index("if ($ValidateOnly) {")
    end = text.index("$server = $null", start)
    replacement = r"""
if ($ValidateOnly) {
  # This must execute the *same* real launcher session preparation as normal,
  # using Windows PowerShell 5.1, without launching Chrome or Webots. Merely
  # checking the world text would miss unsupported .NET methods in the GUI path.
  if ($worldText -cnotmatch 'window "grand_prix_route_v2"' -or
      $worldText -cnotmatch 'basicTimeStep 8' -or
      $worldText -cnotmatch 'FPS 20' -or
      $worldText -cnotmatch 'controller "grand_prix_route_evaluator"') {
    throw 'Scene Grand Prix variable incomplete.'
  }
  $testServer = $null
  $testSession = $null
  $otherSession = $null
  $otherServer = $null
  try {
    $testServer = Start-WebeeBlocksLocalServer -Root $PSScriptRoot
    $testSession = New-WebeeBlocksRobotWindowSession -RobotWindow $robotWindow -WorldText $worldText -PerspectivePath $worldPerspective -RequestedFps ([int]$fpsText)
    $html = Set-WebeeBlocksSessionHtml -Session $testSession -Port $testServer.Port
    $otherServer = Start-WebeeBlocksLocalServer -Root $PSScriptRoot
    $otherSession = New-WebeeBlocksRobotWindowSession -RobotWindow $robotWindow -WorldText $worldText -PerspectivePath $worldPerspective -RequestedFps ([int]$fpsText)
    $otherHtml = Set-WebeeBlocksSessionHtml -Session $otherSession -Port $otherServer.Port
    if ($testSession.Staging -eq $otherSession.Staging -or $testSession.Token -eq $otherSession.Token -or
        $testServer.Port -eq $otherServer.Port -or
        -not (Test-WebeeBlocksSessionHtml -Session $testSession -Html $html) -or
        -not (Test-WebeeBlocksSessionHtml -Session $otherSession -Html $otherHtml) -or
        (Test-WebeeBlocksSessionHtml -Session $testSession -Html $otherHtml) -or
        (Test-WebeeBlocksSessionHtml -Session $otherSession -Html $html)) {
      throw 'Native Robot Window session identity isolation failed.'
    }
    # Exercise the actual HTTP service and compare bytes from the permanent
    # installation, not merely rewritten strings. Retain the aborted-request
    # recovery contract of the original classroom launcher.
    foreach ($probe in @(
      [PSCustomObject]@{Server=$testServer; Html=$html},
      [PSCustomObject]@{Server=$otherServer; Html=$otherHtml}
    )) {
      $references = [regex]::Matches($probe.Html.Replace('<link rel="icon" href="data:,">',''), '(?:src|href)="([^"]+)"')
      if ($references.Count -lt 10) { throw 'Robot Window dependencies incomplete.' }
      foreach ($reference in $references) {
        if (-not $reference.Groups[1].Value.StartsWith("http://127.0.0.1:$($probe.Server.Port)/",[StringComparison]::Ordinal)) {
          throw 'Robot Window asset origin not bound to its session server.'
        }
      }
      Assert-LocalServerRecoversFromAbortedRequest -Server $probe.Server -RelativePath 'plugins\robot_windows\blockly_v2\main.css' -ExpectedContentType 'text/css'
      Assert-LocalServerFile -Server $probe.Server -RelativePath 'plugins\robot_windows\grand_prix_route_v2\setup.js' -ExpectedContentType 'application/javascript'
      Assert-LocalServerFile -Server $probe.Server -RelativePath 'plugins\robot_windows\blockly_v2\vendor\media\sprites.svg' -ExpectedContentType 'image/svg+xml'
      Assert-LocalServerFile -Server $probe.Server -RelativePath 'plugins\robot_windows\blockly_v2\webots\RobotWindow.js' -ExpectedContentType 'application/javascript'
      Assert-LocalServerFile -Server $probe.Server -RelativePath 'plugins\robot_windows\blockly\webeeblocks\project_file_wwi_transport.js' -ExpectedContentType 'application/javascript'
    }
    $stagedWorldText = [IO.File]::ReadAllText($testSession.World, [Text.Encoding]::UTF8)
    if ($stagedWorldText -cnotmatch ('FPS ' + [regex]::Escape([string]$fpsText) + ' ') -or
        [IO.Path]::GetFileName($testSession.World) -cnotmatch ('_fps' + [regex]::Escape([string]$fpsText) + '\.wbt$')) {
      throw 'FPS natifs de session incorrects.'
    }
    if (-not (Test-Path -LiteralPath $testSession.World -PathType Leaf) -or
        -not (Test-Path -LiteralPath $testSession.Html -PathType Leaf) -or
        -not (Test-Path -LiteralPath $testSession.Perspective -PathType Leaf) -or
        (Test-Path -LiteralPath (Join-Path $testSession.Staging 'controllers')) -or
        (Test-Path -LiteralPath (Join-Path $testSession.Staging 'runtime')) -or
        (Test-Path -LiteralPath (Join-Path $testSession.Staging 'tools')) -or
        -not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'runtime\python\webeeblocks-gp-python.exe') -PathType Leaf) -or
        -not ([IO.File]::ReadAllText($testSession.Html).Contains('http://127.0.0.1:'))) {
      throw 'Real isolated Windows session/HTML/Python preparation incomplete.'
    }
  }
  finally {
    Stop-WebeeBlocksLocalServer -Server $otherServer
    Stop-WebeeBlocksLocalServer -Server $testServer
    Remove-WebeeBlocksRobotWindowSession -Session $otherSession
    Remove-WebeeBlocksRobotWindowSession -Session $testSession
  }
  if ($null -eq $testSession -or $null -eq $otherSession -or
      (Test-Path -LiteralPath $testSession.Staging) -or (Test-Path -LiteralPath $otherSession.Staging)) {
    throw 'Native Windows session cleanup failed.'
  }
  Write-Host 'GP_ROUTE_WINDOWS_LAUNCHER_SESSION_STAGED_OK (not GUI/READY)'
  exit 0
}

"""
    text = text[:start] + replacement + text[end:]
    # Keep diagnostic code separate from the packaging string transformations.
    # This is injected verbatim into the existing internal launcher.
    diagnostic = (ROOT / "packaging/windows/route_startup_diagnostics.ps1").read_text(encoding="utf-8")
    text = replace_once(text, "if ($ValidateOnly) {\n  # This must execute",
                        diagnostic + "\nif ($ValidateOnly) {\n  Test-WebeeBlocksStartupClassification\n  # This must execute")
    # The ordinary GUI path must use the same bounded preflight staging.
    text = replace_once(text,
        "  $session = New-WebeeBlocksRobotWindowSession -RobotWindow $robotWindow -WorldText $worldText -PerspectivePath $worldPerspective",
        "  $session = New-WebeeBlocksRobotWindowSession -RobotWindow $robotWindow -WorldText $worldText -PerspectivePath $worldPerspective -RequestedFps ([int]$fpsText)")
    text = replace_once(text, "-WorkingDirectory $PSScriptRoot -PassThru",
                        "-WorkingDirectory $session.Staging -PassThru")
    # A stable native window name is mandatory. Distinguish the actual HTTP
    # page by a per-session HTML witness, never by a world/controller rewrite.
    anchor = "function Wait-WebeeBlocksRobotWindow {"
    witness = r"""
function Test-WebeeBlocksSessionHtml {
  param($Session, [string]$Html)
  $marker = '<meta name="webeeblocks-session" content="' + $Session.Token + '">'
  return ([regex]::Matches($Html, [regex]::Escape($marker)).Count -eq 1)
}

"""
    text = replace_once(text, anchor, witness + anchor)
    text = replace_once(text,
        "$rewritten = $rewritten.Replace('<head>', '<head><link rel=\"icon\" href=\"data:,\">')",
        "$marker = '<meta name=\"webeeblocks-session\" content=\"' + $Session.Token + '\">'\n"
        "  $rewritten = $rewritten.Replace('<head>', '<head>' + $marker + '<link rel=\"icon\" href=\"data:,\">')")
    text = replace_once(text,
        "          return [PSCustomObject]@{ Uri = $uri; Port = $port }",
        "          $reader = [IO.StreamReader]::new($response.GetResponseStream())\n"
        "          try { $html = $reader.ReadToEnd() } finally { $reader.Dispose() }\n"
        "          if (Test-WebeeBlocksSessionHtml -Session $Session -Html $html) {\n"
        "            return [PSCustomObject]@{ Uri = $uri; Port = $port }\n"
        "          }")
    # Permanent static assets remain served from the verified install.
    text = replace_once(text, "-PluginRoot $Session.Root -Port $Port",
                        "-PluginRoot $Session.SourceRoot -Port $Port")
    # The native engine resolves both controllers in the permanent project.
    # This environment is inherited only by the launched process tree.
    text = replace_once(text, "  $webotsProcess = Start-Process -FilePath $webots",
        "  $env:WEBOTS_EXTRA_PROJECT_PATH = $PSScriptRoot\n"
        "  $env:WEBEEBLOCKS_GP_STARTUP_CLOCK = '1'\n"
        "  $webotsProcess = Start-Process -FilePath $webots")
    # The console wrapper starts the same installed R2025a engine and carries
    # its actual output handles. Never launch either controller as a test from
    # the product, and never retry or change the native READY deadline.
    text = replace_once(text, "$webotsProcess = $null\ntry {",
                        "$webotsProcess = $null\n$startupJournal = $null\ntry {")
    text = replace_once(text, "  Set-WebeeBlocksSessionHtml -Session $session -Port $server.Port | Out-Null",
        "  Set-WebeeBlocksSessionHtml -Session $session -Port $server.Port | Out-Null\n"
        "  $startupJournal = New-WebeeBlocksStartupJournal -Session $session\n"
        "  Write-Host \"Diagnostic local : $($startupJournal.Path)\"")
    text = replace_once(text, '  $webotsProcess = Start-Process -FilePath $webots -ArgumentList @("--port=$requestedPort", \'--mode=realtime\', $worldArgument) -WorkingDirectory $session.Staging -PassThru',
        '  $consoleWebots = Join-Path (Split-Path -Parent $webots) "webots.exe"\n'
        '  if (-not (Test-Path -LiteralPath $consoleWebots -PathType Leaf)) { throw "Console Webots R2025a absente." }\n'
        '  $webotsProcess = Start-Process -FilePath $consoleWebots -ArgumentList @("--port=$requestedPort", \'--mode=realtime\', \'--stdout\', \'--stderr\', $worldArgument) -WorkingDirectory $session.Staging -NoNewWindow -RedirectStandardOutput $startupJournal.Stdout -RedirectStandardError $startupJournal.Stderr -PassThru')
    text = replace_once(text, "  while (-not $webotsProcess.WaitForExit(15)) {",
        "  $startupClock = [Diagnostics.Stopwatch]::StartNew()\n"
        "  $startupSampled = $false\n"
        "  $startupCompleted = $false\n"
        "  while (-not $webotsProcess.WaitForExit(15)) {\n"
        "    if (-not $startupSampled -and $startupClock.Elapsed.TotalSeconds -ge 5) {\n"
        "      $startupSampled = $true\n"
        "      Write-WebeeBlocksStartupObservation $startupJournal $webotsProcess 'startup-sample'\n"
        "    }\n"
        "    if (-not $startupCompleted -and $startupClock.Elapsed.TotalSeconds -ge 35) {\n"
        "      $startupCompleted = $true\n"
        "      Write-WebeeBlocksStartupObservation $startupJournal $webotsProcess 'startup-observation'\n"
        "    }")
    text = replace_once(text, "  if ($webotsProcess.ExitCode -ne 0) {",
        "  Write-WebeeBlocksStartupObservation $startupJournal $webotsProcess 'engine-exit'\n"
        "  if ($webotsProcess.ExitCode -ne 0) {")
    text = replace_once(text, "}\nfinally {\n  Stop-WebeeBlocksLocalServer -Server $server",
        "}\ncatch {\n"
        "  if ($null -ne $startupJournal) {\n"
        "    Write-WebeeBlocksStartupObservation $startupJournal $webotsProcess 'launcher-failure'\n"
        "  }\n"
        "  throw\n"
        "}\nfinally {\n  Stop-WebeeBlocksLocalServer -Server $server")
    # A launcher failure must not delete an active Webots project's files.
    # No automatic retry or killing an unrelated process; keep the exact local
    # session for diagnosis if the process is still alive.
    text = replace_once(text,
        "  Remove-WebeeBlocksRobotWindowSession -Session $session\n}",
        "  if ($null -ne $webotsProcess -and -not $webotsProcess.HasExited) {\n"
        "    Write-Warning 'Webots est encore actif : fermez-le. Session locale conservee pour diagnostic.'\n"
        "  } else {\n"
        "    Remove-WebeeBlocksRobotWindowSession -Session $session\n"
        "  }\n}")
    if ('New-WebeeBlocksRobotWindowSession' not in text or
            'grand_prix_route_v2' not in text or
            'GetRelativePath(' in text or
            'GP_ROUTE_WINDOWS_LAUNCHER_SESSION_STAGED_OK' not in text):
        raise ValueError("Packaged launcher patch failed")
    return text


def copy_route_ui(output):
    windows = output / "plugins/robot_windows"
    target = windows / "grand_prix_route_v2"
    target.mkdir()
    for name in ("grand_prix_route_v2.html", "setup.js", "fps_settings.js", "fps_settings.css"):
        shutil.copyfile(ROOT / "plugins/robot_windows/grand_prix_route_v2" / name,
                        target / name)
    shutil.copyfile(ROOT / "plugins/robot_windows/blockly/webeeblocks/grand_prix_progression.js",
                    windows / "blockly/webeeblocks/grand_prix_progression.js")


def stage_direct_support(output, source):
    """Build the retained shared resources, not the historical classroom ZIP."""
    windows = output / "plugins/robot_windows"
    original = ROOT / "plugins/robot_windows"
    runtime = original / "blockly_v2"
    target = windows / "blockly_v2"
    target.mkdir(parents=True)
    for name in ("execution_observer.css", "main.css", "main.js",
                 "project_files.css", "project_ui.js", "classroom_fixes.css",
                 "classroom_fixes.js", "led_observability.js",
                 "physical_preflight_runtime.js"):
        shutil.copyfile(runtime / name, target / name)
    if (runtime / "vendor/VERSION").read_text().strip() != "13.2.1":
        raise ValueError("Prepare pinned Blockly 13.2.1 assets first")
    for name in ("vendor", "webots"):
        shutil.copytree(runtime / name, target / name)
    contracts = windows / "blockly/webeeblocks"
    contracts.mkdir(parents=True)
    for path in (original / "blockly/webeeblocks").glob("*.js"):
        shutil.copyfile(path, contracts / path.name)
    shutil.copyfile(ROOT / "packaging/windows/THIRD_PARTY_NOTICES.md",
                    output / "THIRD_PARTY_NOTICES.md")
    projects = source / "projects"
    crazyflie = projects / "robots/bitcraze/crazyflie/protos"
    protos = output / "protos"
    proto = (crazyflie / "Crazyflie.proto").read_bytes()
    remote = b"webots://projects/default/protos/textures/fast_helix.png"
    if proto.count(remote) != 1:
        raise ValueError("Crazyflie pinned texture anchor changed")
    proto = proto.replace(remote, b"textures/fast_helix.png")
    if re.search(rb'"(?:https?|webots)://', proto):
        raise ValueError("Direct Crazyflie PROTO still has remote asset")
    protos.mkdir()
    (protos / "Crazyflie.proto").write_bytes(proto)
    (protos / "meshes").mkdir()
    for name in ("ccw_prop.dae", "cf2_assembly.dae"):
        shutil.copyfile(crazyflie / "meshes" / name, protos / "meshes" / name)
    (protos / "textures").mkdir()
    shutil.copyfile(projects / "default/protos/textures/fast_helix.png",
                    protos / "textures/fast_helix.png")


def stage_route_payload(classroom, evaluated, webots_home, webots_source, output):
    """A1–A8 uses direct support; the standalone historical A8 keeps its input."""
    sha = exact_sha()
    source = pinned_webots_source(webots_source)
    if classroom is None:
        python_payload, archive_sha = pinned_python_payload(evaluated)
        files = {"python_runtime": python_payload}
        support = {"python_archive_sha256": archive_sha}
    else:
        files = {"python_support": verified_files(evaluated)}
        if (evaluated / "SOURCE_SHA").read_text(encoding="utf-8").strip() != sha:
            raise ValueError("Embedded Python built from a different source SHA")
        support = {"python_support_manifest": digest(evaluated / "MANIFEST.sha256")}
    if (Path(webots_home) / "resources/version.txt").read_text(encoding="utf-8").strip() != "R2025a":
        raise ValueError("Only installed Webots R2025a is accepted")
    if output.exists():
        raise ValueError("Use a new, empty output path")
    if classroom is None:
        stage_direct_support(output, source)
    else:
        files["classroom"] = verified_files(classroom)
        replaced = {"controllers", "worlds", "Activites"}
        for directory in replaced:
            if not (classroom / directory).is_dir():
                raise ValueError(f"Classroom directory missing: {directory}")
        replaced.update(("WINDOWS-ACCEPTANCE.md", "MANIFEST.sha256", "README-WINDOWS.md"))

        def skip_replaced(directory, names):
            return replaced.intersection(names) if Path(directory) == classroom else ()

        shutil.copytree(classroom, output, ignore=skip_replaced)
        windows = output / "plugins/robot_windows"
        legacy = list(windows.glob("blockly_v2_[0-9a-f]*"))
        if len(legacy) != 1 or (windows / "blockly_v2").exists():
            raise ValueError("Expected exactly one versioned classroom Blockly closure")
        legacy[0].rename(windows / "blockly_v2")
        (windows / "blockly_v2" / (legacy[0].name + ".html")).unlink(missing_ok=True)
        support["windows_support_manifest"] = digest(classroom / "MANIFEST.sha256")
    stage_native_webots_protos(output, classroom, source)
    copy_controller(output, classroom)
    copy_route_ui(output)
    if classroom is None:
        # Bind the actual retained input closure, rather than a discarded archive.
        direct = {p.relative_to(output).as_posix(): digest(p) for p in output.rglob("*")
                  if p.is_file()}
        files["direct_support"] = direct
        support["direct_support_sha256"] = hashlib.sha256(
            "".join(f"{direct[name]}  {name}\n" for name in sorted(direct)).encode("utf-8")
        ).hexdigest()
    if classroom is None:
        target = output / "runtime/python"
        target.mkdir(parents=True)
        for name, data in python_payload.items():
            (target / name).write_bytes(data)
    else:
        shutil.copytree(evaluated / "runtime/python", output / "runtime/python")
    copy_evaluator(output)
    (output / "SOURCE_SHA").write_text(sha + "\n", encoding="utf-8")
    (output / "PR970_SHA").write_text(PR970_SHA + "\n", encoding="utf-8")
    return {
        "schema": 1, "source_sha": sha, "dependency_pr": 970,
        "dependency_sha": PR970_SHA, "scene_policy": "classroom-static-v1",
        "webots_source_sha": WEBOTS_SOURCE_SHA,
        "webots": "R2025a", "blockly": "13.2.1",
        **support,
        "pilot_binary_sha256": digest(ROOT / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe"),
        "inputs": {key: {"files": len(entries)} for key, entries in files.items()},
    }


def compose(classroom, evaluated, webots_home, webots_source, output, *, tree_only=False):
    provenance = stage_route_payload(classroom, evaluated, webots_home, webots_source, output)
    worlds = output / "worlds"
    worlds.mkdir()
    course_ids = []
    for index in range(12):
        course_ids.append(reference_course(index).identifier)
        for fps in FPS:
            scene, _ = route_world(index, fps)
            write_world(worlds, index, fps, scene)
    launch = output / "Launch-WebeeBlocks.ps1"
    launch.write_text(launch_script(launch.read_text(encoding="utf-8-sig")),
                      encoding="utf-8-sig")
    (output / "Lancer-Grand-Prix.cmd").write_text(
        '@echo off\r\npowershell.exe -STA -NoProfile -ExecutionPolicy Bypass -File "%~dp0Lancer-Grand-Prix.ps1"\r\n'
        'exit /b %ERRORLEVEL%\r\n', encoding="utf-8")
    shutil.copyfile(ROOT / "packaging/windows/Lancer-Grand-Prix.ps1",
                    output / "Lancer-Grand-Prix.ps1")
    (output / "Activites").mkdir()
    write_starter(output / "Activites/08-grand-prix-variable.wbb", "progression-grand-prix-route-v2")
    (output / "COURSES.json").write_text(json.dumps({
        "profile": "progression-grand-prix-route-v2",
        "course_ids": course_ids, "fps": list(FPS),
        "fps_default": DEFAULT_FPS, "fps_min": FPS_MIN, "fps_max": FPS_MAX,
        "fps_step": 1, "fps_session_only": True, "physics_step_ms": 8
    }, indent=2) + "\n", encoding="utf-8")
    shutil.copyfile(ROOT / "docs/GRAND_PRIX_ROUTE_WINDOWS_EXPERIMENT.md",
                    output / "README-WINDOWS.md")
    provenance["qualification"] = "UNPROVEN: native and personal GUI evidence required"
    (output / "COMPOSITION.json").write_text(
        json.dumps(provenance, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return seal_route_tree(output, tree_only=tree_only)


def seal_route_tree(output, *, tree_only=False):
    """One deterministic manifest/ZIP seal for route and progression.

    A support tree needs the exact verified manifest, not an unused ZIP.
    """
    manifest = "\n".join(
        f"{digest(p)}  {p.relative_to(output).as_posix()}"
        for p in sorted(output.rglob("*")) if p.is_file() and p.name != "MANIFEST.sha256")
    (output / "MANIFEST.sha256").write_text(manifest + "\n", encoding="utf-8")
    verified_files(output)
    if tree_only:
        return output
    archive = output.with_suffix(".zip")
    if archive.exists():
        raise ValueError("ZIP target already exists")
    # Stable order, timestamps and permissions. Reproducibility presupposes
    # identical, version-locked input binaries and build tools.
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=9) as target:
        for path in sorted(output.rglob("*")):
            if path.is_file():
                member = zipfile.ZipInfo(path.relative_to(output).as_posix(),
                                         date_time=(1980, 1, 1, 0, 0, 0))
                member.create_system = 3
                member.external_attr = 0o100644 << 16
                member.compress_type = zipfile.ZIP_DEFLATED
                target.writestr(member, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED,
                                compresslevel=9)
    (archive.with_suffix(".zip.sha256")).write_text(
        digest(archive) + "  " + archive.name + "\n", encoding="utf-8")
    return archive


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--classroom", type=Path, required=True)
    parser.add_argument("--python-support", type=Path, required=True)
    parser.add_argument("--webots-home", type=Path, required=True)
    parser.add_argument("--webots-source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tree-only", action="store_true", help="Verified support tree without redundant archive")
    options = parser.parse_args()
    path = compose(options.classroom, options.python_support,
                   options.webots_home, options.webots_source, options.output, tree_only=options.tree_only)
    if options.tree_only:
        print("GP_ROUTE_WINDOWS_SUPPORT_TREE", path, digest(path / "MANIFEST.sha256"))
    else:
        print("GP_ROUTE_WINDOWS_ZIP", path, digest(path))


if __name__ == "__main__":
    main()
