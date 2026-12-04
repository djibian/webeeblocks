"""Grand Prix A1–A8 Windows launcher: session data, not flight authority.

Runs under the existing isolated embedded CPython. Never invokes a shell,
PowerShell, a controller directly, or any policy-changing command.
"""
import argparse
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import unquote, urlsplit
from urllib.request import build_opener, ProxyHandler
from uuid import uuid4

COUNTS = (1, 1, 1, 3, 5, 5, 7, 12)
NAMES = ("Parcourir un circuit", "Franchir un H ouvert", "Répéter un trajet",
         "Observer pour adapter le déplacement", "Mémoriser le virage",
         "Discriminer un H ouvert", "Mini Grand Prix", "Grand Prix autonome")
WINDOW = "grand_prix_route_v2"
PLUGIN = Path("plugins/robot_windows") / WINDOW
HTML = WINDOW + ".html"
ANCHOR = "DEF WEBEEBLOCKS_DEDICATED_RUNTIME_WORLD WorldInfo { basicTimeStep 8 randomSeed 1 FPS 20 "
CONTROLLERS = {
    "flight": ("grand_prix_route_flight.exe",
               "controllers/grand_prix_route_flight/grand_prix_route_flight.exe",
               "grand_prix_route_flight"),
    "evaluator": ("webeeblocks-gp-python.exe",
                  "runtime/python/webeeblocks-gp-python.exe",
                  "grand_prix_route_evaluator"),
}
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".svg": "image/svg+xml", ".ico": "image/x-icon"}
OPENER = build_opener(ProxyHandler({}))


def refuse(message):
    raise ValueError(message)


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def reparse(path):
    stat = path.lstat()
    return path.is_symlink() or bool(getattr(stat, "st_file_attributes", 0) & 0x400)


def within(root, path):
    return path.resolve(strict=True).is_relative_to(root.resolve(strict=True))


def checked_file(root, relative):
    path = root / relative
    if not path.is_file() or not within(root, path):
        refuse("Fichier du paquet absent ou hors racine.")
    for parent in (path, *path.parents):
        if parent == root:
            break
        if reparse(parent):
            refuse("Redirection de fichier du paquet refusée.")
    return path


def verify_package(root):
    root = root.resolve(strict=True)
    entries = {}
    seen = set()
    for line in checked_file(root, "MANIFEST.sha256").read_text(encoding="utf-8-sig").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            refuse("Manifeste du paquet invalide.")
        expected, name = match.groups()
        parts = name.split("/")
        if (any(p in ("", ".", "..") or ":" in p or "\\" in p for p in parts)
                or name.casefold() in seen or name == "MANIFEST.sha256"):
            refuse("Inventaire du paquet invalide.")
        path = checked_file(root, name)
        if sha256(path) != expected:
            refuse("Empreinte du paquet incohérente.")
        seen.add(name.casefold())
        entries[name] = expected
    actual = set()
    for path in root.rglob("*"):
        if reparse(path):
            refuse("Redirection dans le paquet refusée.")
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
    if actual != set(entries) | {"MANIFEST.sha256"}:
        refuse("Inventaire du paquet incohérent.")
    source = checked_file(root, "SOURCE_SHA").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", source):
        refuse("Provenance du paquet invalide.")
    composition = json.loads(checked_file(root, "COMPOSITION.json").read_text(encoding="utf-8"))
    courses = json.loads(checked_file(root, "COURSES.json").read_text(encoding="utf-8"))
    if (composition.get("source_sha") != source or composition.get("webots") != "R2025a"
            or composition.get("delivery") != "progression-a1-a8"
            or composition.get("scene_policy") != "classroom-static-v1"
            or courses.get("profile") != "progression-grand-prix-a1-a8-v1"
            or courses.get("variant_counts") != list(COUNTS)
            or courses.get("physics_step_ms") != 8 or courses.get("fps_default") != 20
            or len(courses.get("course_ids", [])) != 35
            or len(set(courses["course_ids"])) != 35):
        refuse("Profil du paquet invalide.")
    return source, courses


def selection(activity, variant, fps=20, index=None):
    if type(activity) is not int or not 1 <= activity <= len(COUNTS):
        refuse("Activité invalide (1 à 8).")
    if type(variant) is not int or not 1 <= variant <= COUNTS[activity - 1]:
        refuse("Ce parcours est indisponible pour cette activité.")
    if type(fps) is not int or not 1 <= fps <= 60:
        refuse("FPS de session hors plage 1..60.")
    expected = sum(COUNTS[:activity - 1]) + variant - 1
    if index is not None and index != expected:
        refuse("Association activité/parcours incohérente.")
    return expected


def canonical_world(root, index, course_id):
    stem = f"{WINDOW}_{index:02d}_fps20"
    path = checked_file(root, Path("worlds") / (stem + ".wbt"))
    view = checked_file(root, Path("worlds") / ("." + stem + ".wbproj"))
    world = path.read_bytes().decode("utf-8")
    if (world.count(ANCHOR) != 1 or world.count("WorldInfo {") != 1
            or world.count('window "grand_prix_route_v2"') != 1
            or world.count('controller "grand_prix_route_flight"') != 1
            or world.count('controller "grand_prix_route_evaluator"') != 1
            or world.count(f'controllerArgs [ "{course_id}" ]') != 2
            or re.search(r'"(?:https?|webots)://', world)):
        refuse("Scene Grand Prix canonique non conforme.")
    perspective = view.read_bytes().decode("utf-8")
    if len(re.findall(r"(?m)^robotWindow:\s+Crazyflie WebeeBlocks\s*$", perspective)) != 1:
        refuse("Perspective native canonique non conforme.")
    return stem, world, perspective


def local_base():
    value = os.environ.get("LOCALAPPDATA")
    if not value:
        refuse("LOCALAPPDATA indisponible.")
    local = Path(os.path.abspath(value))
    if (not local.is_absolute() or local.anchor.startswith("\\\\")
            or ctypes.windll.kernel32.GetDriveTypeW(local.anchor) != 3):
        refuse("LOCALAPPDATA doit être sur un disque local.")
    if not local.is_dir() or reparse(local):
        refuse("LOCALAPPDATA indisponible ou redirigé.")
    return local


def private_dir(parent, name):
    path = parent / name
    path.mkdir(exist_ok=True)
    if not path.is_dir() or reparse(path):
        refuse("Dossier de session ou diagnostic redirigé.")
    return path


def session_base():
    return private_dir(private_dir(local_base(), "WebeeBlocks"), "Sessions-R2025a")


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def registry_values():
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            yield hive, view | winreg.KEY_READ


def registry_value(hive, access, key, name):
    import winreg
    try:
        with winreg.OpenKey(hive, key, 0, access) as handle:
            value, _ = winreg.QueryValueEx(handle, name)
            return True, value
    except FileNotFoundError:
        return False, None


def assert_controller_resolution(root):
    import winreg
    if ";" in str(root):
        refuse("Chemin installation incompatible avec WEBOTS_EXTRA_PROJECT_PATH.")
    values = [os.environ.get("WEBOTS_EXTRA_PROJECT_PATH", "")]
    for hive, access in registry_values():
        try:
            with winreg.OpenKey(hive, r"Software\Cyberbotics", 0, access) as key:
                names = ["General"]
                for i in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, i)
                    if name.lower().startswith("webots-"):
                        names.append(name + r"\General")
        except FileNotFoundError:
            continue
        for name in names:
            present, value = registry_value(hive, access, "Software\\Cyberbotics\\" + name,
                                            "extraProjectPath")
            if present:
                if not isinstance(value, str):
                    refuse("Préférence projet Webots non interprétable.")
                values.append(value)
    for value in values:
        for extra in value.split(";"):
            if extra.strip() and (not Path(extra).is_absolute() or not same_path(extra, root)):
                refuse("Projet supplementaire Webots concurrent : résolution non garantie.")
    for _, _, controller in CONTROLLERS.values():
        if (root / "controllers" / controller / "build").exists():
            refuse("Sortie de compilation inattendue dans le paquet distribué.")


def rewrite_html(root, activity, token, port):
    path = checked_file(root, PLUGIN / HTML)
    html = path.read_bytes().decode("utf-8")
    tag = '<script src="setup.js?rev=20261126-portable-open"></script>'
    profile = '<script src="../blockly/webeeblocks/grand_prix_progression.js"></script>'
    if html.count(tag) != 1 or html.count(profile) != 1 or html.index(profile) > html.index(tag):
        refuse("Catalogue de profils ou entrée Blockly non conforme.")
    if activity != 8:
        html = html.replace(tag, tag.replace('"></script>', f'" data-progression-activity="{activity}"></script>'))
    if html.count("<head>") != 1:
        refuse("Robot Window canonique non conforme.")
    def replace(match):
        url = match.group(2)
        if re.match(r"(?i)^(?:[a-z][a-z0-9+.-]*:|//|#)", url):
            refuse("Dépendance Robot Window non locale.")
        relative = re.split(r"[?#]", url, maxsplit=1)[0]
        asset = (path.parent / relative).resolve(strict=True)
        if not asset.is_file() or not within(root / "plugins/robot_windows", asset):
            refuse("Dépendance Robot Window absente du paquet.")
        query = "?" + url.split("?", 1)[1] if "?" in url else ""
        return match.group(1) + f"http://127.0.0.1:{port}/" + asset.relative_to(root).as_posix() + query + '"'
    html = re.sub(r'((?:src|href)=")([^"]+)"', replace, html)
    return html.replace("<head>", f'<head><meta name="webeeblocks-session" content="{token}"><link rel="icon" href="data:,">')


def has_token(html, token):
    return html.count(f'<meta name="webeeblocks-session" content="{token}">') == 1


@contextmanager
def asset_server(root):
    # Only immutable Robot Window assets. No directory listing, writes,
    # environment proxy, file broker or access to arbitrary user files.
    assets = (root / "plugins/robot_windows").resolve(strict=True)
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def setup(self):
            self.request.settimeout(5)
            super().setup()
        def log_message(self, *_):
            pass
        def do_GET(self):
            try:
                url = urlsplit(self.path)
                if url.scheme or url.netloc:
                    raise ValueError()
                relative = unquote(url.path).removeprefix("/")
                if (not relative.startswith("plugins/robot_windows/")
                        or any(p in ("", ".", "..") or ":" in p or "\\" in p
                               for p in relative.split("/"))):
                    raise ValueError()
                path = checked_file(root, relative)
                if not within(assets, path):
                    raise ValueError()
                body = path.read_bytes()
                status = 200
                content_type = MIME.get(path.suffix.lower(), "application/octet-stream")
            except (OSError, ValueError):
                body, status, content_type = b"Not Found", 404, "text/plain; charset=utf-8"
            try:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                self.send_header("Pragma", "no-cache")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass
            finally:
                self.close_connection = True
        def do_POST(self):
            self.send_error(405)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


class Session:
    def __init__(self, root, activity, index, fps, course_id, port):
        self.base = session_base()
        self.token = uuid4().hex[:12]
        self.path = self.base / f"._gp_route_session_{os.getpid()}_{self.token}"
        self.path.mkdir()
        self.process = None
        try:
            stem, world, view = canonical_world(root, index, course_id)
            shutil.copytree(root / "protos", self.path / "protos")
            (self.path / "worlds").mkdir()
            (self.path / PLUGIN).mkdir(parents=True)
            self.html = self.path / PLUGIN / HTML
            self.html.write_bytes(rewrite_html(root, activity, self.token, port).encode("utf-8"))
            stem = stem.removesuffix("_fps20") + f"_fps{fps}"
            self.world = self.path / "worlds" / (stem + ".wbt")
            self.view = self.path / "worlds" / ("." + stem + ".wbproj")
            adjusted = world.replace(ANCHOR, ANCHOR.replace(" FPS 20 ", f" FPS {fps} "))
            if adjusted.count(f"FPS {fps} ") != 1:
                refuse("Modification FPS strictement bornée non vérifiée.")
            clean = re.sub(r"(?m)^robotWindow:\s+Crazyflie WebeeBlocks\s*\r?\n?", "", view)
            if clean == view or re.search(r"(?m)^robotWindow:", clean):
                refuse("Perspective native de session non conforme.")
            self.world.write_bytes(adjusted.encode("utf-8"))
            self.view.write_bytes(clean.encode("utf-8"))
            if self.world.read_bytes() != adjusted.encode("utf-8"):
                refuse("Scene native modifiée dans la session.")
        except BaseException:
            self.close()
            raise
    def close(self):
        if self.process is not None and self.process.poll() is None:
            print("Webots est encore actif : fermez-le. Session locale conservée pour diagnostic.")
            return
        if (self.path.parent != self.base or reparse(self.path)
                or not re.fullmatch(r"\._gp_route_session_[0-9]+_[0-9a-f]{12}", self.path.name)):
            refuse("Refus de nettoyer un dossier de session étranger.")
        shutil.rmtree(self.path)


def preflight(root, activity, index, fps, course_id):
    # Same server and preparation as normal launch, with two distinct
    # identities and real HTTP byte witnesses, including an aborted request.
    with ExitStack() as stack:
        sessions = []
        ports = []
        for _ in range(2):
            port = stack.enter_context(asset_server(root))
            session = Session(root, activity, index, fps, course_id, port)
            stack.callback(session.close)
            sessions.append(session)
            ports.append(port)
            html = session.html.read_text(encoding="utf-8")
            refs = re.findall(r'(?:src|href)="([^"]+)"', html.replace('<link rel="icon" href="data:,">', ""))
            if len(refs) < 10 or not all(url.startswith(f"http://127.0.0.1:{port}/") for url in refs):
                refuse("Dépendances HTTP de session incomplètes.")
            with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
                client.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
                client.sendall(b"GET /aborted-request")
            for rel, mime in (
                ("plugins/robot_windows/blockly_v2/main.css", "text/css"),
                ("plugins/robot_windows/grand_prix_route_v2/setup.js", "application/javascript"),
                ("plugins/robot_windows/blockly_v2/vendor/media/sprites.svg", "image/svg+xml"),
                ("plugins/robot_windows/blockly_v2/webots/RobotWindow.js", "application/javascript"),
                ("plugins/robot_windows/blockly/webeeblocks/project_file_wwi_transport.js", "application/javascript"),
            ):
                with OPENER.open(f"http://127.0.0.1:{port}/{rel}", timeout=8) as response:
                    if (response.status != 200 or not response.headers["Content-Type"].startswith(mime)
                            or response.headers["Connection"].lower() != "close"
                            or response.read() != (root / rel).read_bytes()):
                        refuse("Octets HTTP locaux incohérents.")
            if any((session.path / name).exists() for name in ("controllers", "runtime", "tools")):
                refuse("Session de données contient du code natif.")
        a, b = sessions
        ah, bh = (s.html.read_text(encoding="utf-8") for s in sessions)
        if (a.path == b.path or a.token == b.token or ports[0] == ports[1]
                or not has_token(ah, a.token) or not has_token(bh, b.token)
                or has_token(ah, b.token) or has_token(bh, a.token)):
            refuse("Native Robot Window session identity isolation failed.")
    if any(s.path.exists() for s in sessions):
        refuse("Native Windows session cleanup failed.")
    print("GP_ROUTE_WINDOWS_LAUNCHER_SESSION_STAGED_OK (not GUI/READY)")
