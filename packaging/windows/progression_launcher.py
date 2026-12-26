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
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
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
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect())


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
    # Literal identity at the isolated launcher boundary, before any package
    # Python modules are imported. The package verifier binds it to the source.
    free_id = "gp-free-flight-v1"
    if (composition.get("source_sha") != source or composition.get("webots") != "R2025a"
            or composition.get("delivery") != "progression-a1-a8"
            or composition.get("scene_policy") != "classroom-static-v1"
            or courses.get("profile") != "progression-grand-prix-a1-a8-v1"
            or courses.get("variant_counts") != list(COUNTS)
            or courses.get("physics_step_ms") != 8 or courses.get("fps_default") != 20
            or len(courses.get("course_ids", [])) != 35
            or len(set(courses["course_ids"])) != 35
            or courses.get("free_flight_id") != free_id
            or free_id in courses["course_ids"]):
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
    local = Path(value)
    if (not local.is_absolute() or local.anchor.startswith("\\\\")
            or ctypes.windll.kernel32.GetDriveTypeW(local.anchor) not in (2, 3)):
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


def rewrite_html(root, activity, token, port, offered=None):
    path = checked_file(root, PLUGIN / HTML)
    html = path.read_bytes().decode("utf-8")
    from tools.grand_prix.classroom_context import catalog_tag, require_setup_tag
    setup_source = checked_file(root, PLUGIN / "setup.js").read_bytes()
    try:
        tag = require_setup_tag(html, setup_source)
    except ValueError:
        refuse("Catalogue de profils ou entrée Blockly non conforme.")
    profile = '<script src="../blockly/webeeblocks/grand_prix_progression.js"></script>'
    if html.count(tag) != 1 or html.count(profile) != 1 or html.index(profile) > html.index(tag):
        refuse("Catalogue de profils ou entrée Blockly non conforme.")
    if offered is not None:
        html = catalog_tag(html, offered, setup_source)
    elif activity != 8:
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
        def handle(self):
            # Browsers may close/reset an incomplete request. The prior
            # launcher treated this as a normal abort; do not print a
            # misleading technical failure. Unexpected exceptions still
            # propagate to the server's diagnostic handler.
            try:
                super().handle()
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                self.close_connection = True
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
    # The browser can open a page's asset connections before this process
    # is scheduled to accept them. Bound that burst above the default five.
    class AssetServer(ThreadingHTTPServer):
        request_queue_size = 64
    server = AssetServer(("127.0.0.1", 0), Handler)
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
    def __init__(self, root, activity, index, fps, course_id, port, courses=None):
        self.base = session_base()
        self.token = uuid4().hex[:12]
        self.path = self.base / f"._gp_route_session_{os.getpid()}_{self.token}"
        self.path.mkdir()
        self.process = None
        try:
            if courses is None:
                stem, world, view = canonical_world(root, index, course_id)
            shutil.copytree(root / "protos", self.path / "protos")
            (self.path / "worlds").mkdir()
            (self.path / PLUGIN).mkdir(parents=True)
            self.html = self.path / PLUGIN / HTML
            if courses is not None:
                from tools.grand_prix.classroom_context import FREE_INDEX, stage_contexts
                choices = []
                indexed = []
                for a, count in enumerate(COUNTS, 1):
                    for v in range(1, count + 1):
                        i = selection(a, v, fps)
                        indexed.append((a, v, i, courses["course_ids"][i]))
                indexed.append((0, 1, FREE_INDEX, courses["free_flight_id"]))
                for a, v, i, identifier in indexed:
                    _, text, perspective = canonical_world(root, i, identifier)
                    adjusted = text.replace(ANCHOR, ANCHOR.replace(" FPS 20 ", f" FPS {fps} "))
                    if adjusted.count(f"FPS {fps} ") != 1:
                        refuse("Modification FPS strictement bornée non vérifiée.")
                    choices.append((a, v, i, identifier, adjusted, perspective))
                self.world, offered = stage_contexts(self.path / "worlds", choices, auto_open_free=False)
                self.html.write_bytes(rewrite_html(root, None, self.token, port, offered).encode("utf-8"))
                return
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
            expected_profile = [] if activity == 8 else [str(activity)]
            if re.findall(r'data-progression-activity="([^"]+)"', html) != expected_profile:
                refuse("Profil pédagogique de session incohérent.")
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


def process_snapshot():
    """Toolhelp process names and parent IDs, not command lines or user data."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(entry)
        if not kernel.Process32FirstW(handle, ctypes.byref(entry)):
            raise ctypes.WinError(ctypes.get_last_error())
        rows = []
        while True:
            rows.append((entry.th32ProcessID, entry.th32ParentProcessID, entry.szExeFile.lower()))
            if not kernel.Process32NextW(handle, ctypes.byref(entry)):
                if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                    raise ctypes.WinError(ctypes.get_last_error())
                return rows
    finally:
        kernel.CloseHandle(handle)


def windows_session_id(pid):
    session = wintypes.DWORD()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(pid, ctypes.byref(session)):
        raise ctypes.WinError()
    return session.value


def assert_no_webots():
    own = windows_session_id(os.getpid())
    for pid, _, name in process_snapshot():
        if name in ("webots.exe", "webotsw.exe", "webots-bin.exe"):
            if windows_session_id(pid) == own:
                refuse("Une instance Webots est déjà ouverte dans votre session. Fermez-la.")


def executable_path(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                 wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return None
        return buffer.value
    finally:
        kernel.CloseHandle(handle)


def controller_census(root, process):
    answer = dict.fromkeys(CONTROLLERS, "observation-unavailable")
    if process is None:
        return answer
    if process.poll() is not None:
        return dict.fromkeys(CONTROLLERS, "engine-exited")
    try:
        rows = process_snapshot()
        engines = [pid for pid, parent, name in rows if parent == process.pid and name == "webots-bin.exe"]
        if len(engines) != 1:
            return dict.fromkeys(CONTROLLERS, "engine-not-observed")
        for key, (name, relative, _) in CONTROLLERS.items():
            found = [pid for pid, parent, exe in rows if parent == engines[0] and exe == name]
            if not found:
                answer[key] = "not-observed"
            elif len(found) != 1 or not (observed := executable_path(found[0])):
                answer[key] = "identity-unavailable"
            elif same_path(observed, root / relative):
                answer[key] = "permanent-process-observed"
            else:
                answer[key] = "unexpected-executable-path"
    except OSError:
        pass
    return answer


def start_failure_detail(native, name):
    """Keep bounded native detail, including R2025a's following warnings."""
    lines = native.splitlines()
    warning = re.compile(rf"^\s*WARNING:\s*{re.escape(name)}:\s*(.+)$", re.IGNORECASE)
    for index, line in enumerate(lines):
        if name.casefold() in line.casefold():
            match = re.search("failed to start:", line, re.IGNORECASE)
            if match:
                suffix = line[match.end():].strip()
                # R2025a prints the attempted command on this line and its
                # explanation on immediately following controller warnings.
                # Prefer the explanation to a quoted executable path (which
                # may disclose a user directory and consume the whole bound).
                details = []
                for following in lines[index + 1:index + 4]:
                    next_warning = warning.match(following)
                    if not next_warning or "failed to start:" in next_warning[1].casefold():
                        break
                    details.append(next_warning[1].strip())
                if details and suffix.startswith('"'):
                    return " | ".join(details)[:512]
                return " | ".join(part for part in [suffix, *details] if part)[:512]
    return None


def classify(native, name, observation):
    if start_failure_detail(native, name) is not None:
        return "failed-to-start"
    escaped = re.escape(name)
    for pattern, category in (
        (rf"(?im)^[^\r\n]*{escaped}[^\r\n]*controller crashed", "crashed"),
        (rf"(?im)^[^\r\n]*{escaped}[^\r\n]*controller exited with status", "exited-with-status"),
        (rf"(?im)^[^\r\n]*{escaped}[^\r\n]*controller exited successfully", "exited-successfully"),
        (rf"(?im)^[^\r\n]*{escaped}[^\r\n]*(controller directory has not been found|could not find the controller directory)|^[^\r\n]*(controller directory has not been found|could not find the controller directory)[^\r\n]*{escaped}", "lookup-failed"),
    ):
        if re.search(pattern, native):
            return category
    return observation


class StartupClock:
    def __init__(self):
        self.samples = {}
        self.invalid = False
        self.timing = False

    def update(self, native):
        self.timing |= bool(re.search(r"(?m)\bGP_ROUTE_CONTROL_TIMING physics_ms=8\b", native))
        for seq, ms in re.findall(r"(?m)\bGP_ROUTE_STARTUP_CLOCK_V1 sample=([0-2]) time_ms=(0|[1-9][0-9]{0,9})\s*$", native):
            seq, ms = int(seq), int(ms)
            if ms % 8 or seq in self.samples and self.samples[seq] != ms:
                self.invalid = True
                continue
            self.samples[seq] = ms
        s = self.samples
        if ((0 in s and 1 in s and s[1] <= s[0])
                or (1 in s and 2 in s and s[2] <= s[1])
                or (0 in s and 2 in s and s[2] - s[0] < 1000)):
            self.invalid = True

    def progress(self, readable, phase):
        if self.invalid:
            return "clock-observation-invalid"
        if 0 in self.samples and 1 in self.samples:
            return "native-clock-progress-observed"
        if readable and 0 in self.samples and phase == "startup-observation":
            return "baseline-observed-no-completed-progress-sample"
        if self.timing:
            return "initialization-marker-reached"
        return "not-established"


def startup_tail(path):
    with path.open("rb") as stream:
        size = stream.seek(0, os.SEEK_END)
        stream.seek(max(0, size - 65536))
        return stream.read(65536).decode("utf-8", errors="replace")


class Journal:
    def __init__(self, root, session, source, index, fps):
        self.root = root
        folder = private_dir(private_dir(local_base(), "WebeeBlocks"), "Startup-R2025a")
        self.path = folder / f"startup-{session.token}.json"
        self.stdout = session.path / "native-stdout.tmp"
        self.stderr = session.path / "native-stderr.tmp"
        self.source = source
        self.index = index
        self.fps = fps
        self.ready = False
        self.clock = StartupClock()
        self.seen = set()
        self.samples = []
        self.browser_process = None

    def observe(self, process, phase):
        # Observation only; a diagnostic failure never changes native state.
        try:
            native, readable = "", True
            try:
                native = startup_tail(self.stdout) + "\n" + startup_tail(self.stderr)
            except OSError:
                readable = False
            self.ready |= bool(re.search(r"(?m)\bWEBEEBLOCKS_RUNTIME_V2 READY\s*$", native))
            self.clock.update(native)
            census = controller_census(self.root, process)
            categories = {}
            start_failure_details = {}
            for key, (_, _, name) in CONTROLLERS.items():
                categories[key] = classify(native, name, census[key])
                if categories[key] == "failed-to-start":
                    detail = start_failure_detail(native, name)
                    if detail:
                        start_failure_details[key] = detail
                if categories[key] == "not-observed" and key in self.seen:
                    categories[key] = "previously-observed-now-absent"
                if census[key] == "permanent-process-observed":
                    self.seen.add(key)
            self.samples.append(dict(utc=datetime.now(timezone.utc).isoformat(), phase=phase,
                **categories, native_log_readable=readable, native_ready_observed=self.ready,
                native_start_failure_details=start_failure_details,
                startup_timing_marker_observed=self.clock.timing,
                simulation_progress=self.clock.progress(readable, phase),
                native_startup_clock_ms=[dict(sample=seq, time_ms=ms)
                                         for seq, ms in sorted(self.clock.samples.items())],
                browser_process_created=self.browser_process is not None,
                browser_process_exit_code=(self.browser_process.poll() if self.browser_process is not None else None),
                browser_ready="not-observed-by-launcher"))
            self.path.write_text(json.dumps(dict(source_sha=self.source, course_index=self.index,
                fps=self.fps, samples=self.samples), indent=2) + "\n", encoding="utf-8")
            if phase == "startup-observation" and not self.ready and self.index is not None:
                print(f"READY natif non observé : pilote={categories['flight']} ; "
                      f"évaluateur={categories['evaluator']}. Cause non établie. Consultez le journal local.")
        except Exception:
            print("Journal de démarrage indisponible : aucune conclusion technique.", file=sys.stderr)


def browser_arguments(name):
    if name not in ("Chrome", "Firefox"):
        refuse("Navigateur invalide.")
    local = local_base()
    relative = ("Google/Chrome/Application/chrome.exe" if name == "Chrome"
                else "Mozilla Firefox/firefox.exe")
    candidates = [os.environ.get("ProgramFiles"), str(local), os.environ.get("ProgramFiles(x86)")]
    exe = next((Path(p) / relative for p in candidates if p and (Path(p) / relative).is_file()), None)
    if exe is None:
        refuse(f"{name} introuvable. Demandez à votre administrateur un navigateur autorisé.")
    if name == "Firefox":
        return [str(exe), "-new-window"]
    args = [str(exe), "--no-first-run", "--no-default-browser-check", "--new-window"]
    for hive, access in registry_values():
        for key in (r"SOFTWARE\Policies\Google\Chrome", r"SOFTWARE\WOW6432Node\Policies\Google\Chrome"):
            present, _ = registry_value(hive, access, key, "UserDataDir")
            if present:
                # Chrome owns interpretation, precedence, access and profile
                # locking for managed profiles (including network paths).
                # Never override, create, probe or clean a policy-owned profile.
                print("Chrome : UserDataDir détecté ; Chrome détermine le profil applicable.", flush=True)
                return args
    profile = private_dir(private_dir(local, "WebeeBlocks"), "Chrome-R2025a")
    with tempfile.NamedTemporaryFile(dir=profile, prefix=".webeeblocks-write-", suffix=".tmp") as probe:
        probe.write(b"probe")
        probe.flush()
    args.insert(1, "--user-data-dir=" + str(profile))
    return args


def find_webots(home):
    homes = [home]
    if os.environ.get("ProgramFiles"):
        homes.append(str(Path(os.environ["ProgramFiles"]) / "Webots"))
    candidates = [Path(p) / "msys64/mingw64/bin/webots.exe" for p in homes if p]
    for name in ("webotsw.exe", "webots.exe"):
        if (path := shutil.which(name)):
            candidates.append(Path(path).with_name("webots.exe"))
    for candidate in candidates:
        if not candidate.is_file():
            continue
        candidate = candidate.resolve()
        if len(candidate.parents) < 4:
            continue
        version_file = candidate.parents[3] / "resources/version.txt"
        if not version_file.is_file() or version_file.read_text(encoding="utf-8").strip() != "R2025a":
            continue
        result = subprocess.run([str(candidate), "--version"], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, check=False)
        if result.returncode == 0 and b"R2025a" in result.stdout:
            return candidate.resolve()
    refuse("Webots R2025a est introuvable. Installez exactement R2025a ou définissez WEBOTS_HOME.")


def webots_port():
    for _ in range(20):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            if 0 < port <= 65525:
                return port
    refuse("Aucun port Webots local utilisable.")


def wait_robot_window(session, requested, process):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        for port in range(requested, requested + 11):
            uri = f"http://127.0.0.1:{port}/robot_windows/{WINDOW}/{HTML}?name=Crazyflie%20WebeeBlocks"
            try:
                with OPENER.open(uri, timeout=0.3) as response:
                    if response.status == 200 and has_token(response.read().decode("utf-8"), session.token):
                        if process.poll() is not None:
                            refuse("Webots terminé avant la Robot Window.")
                        return uri
            except (OSError, UnicodeError):
                pass
        if process.poll() is not None:
            refuse(f"Webots terminé avant la Robot Window (code {process.returncode}).")
        time.sleep(0.1)
    refuse("La Robot Window Webots locale n'est pas devenue accessible à temps.")


def drain_native(stream, target):
    try:
        with stream, target.open("wb") as output:
            while chunk := stream.read1(65536):
                output.write(chunk)
                output.flush()
    except OSError:
        print("Capture native indisponible : diagnostic incomplet.", file=sys.stderr)


def launch(root, source, activity, index, fps, course_id, webots, browser, courses=None):
    assert_no_webots()
    with asset_server(root) as port:
        session = (Session(root, activity, index, fps, course_id, port) if courses is None
                   else Session(root, activity, index, fps, course_id, port, courses))
        journal = None
        try:
            journal = Journal(root, session, source, index, fps)
            print(f"Diagnostic local : {journal.path}")
            env = dict(os.environ, WEBOTS_HOME=str(webots.parents[3]), WEBOTS_EXTRA_PROJECT_PATH=str(root),
                       WEBEEBLOCKS_GP_PYTHON_DIR=str(root / "runtime/python"),
                       WEBEEBLOCKS_GP_STARTUP_CLOCK="1", WEBEEBLOCKS_GP_FPS=str(fps))
            if activity is not None:
                env.update(WEBEEBLOCKS_GP_INDEX=str(index), WEBEEBLOCKS_GP_ACTIVITY=str(activity))
            requested = webots_port()
            print("Si Webots affiche son écran de bienvenue, choisissez vos préférences. "
                  "En cas de délai dépassé, fermez Webots puis relancez.", flush=True)
            # R2025a RedirectIOToConsole preserves FILE_TYPE_PIPE, not disk
            # handles. Drain both concurrently into the existing session logs.
            session.process = subprocess.Popen([str(webots), f"--port={requested}", "--mode=realtime",
                "--stdout", "--stderr", str(session.world)], cwd=session.path,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            drains = []
            for stream, target in ((session.process.stdout, journal.stdout),
                                   (session.process.stderr, journal.stderr)):
                thread = threading.Thread(target=drain_native, args=(stream, target), daemon=True)
                thread.start()
                drains.append(thread)
            try:
                uri = wait_robot_window(session, requested, session.process)
                # Popen success is not a browser READY witness. Retain the
                # process handle for bounded diagnostics (a browser can hand
                # off to an existing instance and exit normally).
                journal.browser_process = subprocess.Popen([*browser, uri], executable=browser[0])
                print("WebeeBlocks démarre. La simulation et Blockly vont s'initialiser automatiquement.")
                clock = time.monotonic()
                samples = [(5, "startup-sample"), (35, "startup-observation")]
                while session.process.poll() is None:
                    if samples and time.monotonic() - clock >= samples[0][0]:
                        journal.observe(session.process, samples.pop(0)[1])
                    time.sleep(0.015)
                for thread in drains:
                    thread.join(timeout=5)
                journal.observe(session.process, "engine-exit")
                if session.process.returncode:
                    refuse(f"Webots s'est terminé avec le code {session.process.returncode}.")
            except BaseException as exc:
                # The failure must be visible while the engine is still
                # open; waiting for normal closure must not hide the cause.
                print(f"Démarrage interrompu : {exc}", file=sys.stderr, flush=True)
                raise
            finally:
                # A failed browser handoff must not stop or delete a live native
                # session. Its bounded observations remain available to the teacher.
                if session.process.poll() is None:
                    print("Webots est encore actif : fermez-le avant de relancer.", file=sys.stderr)
                    journal.observe(session.process, "launcher-failure")
                    # Preserve the live session and its output/asset services until
                    # the user closes Webots normally; do not terminate it here.
                    session.process.wait()
                    for thread in drains:
                        thread.join(timeout=5)
        except BaseException:
            if journal is not None:
                journal.observe(session.process, "launcher-failure")
            raise
        finally:
            session.close()


def main(argv=None):
    if os.name != "nt":
        refuse("Ce lanceur est réservé à Windows.")
    parser = argparse.ArgumentParser()
    parser.add_argument("-Activite", "--activity", type=int, default=0)
    parser.add_argument("-Variante", "--variant", type=int, default=0)
    parser.add_argument("-WebotsHome", "--webots-home", default=os.environ.get("WEBOTS_HOME"))
    parser.add_argument("-Navigateur", "--browser", choices=("Chrome", "Firefox"))
    parser.add_argument("-ValidateOnly", "--validate-only", action="store_true")
    parser.add_argument("--fps", type=int, default=20)
    # Optional redundant index is only an assertion, never a scene selector.
    parser.add_argument("--index", type=int)
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent
    source, courses = verify_package(root)
    # All entry paths use modules from the manifest-verified package only.
    # CPython -I deliberately excludes the script directory.
    sys.path.insert(0, str(root))
    activity = args.activity
    if activity == 0 and not args.validate_only:
        if args.variant or args.index is not None:
            refuse("Un parcours explicite nécessite une activité explicite.")
        assert_controller_resolution(root)
        webots = find_webots(args.webots_home)
        try:
            browser = browser_arguments(args.browser or "Chrome")
        except ValueError as error:
            if args.browser is not None or not str(error).startswith("Chrome introuvable"):
                raise
            browser = browser_arguments("Firefox")
        launch(root, source, None, None, args.fps, None, webots, browser, courses)
        return 0
    if activity == 0:
        refuse("La qualification explicite exige une activité.")
    if not 1 <= activity <= 8:
        refuse("Activité invalide (1 à 8).")
    variant = args.variant
    if variant == 0:
        variant = 1 if COUNTS[activity - 1] == 1 else int(input(
            f"Parcours A{activity} (1 à {COUNTS[activity-1]}, Entrée = 1) : ").strip() or "1")
    index = selection(activity, variant, args.fps, args.index)
    assert_controller_resolution(root)
    webots = find_webots(args.webots_home)
    course_id = courses["course_ids"][index]
    if args.validate_only:
        preflight(root, activity, index, args.fps, course_id)
    else:
        name = args.browser
        if name is None:
            choice = input("Navigateur autorisé : 1 Chrome, 2 Firefox (Entrée = Chrome) : ").strip() or "1"
            if choice not in ("1", "2"):
                refuse("Choix de navigateur invalide.")
            name = "Chrome" if choice == "1" else "Firefox"
        launch(root, source, activity, index, args.fps, course_id, webots, browser_arguments(name))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, EOFError, KeyboardInterrupt) as exc:
        print(f"Démarrage refusé ou interrompu : {exc}", file=sys.stderr)
        sys.exit(1)
