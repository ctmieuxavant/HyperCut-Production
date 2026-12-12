"""Run with: python3 -m unittest discover -s admin -p 'test_*.py'"""
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import server


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_path = server.DB_PATH
        server.DB_PATH = Path(self.tmp.name) / "admin.sqlite3"
        server.SCANS.clear()
        server.SESSIONS.clear()
        server.init_db()
        self.root = Path(self.tmp.name) / "media"
        (self.root / "Emission" / "Rushes").mkdir(parents=True)
        (self.root / "Emission" / "derush.prproj").write_bytes(b"example")
        (self.root / "Emission" / "Adobe Premiere Pro Auto-Save").mkdir()
        (self.root / "Emission" / "Adobe Premiere Pro Auto-Save" / "derush.prproj").write_bytes(b"backup")
        (self.root / "Emission" / "Adobe Premiere Pro Auto-Save" / "derush-2026-12-04_12-00-00.prproj").write_bytes(b"backup")

    def tearDown(self):
        server.DB_PATH = self.old_path
        self.tmp.cleanup()

    def request(self, route, payload=None, cookie="", authorization=""):
        handler = object.__new__(server.Handler)
        handler.path = route
        handler.server = SimpleNamespace(server_port=8765)
        handler.headers = {"Content-Length": str(len(json.dumps(payload).encode())) if payload is not None else "0", "Cookie": cookie, "Authorization": authorization}
        handler.rfile = io.BytesIO(json.dumps(payload).encode() if payload is not None else b"")
        handler.wfile = io.BytesIO()
        headers = {}
        handler.send_response = lambda status: headers.update(status=status)
        handler.send_header = lambda k, v: headers.update({k: v})
        handler.end_headers = lambda: None
        if payload is None:
            handler.do_GET()
        else:
            handler.do_POST()
        return headers, json.loads(handler.wfile.getvalue())

    def test_create_scan_login_and_access(self):
        response, state = self.request("/api/catalogues", {"name": "Mon émission", "root": str(self.root)})
        self.assertEqual(response["status"], 200)
        catalogue = state["catalogues"][0]
        self.assertEqual(catalogue["database_path"], str(self.root.resolve() / "HyperCut" / "catalogue.sqlite3"))
        self.assertTrue(Path(catalogue["database_path"]).exists())
        source_id = state["sources"][0]["id"]
        server.scan_source(source_id)
        self.assertEqual(server.state()["sources"][0]["project_count"], 1)
        self.assertEqual(server.state()["sources"][0]["autosave_count"], 2)
        with sqlite3.connect(catalogue["database_path"]) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM indexed_files WHERE kind='project'").fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT count(*) FROM indexed_files WHERE kind='autosave'").fetchone()[0], 2)
            self.assertEqual(c.execute("SELECT count(*) FROM indexed_files WHERE name='HyperCut'").fetchone()[0], 0)
        _, sign = self.request("/api/production/signup", {"name": "JB", "username": "jb", "password": "mon-mot-de-passe"})
        self.assertIn("Compte créé", sign["message"])
        response, _ = self.request("/api/production/login", {"username": "jb", "password": "mon-mot-de-passe"})
        self.assertEqual(response["status"], 401)
        user = server.state()["users"][0]
        self.request("/api/users", {"id": user["id"], "name": "JB", "username": "jb", "role": "editor", "enabled": True})
        response, _ = self.request("/api/production/login", {"username": "jb", "password": "mon-mot-de-passe"})
        self.assertEqual(response["status"], 200)
        cookie = response["Set-Cookie"].split(";", 1)[0]
        response, locations = self.request("/api/production/catalogues", cookie=cookie)
        self.assertEqual(locations, [])
        self.request("/api/grants", {"user_id": user["id"], "source_id": source_id, "relative_path": "Emission", "access": "read"})
        _, locations = self.request("/api/production/catalogues", cookie=cookie)
        self.assertEqual(locations[0]["access_root"], "Emission")
        response, entries = self.request(f"/api/production/entries?source_id={source_id}&parent=Emission", cookie=cookie)
        self.assertEqual(response["status"], 200)
        self.assertTrue(any(e["name"] == "derush.prproj" for e in entries))
        _, projects = self.request(f"/api/projects?catalogue_id={catalogue['id']}")
        _, autosaves = self.request(f"/api/autosaves?catalogue_id={catalogue['id']}")
        self.assertEqual(len(projects), 1)
        self.assertEqual(len(autosaves), 2)
        response, project = self.request(f"/api/production/project-path?source_id={source_id}&path=Emission/derush.prproj", cookie=cookie)
        self.assertEqual(response["status"], 200)
        self.assertEqual(project["path"], str((self.root / "Emission" / "derush.prproj").resolve()))
        response, _ = self.request(f"/api/production/project-path?source_id={source_id}&path=Emission/Adobe%20Premiere%20Pro%20Auto-Save/derush.prproj", cookie=cookie)
        self.assertEqual(response["status"], 404)
        response, _ = self.request(f"/api/production/project-path?source_id={source_id}&path=../outside.prproj", cookie=cookie)
        self.assertEqual(response["status"], 400)
        allowed = self.request(f"/api/production/media-access?path={self.root}/Emission/derush.prproj", cookie=cookie)[1]
        self.assertTrue(allowed["allowed"])
        denied = self.request(f"/api/production/media-access?path={self.root}/HyperCut/catalogue.sqlite3", cookie=cookie)[1]
        self.assertFalse(denied["allowed"])
        response, _ = self.request(f"/api/production/entries?source_id={source_id}&parent=", cookie=cookie)
        self.assertEqual(response["status"], 403)
        # A fresh Admin install can discover the catalogue on the disk itself.
        server.DB_PATH = Path(self.tmp.name) / "other-admin.sqlite3"
        server.init_db()
        response, imported = self.request("/api/catalogues/import", {"root": str(self.root)})
        self.assertEqual(response["status"], 200)
        self.assertEqual(imported["catalogues"][0]["name"], "Mon émission")

    def test_health_reports_disconnected_source(self):
        _, state = self.request("/api/catalogues", {"name": "Mon émission", "root": str(self.root)})
        self.assertTrue(state["catalogues"][0]["database_online"])
        self.assertTrue(state["sources"][0]["online"])
        self.root.rename(self.root.with_name("unplugged"))
        current = server.state()
        self.assertFalse(current["catalogues"][0]["database_online"])
        self.assertFalse(current["sources"][0]["online"])

    def test_project_symlink_cannot_escape_grant(self):
        _, state = self.request("/api/catalogues", {"name": "Mon émission", "root": str(self.root)})
        source_id = state["sources"][0]["id"]
        server.scan_source(source_id)
        outside = Path(self.tmp.name) / "outside.prproj"
        outside.write_text("outside")
        (self.root / "Emission" / "derush.prproj").unlink()
        (self.root / "Emission" / "derush.prproj").symlink_to(outside)
        self.request("/api/production/signup", {"name": "JB", "username": "jb", "password": "mon-mot-de-passe"})
        user = server.state()["users"][0]
        self.request("/api/users", {"id": user["id"], "name": "JB", "username": "jb", "role": "editor", "enabled": True})
        cookie = self.request("/api/production/login", {"username": "jb", "password": "mon-mot-de-passe"})[0]["Set-Cookie"].split(";", 1)[0]
        self.request("/api/grants", {"user_id": user["id"], "source_id": source_id, "relative_path": "Emission", "access": "read"})
        response, _ = self.request(f"/api/production/project-path?source_id={source_id}&path=Emission/derush.prproj", cookie=cookie)
        self.assertEqual(response["status"], 404)


if __name__ == "__main__":
    unittest.main()
