"""Admin HyperCut: local catalogue and management UI, standard library only."""

import json
import os
import sqlite3
import sys
import threading
import webbrowser
import hashlib
import hmac
import secrets
import time
import subprocess
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse, quote
from http.cookies import SimpleCookie

HERE = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "HyperCut Production" if os.name == "nt" else Path.home() / "Library" / "Application Support" / "HyperCut Production"
DATA_DIR = Path(os.environ.get("HYPERCUT_DATA_DIR", str(DEFAULT_DATA_DIR))).expanduser()
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "admin.sqlite3"
SCANS = {}
SCAN_LOCK = threading.Lock()
SESSIONS = {}
PROJECT_EXT = {".prproj", ".prodset", ".aep"}
MEDIA_EXT = {".mov", ".mp4", ".mxf", ".wav", ".mp3", ".aif", ".aiff", ".braw", ".r3d", ".ari", ".mkv", ".jpg", ".png", ".tif"}


def entry_kind(relative_path, is_folder):
    if is_folder:
        return "folder"
    path = Path(relative_path)
    if path.suffix.lower() in PROJECT_EXT:
        # Premiere also writes an emergency backup with the *same* filename as
        # the project. Its parent folder, not a timestamp suffix, is decisive.
        parents = {part.lower().replace(" ", "").replace("-", "").replace("_", "") for part in path.parts[:-1]}
        return "autosave" if parents & {"autosave", "premiereproautosave", "adobepremiereproautosave", "recoveryprojects"} else "project"
    return "media" if path.suffix.lower() in MEDIA_EXT else "file"


def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS catalogues (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
            root TEXT, database_path TEXT);
        CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY, catalogue_id INTEGER NOT NULL REFERENCES catalogues(id) ON DELETE CASCADE,
            label TEXT NOT NULL, root TEXT NOT NULL UNIQUE, scanned_at TEXT, scan_error TEXT);
        CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            relative_path TEXT NOT NULL, parent_path TEXT NOT NULL, name TEXT NOT NULL,
            kind TEXT NOT NULL, size INTEGER, mtime REAL,
            UNIQUE(source_id, relative_path));
        CREATE INDEX IF NOT EXISTS entries_parent ON entries(source_id, parent_path);
        CREATE INDEX IF NOT EXISTS entries_kind ON entries(kind);
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, username TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL CHECK(role IN ('admin','editor','viewer')),
            enabled INTEGER NOT NULL DEFAULT 1, password_hash TEXT);
        CREATE TABLE IF NOT EXISTS grants (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
            relative_path TEXT NOT NULL, access TEXT NOT NULL CHECK(access IN ('read','write')),
            UNIQUE(user_id, source_id, relative_path));
        """)
        # Migrate databases created by the first prototype without deleting their index.
        for table, field in (("catalogues", "root TEXT"), ("catalogues", "database_path TEXT"), ("users", "password_hash TEXT")):
            if field.split()[0] not in {r[1] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {field}")


def password_hash(password):
    if len(password) < 10:
        raise ValueError("Le mot de passe doit comporter au moins 10 caractères")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310000)
    return f"pbkdf2_sha256$310000${salt.hex()}${digest.hex()}"


def verify_password(password, encoded):
    if not encoded:
        return False
    try:
        _, iterations, salt, digest = encoded.split("$")
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(actual, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


def catalogue_file(root):
    return Path(root) / "HyperCut" / "catalogue.sqlite3"


def create_catalogue_file(root, name):
    path = catalogue_file(root)
    path.parent.mkdir(exist_ok=True)
    with sqlite3.connect(path) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS info (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS indexed_files (
            source_root TEXT NOT NULL, relative_path TEXT NOT NULL, parent_path TEXT NOT NULL,
            name TEXT NOT NULL, kind TEXT NOT NULL, size INTEGER, mtime REAL,
            PRIMARY KEY(source_root, relative_path));
        CREATE INDEX IF NOT EXISTS indexed_parent ON indexed_files(source_root,parent_path);
        """)
        existing = c.execute("SELECT value FROM info WHERE key='catalogue_name'").fetchone()
        if existing and existing[0] != name:
            raise ValueError("Un catalogue HyperCut différent existe déjà ici")
        c.execute("INSERT OR REPLACE INTO info VALUES ('catalogue_name',?)", (name,))
    return str(path)


def choose_directory():
    if sys.platform == "darwin":
        command = ["osascript", "-e", 'POSIX path of (choose folder with prompt "Choisir un dossier HyperCut")']
    elif os.name == "nt":
        command = ["powershell", "-NoProfile", "-STA", "-Command", "Add-Type -AssemblyName System.Windows.Forms; $d=New-Object System.Windows.Forms.FolderBrowserDialog; if($d.ShowDialog() -eq 'OK'){$d.SelectedPath}"]
    else:
        raise ValueError("Sélection automatique indisponible sur ce système : saisir le chemin")
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise ValueError("Sélection annulée")
    return result.stdout.strip()


def rows(c, sql, args=()):
    return [dict(row) for row in c.execute(sql, args)]


def state():
    with db() as c:
        catalogues = rows(c, "SELECT * FROM catalogues ORDER BY name")
        sources = rows(c, """SELECT s.*, (SELECT count(*) FROM entries e WHERE e.source_id=s.id) entry_count,
                (SELECT count(*) FROM entries e WHERE e.source_id=s.id AND e.kind='project') project_count
                ,(SELECT count(*) FROM entries e WHERE e.source_id=s.id AND e.kind='autosave') autosave_count
                FROM sources s ORDER BY s.label""")
        for catalogue in catalogues:
            catalogue["database_online"] = Path(catalogue["database_path"]).is_file() if catalogue["database_path"] else None
        for source in sources:
            source["online"] = Path(source["root"]).is_dir()
        return {
            "catalogues": catalogues,
            "sources": sources,
            "users": rows(c, "SELECT id,name,username,role,enabled, password_hash IS NOT NULL AS has_password FROM users ORDER BY name"),
            "grants": rows(c, "SELECT * FROM grants ORDER BY user_id, source_id, relative_path"),
            "scans": dict(SCANS),
        }


def relative_path(value):
    value = str(value or "").replace("\\", "/").strip("/")
    if value in ("", "."):
        return ""
    if any(part in ("", ".", "..") for part in value.split("/")):
        raise ValueError("Chemin relatif invalide")
    return value


def scan_source(source_id):
    try:
        with db() as c:
            source = c.execute("SELECT s.root,c.database_path,c.root AS catalogue_root FROM sources s JOIN catalogues c ON c.id=s.catalogue_id WHERE s.id=?", (source_id,)).fetchone()
            if not source:
                return
            root = Path(source["root"])
            if not root.is_dir():
                raise OSError("Disque ou dossier indisponible")
            # Stage results in a temporary table: an interrupted scan leaves the previous index intact.
            c.execute("CREATE TEMP TABLE staged (relative_path TEXT, parent_path TEXT, name TEXT, kind TEXT, size INTEGER, mtime REAL)")
            count = 0
            for folder, dirs, files in os.walk(root, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(e)):
                dirs[:] = [d for d in dirs if not Path(folder, d).is_symlink()]
                if source["catalogue_root"] and root == Path(source["catalogue_root"]) and Path(folder) == root:
                    dirs[:] = [d for d in dirs if d != "HyperCut"]
                parent = Path(folder).relative_to(root).as_posix()
                parent = "" if parent == "." else parent
                for name, kind in [(d, "folder") for d in dirs] + [(f, "file") for f in files]:
                    path = Path(folder, name)
                    if path.is_symlink():
                        continue
                    try:
                        stat = path.stat()
                    except OSError:
                        continue
                    rel = f"{parent}/{name}" if parent else name
                    category = entry_kind(rel, kind == "folder")
                    c.execute("INSERT INTO staged VALUES (?,?,?,?,?,?)", (rel, parent, name, category, stat.st_size if kind == "file" else None, stat.st_mtime))
                    count += 1
                    if count % 500 == 0:
                        with SCAN_LOCK:
                            SCANS[source_id] = {"status": "running", "count": count}
            c.execute("DELETE FROM entries WHERE source_id=?", (source_id,))
            c.execute("INSERT INTO entries(source_id,relative_path,parent_path,name,kind,size,mtime) SELECT ?,relative_path,parent_path,name,kind,size,mtime FROM staged", (source_id,))
            c.execute("UPDATE sources SET scanned_at=?, scan_error=NULL WHERE id=?", (datetime.now(timezone.utc).isoformat(), source_id))
            if source["database_path"]:
                with sqlite3.connect(source["database_path"]) as catalogue:
                    catalogue.execute("DELETE FROM indexed_files WHERE source_root=?", (str(root),))
                    catalogue.executemany("INSERT INTO indexed_files VALUES (?,?,?,?,?,?,?)", (
                        (str(root), r[0], r[1], r[2], r[3], r[4], r[5]) for r in c.execute("SELECT relative_path,parent_path,name,kind,size,mtime FROM staged")))
        with SCAN_LOCK:
            SCANS[source_id] = {"status": "done", "count": count}
    except Exception as exc:
        with db() as c:
            c.execute("UPDATE sources SET scan_error=? WHERE id=?", (str(exc), source_id))
        with SCAN_LOCK:
            SCANS[source_id] = {"status": "error", "message": str(exc)}


class Handler(BaseHTTPRequestHandler):
    def respond(self, obj, status=200, cookie=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def current_user(self):
        authorization = self.headers.get("Authorization", "")
        bearer = authorization[7:] if authorization.startswith("Bearer ") else ""
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
            token = bearer or (cookies.get("hypercut_session").value if cookies.get("hypercut_session") else "")
        except Exception:
            return None
        session = SESSIONS.get(token)
        if not session or session[1] < time.time():
            return None
        with db() as c:
            row = c.execute("SELECT id,name,username,role FROM users WHERE id=? AND enabled=1 AND password_hash IS NOT NULL", (session[0],)).fetchone()
        return dict(row) if row else None

    def authorized_source(self, user_id, source_id, path=""):
        with db() as c:
            grants = rows(c, "SELECT relative_path FROM grants WHERE user_id=? AND source_id=?", (user_id, source_id))
        return any(not g["relative_path"] or path == g["relative_path"] or path.startswith(g["relative_path"] + "/") for g in grants)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/production/me":
            user = self.current_user()
            return self.respond({"user": user}, 200 if user else 401)
        if url.path == "/api/production/catalogues":
            user = self.current_user()
            if not user:
                return self.respond({"error": "Connexion requise"}, 401)
            with db() as c:
                return self.respond(rows(c, """SELECT DISTINCT c.id,c.name,s.id AS source_id,s.label,g.relative_path AS access_root,g.access
                    FROM catalogues c JOIN sources s ON s.catalogue_id=c.id
                    JOIN grants g ON g.source_id=s.id WHERE g.user_id=? ORDER BY c.name,s.label""", (user["id"],)))
        if url.path == "/api/production/entries":
            user = self.current_user()
            if not user:
                return self.respond({"error": "Connexion requise"}, 401)
            try:
                q = parse_qs(url.query)
                source_id = int(q.get("source_id", [0])[0])
                parent = relative_path(q.get("parent", [""])[0])
                if not self.authorized_source(user["id"], source_id, parent):
                    return self.respond({"error": "Accès refusé"}, 403)
                with db() as c:
                    return self.respond(rows(c, "SELECT relative_path,name,kind FROM entries WHERE source_id=? AND parent_path=? ORDER BY CASE WHEN kind='folder' THEN 0 ELSE 1 END,name COLLATE NOCASE LIMIT 500", (source_id, parent)))
            except ValueError as exc:
                return self.respond({"error": str(exc)}, 400)
        if url.path == "/api/production/project-path":
            user = self.current_user()
            if not user:
                return self.respond({"error": "Connexion requise"}, 401)
            try:
                q = parse_qs(url.query)
                source_id = int(q.get("source_id", [0])[0])
                path = relative_path(q.get("path", [""])[0])
                if not path or not self.authorized_source(user["id"], source_id, path):
                    return self.respond({"error": "Accès refusé"}, 403)
                with db() as c:
                    entry = c.execute("SELECT 1 FROM entries WHERE source_id=? AND relative_path=? AND kind='project'", (source_id, path)).fetchone()
                    source = c.execute("SELECT root FROM sources WHERE id=?", (source_id,)).fetchone()
                if not entry or not source or Path(path).suffix.lower() != ".prproj":
                    return self.respond({"error": "Projet Premiere absent de l’index"}, 404)
                root = Path(source["root"]).resolve(strict=True)
                target = (root / path).resolve(strict=True)
                if not target.is_relative_to(root) or not target.is_file():
                    return self.respond({"error": "Projet indisponible"}, 404)
                return self.respond({"path": str(target), "name": target.name})
            except (ValueError, OSError) as exc:
                return self.respond({"error": str(exc)}, 400)
        if url.path == "/api/production/media-access":
            user = self.current_user()
            if not user:
                return self.respond({"error": "Connexion requise"}, 401)
            try:
                media = Path(parse_qs(url.query).get("path", [""])[0]).resolve(strict=True)
                if not media.is_file():
                    return self.respond({"allowed": False})
                with db() as c:
                    grants = rows(c, "SELECT s.root,g.relative_path FROM grants g JOIN sources s ON s.id=g.source_id WHERE g.user_id=?", (user["id"],))
                for grant in grants:
                    permitted = (Path(grant["root"]) / grant["relative_path"]).resolve()
                    if media.is_relative_to(permitted):
                        return self.respond({"allowed": True})
                return self.respond({"allowed": False})
            except (ValueError, OSError):
                return self.respond({"allowed": False})
        if url.path == "/api/state":
            return self.respond(state())
        if url.path == "/api/entries":
            q = parse_qs(url.query)
            source_id = int(q.get("source_id", [0])[0])
            parent = relative_path(q.get("parent", [""])[0])
            with db() as c:
                return self.respond(rows(c, "SELECT relative_path,name,kind,size FROM entries WHERE source_id=? AND parent_path=? ORDER BY CASE WHEN kind='folder' THEN 0 ELSE 1 END,name COLLATE NOCASE LIMIT 500", (source_id, parent)))
        if url.path == "/api/projects":
            catalogue_id = int(parse_qs(url.query).get("catalogue_id", [0])[0])
            with db() as c:
                return self.respond(rows(c, "SELECT e.relative_path,e.name,e.source_id,s.label FROM entries e JOIN sources s ON s.id=e.source_id WHERE s.catalogue_id=? AND e.kind='project' ORDER BY e.name COLLATE NOCASE LIMIT 1000", (catalogue_id,)))
        if url.path == "/api/autosaves":
            catalogue_id = int(parse_qs(url.query).get("catalogue_id", [0])[0])
            with db() as c:
                return self.respond(rows(c, "SELECT e.relative_path,e.name,e.source_id,s.label FROM entries e JOIN sources s ON s.id=e.source_id WHERE s.catalogue_id=? AND e.kind='autosave' ORDER BY e.mtime DESC LIMIT 1000", (catalogue_id,)))
        asset = "production.html" if url.path == "/production" else "index.html" if url.path == "/" else url.path.removeprefix("/")
        target = HERE / "static" / asset
        if target.parent != HERE / "static" or not target.is_file():
            return self.send_error(404)
        mime = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}.get(target.suffix, "text/plain")
        content = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        if origin and origin != f"http://127.0.0.1:{self.server.server_port}":
            return self.respond({"error": "Origine refusée"}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > 65536:
                raise ValueError("Requête trop grande")
            data = json.loads(self.rfile.read(length))
            route = urlparse(self.path).path
            if route == "/api/choose-directory":
                return self.respond({"path": choose_directory()})
            if route == "/api/production/login":
                username = str(data.get("username", "")).strip()
                with db() as c:
                    user = c.execute("SELECT id,password_hash FROM users WHERE username=? AND enabled=1", (username,)).fetchone()
                if not user or not verify_password(str(data.get("password", "")), user["password_hash"]):
                    return self.respond({"error": "Identifiant ou mot de passe invalide"}, 401)
                token = secrets.token_urlsafe(32)
                SESSIONS[token] = (user["id"], time.time() + 8 * 3600)
                result = {"ok": True}
                if self.headers.get("X-HyperCut-Client") == "uxp" and not origin:
                    result["token"] = token
                return self.respond(result, cookie=f"hypercut_session={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800")
            if route == "/api/production/logout":
                cookies = SimpleCookie()
                cookies.load(self.headers.get("Cookie", ""))
                token = self.headers.get("Authorization", "")
                if token.startswith("Bearer "):
                    SESSIONS.pop(token[7:], None)
                if cookies.get("hypercut_session"):
                    SESSIONS.pop(cookies["hypercut_session"].value, None)
                return self.respond({"ok": True}, cookie="hypercut_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")
            if route == "/api/production/signup":
                name = str(data.get("name", "")).strip()
                username = str(data.get("username", "")).strip()
                if not name or not username:
                    raise ValueError("Nom et identifiant requis")
                digest = password_hash(str(data.get("password", "")))
                with db() as c:
                    c.execute("INSERT INTO users(name,username,role,enabled,password_hash) VALUES (?,?,'viewer',0,?)", (name, username, digest))
                return self.respond({"message": "Compte créé. Un administrateur doit l'activer et lui attribuer un accès."})
            with db() as c:
                if route == "/api/catalogues":
                    name = str(data.get("name", "")).strip()
                    if not name:
                        raise ValueError("Nom requis")
                    root_text = str(data.get("root", "")).strip()
                    if not root_text:
                        raise ValueError("Renseigner l'emplacement de la base")
                    root = Path(root_text).expanduser().resolve(strict=True)
                    if not root.is_dir():
                        raise ValueError("L'emplacement doit être un dossier accessible")
                    if c.execute("SELECT 1 FROM sources WHERE root=?", (str(root),)).fetchone():
                        raise ValueError("Cet emplacement est déjà utilisé par une base")
                    if c.execute("SELECT 1 FROM catalogues WHERE name=?", (name,)).fetchone():
                        raise ValueError("Ce nom de base existe déjà")
                    database_path = create_catalogue_file(root, name)
                    cursor = c.execute("INSERT INTO catalogues(name,created_at,root,database_path) VALUES (?,?,?,?)", (name, datetime.now(timezone.utc).isoformat(), str(root), database_path))
                    c.execute("INSERT INTO sources(catalogue_id,label,root) VALUES (?,?,?)", (cursor.lastrowid, root.name or name, str(root)))
                elif route == "/api/catalogues/import":
                    root_text = str(data.get("root", "")).strip()
                    if not root_text:
                        raise ValueError("Renseigner l'emplacement de la base existante")
                    root = Path(root_text).expanduser().resolve(strict=True)
                    path = catalogue_file(root)
                    if not path.is_file():
                        raise ValueError("Aucun fichier HyperCut/catalogue.sqlite3 à cet emplacement")
                    with sqlite3.connect(f"file:{quote(path.as_posix(), safe='/')}?mode=ro", uri=True) as catalog:
                        row = catalog.execute("SELECT value FROM info WHERE key='catalogue_name'").fetchone()
                        if not row:
                            raise ValueError("Base HyperCut invalide")
                        name = row[0]
                    cursor = c.execute("INSERT INTO catalogues(name,created_at,root,database_path) VALUES (?,?,?,?)", (name, datetime.now(timezone.utc).isoformat(), str(root), str(path)))
                    c.execute("INSERT INTO sources(catalogue_id,label,root) VALUES (?,?,?)", (cursor.lastrowid, root.name or name, str(root)))
                elif route == "/api/sources":
                    if not str(data.get("root", "")).strip():
                        raise ValueError("Chemin requis")
                    root = Path(str(data["root"])).expanduser().resolve(strict=True)
                    if not root.is_dir():
                        raise ValueError("Choisir un dossier ou un disque accessible")
                    catalogue_id = int(data["catalogue_id"])
                    c.execute("INSERT INTO sources(catalogue_id,label,root) VALUES (?,?,?)", (catalogue_id, str(data.get("label") or root.name).strip(), str(root)))
                elif route == "/api/scan":
                    source_id = int(data["source_id"])
                    if not c.execute("SELECT 1 FROM sources WHERE id=?", (source_id,)).fetchone():
                        raise ValueError("Source inconnue")
                    with SCAN_LOCK:
                        if SCANS.get(source_id, {}).get("status") == "running":
                            raise ValueError("Scan déjà en cours")
                        SCANS[source_id] = {"status": "running", "count": 0}
                    threading.Thread(target=scan_source, args=(source_id,), daemon=True).start()
                elif route == "/api/users":
                    user_id = data.get("id")
                    name, username, role = (str(data.get(k, "")).strip() for k in ("name", "username", "role"))
                    if not name or not username or role not in ("admin", "editor", "viewer"):
                        raise ValueError("Nom, identifiant et rôle valides requis")
                    digest = password_hash(str(data["password"])) if data.get("password") else None
                    if user_id:
                        c.execute("UPDATE users SET name=?,username=?,role=?,enabled=?,password_hash=COALESCE(?,password_hash) WHERE id=?", (name, username, role, int(bool(data.get("enabled", True))), digest, int(user_id)))
                    else:
                        if not digest:
                            raise ValueError("Mot de passe requis pour un nouvel utilisateur")
                        c.execute("INSERT INTO users(name,username,role,password_hash) VALUES (?,?,?,?)", (name, username, role, digest))
                elif route == "/api/grants":
                    user_id, source_id = int(data["user_id"]), int(data["source_id"])
                    path, access = relative_path(data.get("relative_path", "")), data.get("access")
                    if access not in ("read", "write"):
                        raise ValueError("Droit invalide")
                    if path and not c.execute("SELECT 1 FROM entries WHERE source_id=? AND relative_path=? AND kind='folder'", (source_id, path)).fetchone():
                        raise ValueError("Ce dossier n'est pas dans l'index : lancer un scan")
                    c.execute("INSERT INTO grants(user_id,source_id,relative_path,access) VALUES (?,?,?,?) ON CONFLICT(user_id,source_id,relative_path) DO UPDATE SET access=excluded.access", (user_id, source_id, path, access))
                elif route == "/api/grants/remove":
                    c.execute("DELETE FROM grants WHERE id=?", (int(data["id"]),))
                else:
                    return self.respond({"error": "Route inconnue"}, 404)
            self.respond(state())
        except (ValueError, KeyError, sqlite3.IntegrityError, OSError) as exc:
            self.respond({"error": str(exc)}, 400)


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("HYPERCUT_PORT", "8765"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    address = f"http://127.0.0.1:{port}"
    print(f"Admin HyperCut : {address}\nBase : {DB_PATH}", flush=True)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.5, lambda: webbrowser.open(address)).start()
    server.serve_forever()
