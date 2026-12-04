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

    def tearDown(self):
        server.DB_PATH = self.old_path
        self.tmp.cleanup()

    def request(self, route, payload=None, cookie=""):
        handler = object.__new__(server.Handler)
        handler.path = route
        handler.server = SimpleNamespace(server_port=8765)
        handler.headers = {"Content-Length": str(len(json.dumps(payload).encode())) if payload is not None else "0", "Cookie": cookie}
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
        with sqlite3.connect(catalogue["database_path"]) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM indexed_files WHERE kind='project'").fetchone()[0], 1)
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
        response, _ = self.request(f"/api/production/entries?source_id={source_id}&parent=", cookie=cookie)
        self.assertEqual(response["status"], 403)
        # A fresh Admin install can discover the catalogue on the disk itself.
        server.DB_PATH = Path(self.tmp.name) / "other-admin.sqlite3"
        server.init_db()
        response, imported = self.request("/api/catalogues/import", {"root": str(self.root)})
        self.assertEqual(response["status"], 200)
        self.assertEqual(imported["catalogues"][0]["name"], "Mon émission")


if __name__ == "__main__":
    unittest.main()
