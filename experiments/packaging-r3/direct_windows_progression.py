"""Direct A1–A8 composition experiment. It does not own qualification."""
import json
from pathlib import Path
import shutil

from tools.grand_prix.package_windows_route import (
    DEFAULT_FPS, PR970_SHA, ROOT, WEBOTS_SOURCE_SHA, copy_controller, copy_evaluator,
    digest, exact_sha, route_world, seal_route_tree, stage_native_webots_protos,
    verified_files,
)
from tools.grand_prix.package_windows_progression import (
    ACCEPTANCE_ALL, ALL_COUNTS, ALL_COURSE_IDS, COUNTS, PROFILES,
    install_native_launcher, progression_world, require_approved_geometry,
    require_native_admission,
)

from verify_direct import verify_payload


def write_starter(path, activity_id):
    starter = {
        "format": "webeeblocks-project", "version": 1,
        "activity": {"id": activity_id, "semantics": "webeeblocks-ast-v1"},
        "workspace": {"blocks": {"languageVersion": 0, "blocks": []}}
    }
    path.write_text(json.dumps(starter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def compose(classroom, evaluated, webots_home, webots_source, output):
    require_approved_geometry()
    require_native_admission()
    if len(set(ALL_COURSE_IDS)) != 35:
        raise ValueError("Unified course IDs are not unique")
    perspective = ROOT / "worlds/.crazyflie_runtime_v2.wbproj"
    for input_file in (perspective, PROFILES, ACCEPTANCE_ALL):
        if not input_file.is_file():
            raise ValueError(f"Progression source missing: {input_file}")
    sha = exact_sha()
    files = {"classroom": verified_files(classroom),
             "python_support": verified_files(evaluated)}
    if (evaluated / "SOURCE_SHA").read_text(encoding="utf-8").strip() != sha:
        raise ValueError("Embedded Python built from a different source SHA")
    if (Path(webots_home) / "resources/version.txt").read_text(encoding="utf-8").strip() != "R2025a":
        raise ValueError("Only installed Webots R2025a is accepted")
    if output.exists():
        raise ValueError("Use a new, empty output path")
    for directory in ("controllers", "worlds", "Activites"):
        if not (classroom / directory).is_dir():
            raise ValueError(f"Classroom directory missing: {directory}")
    for launcher in ("Launch-WebeeBlocks.ps1", "Launch-WebeeBlocks.cmd"):
        if not (classroom / launcher).is_file():
            raise ValueError(f"Classroom launcher missing: {launcher}")
    replaced = {
        "controllers", "worlds", "Activites", "WINDOWS-ACCEPTANCE.md",
        "Launch-WebeeBlocks.ps1", "Launch-WebeeBlocks.cmd",
        "README-WINDOWS.md", "MANIFEST.sha256",
    }

    def skip_replaced(directory, names):
        return replaced.intersection(names) if Path(directory) == classroom else ()

    shutil.copytree(classroom, output, ignore=skip_replaced)
    stage_native_webots_protos(output, classroom, webots_source)
    copy_controller(output, classroom, webots_home)
    copy_evaluator(output, evaluated)
    windows = output / "plugins/robot_windows"
    legacy = list(windows.glob("blockly_v2_[0-9a-f]*"))
    if len(legacy) != 1 or (windows / "blockly_v2").exists():
        raise ValueError("Expected exactly one versioned classroom Blockly closure")
    legacy[0].rename(windows / "blockly_v2")
    old_html = windows / "blockly_v2" / (legacy[0].name + ".html")
    old_html.unlink(missing_ok=True)
    target_window = windows / "grand_prix_route_v2"
    target_window.mkdir()
    for name in ("grand_prix_route_v2.html", "setup.js", "fps_settings.js", "fps_settings.css"):
        shutil.copyfile(ROOT / "plugins/robot_windows/grand_prix_route_v2" / name,
                        target_window / name)
    shutil.copyfile(ROOT / "plugins/robot_windows/blockly/webeeblocks/grand_prix_progression.js",
                    windows / "blockly/webeeblocks/grand_prix_progression.js")
    (output / "SOURCE_SHA").write_text(sha + "\n", encoding="utf-8")
    (output / "PR970_SHA").write_text(PR970_SHA + "\n", encoding="utf-8")
    provenance = {
        "schema": 1, "source_sha": sha, "dependency_pr": 970,
        "dependency_sha": PR970_SHA, "scene_policy": "classroom-static-v1",
        "webots_source_sha": WEBOTS_SOURCE_SHA,
        "webots": "R2025a", "blockly": "13.2.1",
        "windows_support_manifest": digest(classroom / "MANIFEST.sha256"),
        "python_support_manifest": digest(evaluated / "MANIFEST.sha256"),
        "pilot_binary_sha256": digest(ROOT / "controllers/grand_prix_route_flight/grand_prix_route_flight.exe"),
        "inputs": {key: {"files": len(entries)} for key, entries in files.items()},
        "delivery": "progression-a1-a8",
        "qualification": "DRAFT: 35 native routes and Windows teacher GUI require separate evidence",
    }

    worlds = output / "worlds"
    worlds.mkdir()

    def write_world(index, scene):
        stem = f"grand_prix_route_v2_{index:02d}_fps{DEFAULT_FPS}"
        (worlds / (stem + ".wbt")).write_text(scene, encoding="utf-8")
        shutil.copyfile(perspective, worlds / ("." + stem + ".wbproj"))

    index = 0
    for activity, count in enumerate(COUNTS, 1):
        for variant in range(1, count + 1):
            write_world(index, progression_world(activity, variant))
            index += 1
    for native_index in range(ALL_COUNTS[-1]):
        scene, identifier = route_world(native_index, DEFAULT_FPS)
        if identifier != ALL_COURSE_IDS[index]:
            raise ValueError("A8 world differs from the canonical course inventory")
        write_world(index, scene)
        index += 1
    if index != len(ALL_COURSE_IDS):
        raise ValueError("Incomplete unified course inventory")

    activities = output / "Activites"
    activities.mkdir()
    for activity in range(1, 8):
        write_starter(activities / f"{activity:02d}-activite.wbb", f"progression-grand-prix-a{activity}-v1")
    write_starter(activities / "08-grand-prix-variable.wbb", "progression-grand-prix-route-v2")

    (output / "COURSES.json").write_text(json.dumps({
        "profile": "progression-grand-prix-a1-a8-v1",
        "course_ids": list(ALL_COURSE_IDS),
        "variant_counts": list(ALL_COUNTS), "physics_step_ms": 8,
        "fps_default": DEFAULT_FPS, "gui_pass": "UNPROVEN"
    }, indent=2) + "\n", encoding="utf-8")
    (output / "COMPOSITION.json").write_text(
        json.dumps(provenance, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    (output / "README-WINDOWS.md").write_text(
        "# WebeeBlocks — progression A1–A8 (qualification uniquement)\n\n"
        "Lancer-Progression.exe : choisir explicitement A1 à A8, puis le parcours et le navigateur autorisé. "
        "Les variantes A8 1 à 12 correspondent aux indices canoniques 0 à 11. "
        "Enregistrer le .wbb avant de quitter, puis relancer l'activité voulue. "
        "Ouvrir un projet ne sélectionne pas la scène. Le préflight de l'activité reste obligatoire.\n\n"
        "Même ZIP portable ou administré : extraire dans un dossier local autorisé ; "
        "si nécessaire l'administrateur déploie dans un emplacement protégé et autorise explicitement "
        "les composants selon la politique de l'établissement. Aucun droit administrateur au quotidien. "
        "Les sessions sont préparées dans LOCALAPPDATA, les contrôleurs et le code restent dans le paquet. "
        "Le lancement quotidien ne requiert ni PowerShell ni installation de Python. "
        "Enregistrer les projets .wbb hors du dossier du paquet, dont le manifeste est vérifié au démarrage. "
        "Ne pas modifier les ACL, stratégies PowerShell, antivirus ou politiques navigateur pour contourner un refus. "
        "Chrome : profil local demandé, une politique UserDataDir incompatible est signalée. "
        "Firefox : profil et politiques habituels, accès fichiers par le broker natif. "
        "La qualification graphique et le fonctionnement avec les politiques réelles restent à établir.\n\n"
        "ACCEPTATION-WINDOWS.md couvre les 35 variantes A1–A8, "
        "les huit fichiers .wbb, les négatifs, STOP/RESET/LAND et le délai 210 s. "
        "Aucun PASS enseignant ni autorisation de publication.\n", encoding="utf-8")
    shutil.copyfile(ACCEPTANCE_ALL, output / "ACCEPTATION-WINDOWS.md")
    verify_payload(output)
    install_native_launcher(output, webots_home)
    return seal_route_tree(output)
