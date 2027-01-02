"""Hosted contracts using disposable databases, HTTPS test clients and a private store double."""

import os
import secrets
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import make_app
from backend.archive import Archive
from backend.cloud import Hosted, application
from backend.db import transaction
from tests.test_api import OWNER, ApiCase

HOST = "erp.example.org"
ORIGIN = "https://" + HOST


def environment():
    return dict(ENTERPRISEOS_HOST=HOST,
                DATABASE_URL="postgres://test:example@db.example.org/test?sslmode=require",
                ENTERPRISEOS_SETUP_KEY=secrets.token_urlsafe(32),
                CRON_SECRET=secrets.token_urlsafe(32))


class PrivateStore:
    def __init__(self):
        self.objects = {}

    def put_blob(self, path, body, *, access, add_random_suffix):
        if access != "private" or add_random_suffix or path in self.objects:
            raise ValueError("Unsafe upload")
        self.objects[path] = body

    def get_blob(self, path, *, access):
        if access != "private":
            raise ValueError("Unsafe download")
        return SimpleNamespace(body=self.objects[path])

    def query_blobs(self, prefix):
        return [SimpleNamespace(pathname=k, size=len(v))
                for k, v in self.objects.items() if k.startswith(prefix)]

    def delete_blob(self, keys):
        for key in keys:
            del self.objects[key]


class Configuration(unittest.TestCase):
    def test_required_configuration_and_redaction(self):
        env = environment()
        for key, value in [
            ("DATABASE_URL", "sqlite:///oops.db"), ("DATABASE_URL", ""),
            ("DATABASE_URL", "postgres://a:b@db.example.org/x?sslmode=disable"),
            ("DATABASE_URL", "postgres://a:b@db.example.org/x?host=other"),
            ("ENTERPRISEOS_HOST", "*.example.org"), ("ENTERPRISEOS_HOST", ORIGIN),
            ("ENTERPRISEOS_SETUP_KEY", "test"), ("ENTERPRISEOS_DEMO", "1"),
            ("CRON_SECRET", env["ENTERPRISEOS_SETUP_KEY"]),
        ]:
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                Hosted.read({**env, key: value})
        settings = Hosted.read(env)
        self.assertEqual(settings.database.drivername, "postgresql+psycopg")
        self.assertEqual(settings.database.query["sslmode"], "verify-full")
        for key in ("CRON_SECRET", "DATABASE_URL", "ENTERPRISEOS_SETUP_KEY"):
            self.assertNotIn(env[key], repr(settings))
        with patch.dict(os.environ, {**env, "VERCEL_ENV": "preview"}):
            with self.assertRaises(RuntimeError):
                application()

    def test_owner_claim_requires_the_deployment_code(self):
        with tempfile.TemporaryDirectory() as folder:
            url = "sqlite:///" + (Path(folder) / "test.db").as_posix()
            settings = replace(Hosted.read(environment()), database=url)
            with TestClient(make_app(hosted=settings), base_url=ORIGIN) as client:
                client.headers["origin"] = ORIGIN
                status = client.get("/api/auth/session").json()
                self.assertEqual(status, dict(setup=True, user=None, hosted=True))
                registration = dict(**OWNER, name="Hosted owner", company="Cloud Works")
                post = lambda code: client.post("/api/auth/register", json={**registration, "code": code})
                self.assertEqual(post("invalid").status_code, 403)
                self.assertEqual(post(settings.setup).status_code, 201)
                self.assertEqual(post(settings.setup).status_code, 409)
                self.assertEqual(client.get("/api/workspace").json()["products"], [])
                self.assertFalse(client.get("/api/backups").json()["enabled"])
                result = client.get("/api/cron/backup",
                                    headers={"Authorization": "Bearer " + settings.cron})
                self.assertEqual(result.status_code, 503)


class HostedTests(ApiCase):
    def setUp(self):
        super().setUp()
        self.settings = replace(Hosted.read(environment()), database=self.url)
        self.server = make_app(hosted=self.settings)
        self.client = self.enterContext(TestClient(self.server, base_url=ORIGIN))
        self.client.headers["origin"] = ORIGIN
        self.storage = PrivateStore()
        self.server.state.archive = Archive(self.storage)

    def login(self):
        result = self.client.post("/api/auth/login", json=OWNER)
        self.assertEqual(result.status_code, 200, result.text)
        return result

    def test_secure_sessions_and_exact_origin(self):
        for origin in ("null", "https://other.example.org", "http://" + HOST):
            result = self.client.post("/api/auth/login", json=OWNER, headers={"origin": origin})
            self.assertEqual(result.status_code, 403)
        del self.client.headers["origin"]
        self.assertEqual(self.client.post("/api/auth/login", json=OWNER).status_code, 403)
        self.client.headers["origin"] = ORIGIN
        self.assertEqual(self.client.get("/api/workspace").status_code, 401)
        self.assertEqual(self.client.get("/api/health", headers={"host": "other.example.org"}).status_code, 400)
        for path in ("/api/docs", "/openapi.json", "/preview.html"):
            self.assertEqual(self.client.get(path).status_code, 404)
        login = self.login()
        cookie = login.headers["set-cookie"].lower()
        for flag in ["secure", "httponly", "samesite=strict", "path=/api"]:
            self.assertIn(flag, cookie)
        self.assertIn("strict-transport-security", login.headers)
        self.assertEqual(login.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/api/workspace").status_code, 200)
        self.assertEqual(self.client.get("/api/workspace",
                         headers={"x-workspace": "wrong:home"}).status_code, 409)
        self.client.post("/api/auth/logout", json={})
        self.assertEqual(self.client.get("/api/workspace").status_code, 401)

    def test_shared_authentication_limit_across_workers(self):
        with TestClient(make_app(hosted=self.settings), base_url=ORIGIN) as other:
            other.headers["origin"] = ORIGIN
            for i in range(9):
                result = (other if i % 2 else self.client).post(
                    "/api/auth/register",
                    json=dict(**OWNER, name="Test", company="Demo", code="invalid"))
                self.assertEqual(result.status_code, 429 if i == 8 else 409)
            self.assertEqual(result.headers["retry-after"], "60")

    def test_encrypted_daily_backup_and_tamper_detection(self):
        endpoint = "/api/cron/backup"
        self.assertEqual(self.client.get(endpoint).status_code, 401)
        headers = {"authorization": "Bearer " + self.settings.cron}
        for state in ("saved", "skipped"):
            response = self.client.get(endpoint, headers=headers)
            self.assertEqual(response.json(), {"status": state})
        self.assertEqual(len(self.storage.objects), 2)
        self.assertEqual(self.client.get("/api/backups").status_code, 401)
        self.login()
        saved = self.client.get("/api/backups").json()["files"][0]["name"]
        document = {"name": saved, "company": "home"}
        verify = lambda: self.client.post("/api/backups/verify", json=document)
        self.assertTrue(verify().json()["includes_company"])
        self.assertTrue(self.client.get("/api/company-check").json()["backup_enabled"])
        remote = next(k for k in self.storage.objects if k.endswith(".eos"))
        self.assertNotIn(b"SQLite format", self.storage.objects[remote])
        self.storage.objects[remote] += b"corrupt"
        self.assertEqual(verify().status_code, 409)
        self.assertEqual(self.client.post("/api/backups", json={}).status_code, 201)
        with patch.object(self.storage, "query_blobs", side_effect=ValueError("provider data")):
            response = self.client.get("/api/backups")
            self.assertTrue(response.json()["error"])
            self.assertNotIn("provider data", response.text)
            self.assertEqual(self.client.get(endpoint, headers=headers).status_code, 503)

    def test_concurrent_reader_sessions(self):
        self.login()
        with ThreadPoolExecutor(max_workers=4) as workers:
            def read(_):
                return self.client.get("/api/workspace").json()["user"]["login"]
            self.assertEqual(list(workers.map(read, range(12))), [OWNER["login"]] * 12)
        with transaction(self.server.state.db) as conn:
            self.assertTrue(conn.exec_driver_sql("SELECT 1").scalar())
