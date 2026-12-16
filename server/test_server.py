"""Run from the server folder: python -m unittest -v test_server.py"""
import importlib
import os
import tempfile
import unittest

_tmp = tempfile.mkdtemp(prefix="exams-test-")
os.environ["DB_PATH"] = os.path.join(_tmp, "exams.db")
os.environ["EXAMS_ADMIN_PIN"] = "secret-pin"
import app as server  # noqa: E402


class ExamsApiTests(unittest.TestCase):
    def setUp(self):
        server.DB_PATH = os.path.join(_tmp, "exams.db")
        server.ADMIN_PIN = "secret-pin"
        importlib.reload(server) if False else None
        # fresh tables
        server.init_db()
        with server.app.app_context():
            conn = server.db()
            conn.execute("DELETE FROM exams")
            conn.commit()
        self.client = server.app.test_client()

    def _post(self, pin="secret-pin", date="2099-01-10"):
        return self.client.post(
            "/api/exams",
            json={
                "date": date,
                "class_names": ["الرابع العلمي أ"],
                "period": 2,
                "subject": "رياضيات",
                "overrides": {"classes": {}},
            },
            headers={"X-Admin-Pin": pin} if pin else {},
        )

    def test_health(self):
        r = self.client.get("/healthz")
        self.assertEqual(r.status_code, 200)

    def test_auth_required_for_post_and_delete(self):
        self.assertEqual(self._post(pin=None).status_code, 401)
        self.assertEqual(self._post(pin="wrong").status_code, 401)
        self.assertEqual(self.client.delete("/api/exams/1").status_code, 401)

    def test_create_get_304_and_delete(self):
        r = self.client.get("/api/exams")
        self.assertEqual(r.status_code, 200)
        v0 = r.get_json()["version"]
        self.assertEqual(r.get_json()["exams"], [])

        # unchanged version -> 304 with empty body
        r304 = self.client.get("/api/exams?version=" + v0)
        self.assertEqual(r304.status_code, 304)
        self.assertEqual(r304.get_data(), b"")

        created = self._post()
        self.assertEqual(created.status_code, 201)
        body = created.get_json()
        exam = body["exam"]
        self.assertEqual(exam["class_names"], ["الرابع العلمي أ"])
        v1 = body["version"]
        self.assertNotEqual(v0, v1)

        listing = self.client.get("/api/exams")
        self.assertEqual(listing.status_code, 200)
        data = listing.get_json()
        self.assertEqual(data["version"], v1)
        self.assertEqual(len(data["exams"]), 1)
        self.assertEqual(data["exams"][0]["overrides"], {"classes": {}})
        self.assertIn("ETag", listing.headers)

        # ETag negotiation
        r304b = self.client.get(
            "/api/exams", headers={"If-None-Match": listing.headers["ETag"]}
        )
        self.assertEqual(r304b.status_code, 304)

        # old version must NOT be 304 after a change
        self.assertEqual(self.client.get("/api/exams?version=" + v0).status_code, 200)

        deleted = self.client.delete(
            "/api/exams/%d" % exam["id"], headers={"X-Admin-Pin": "secret-pin"}
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.get_json()["ok"])
        self.assertEqual(self.client.get("/api/exams").get_json()["exams"], [])
        self.assertEqual(
            self.client.delete(
                "/api/exams/%d" % exam["id"], headers={"X-Admin-Pin": "secret-pin"}
            ).status_code,
            404,
        )

    def test_only_today_and_future_returned(self):
        self.assertEqual(self._post(date="2000-01-01").status_code, 201)
        r = self.client.get("/api/exams")
        self.assertEqual(r.get_json()["exams"], [])

    def test_cors(self):
        pre = self.client.options(
            "/api/exams",
            headers={
                "Origin": "https://natheer13p.github.io",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, x-admin-pin",
            },
        )
        self.assertEqual(pre.status_code, 204)
        self.assertEqual(pre.headers.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("X-Admin-Pin", pre.headers.get("Access-Control-Allow-Headers", ""))
        self.assertIn("POST", pre.headers.get("Access-Control-Allow-Methods", ""))
        got = self.client.get("/api/exams", headers={"Origin": "https://natheer13p.github.io"})
        self.assertEqual(got.headers.get("Access-Control-Allow-Origin"), "*")
        # preflight for delete ids too
        pre2 = self.client.options("/api/exams/5")
        self.assertEqual(pre2.status_code, 204)
        self.assertIn("DELETE", pre2.headers.get("Access-Control-Allow-Methods", ""))

    def test_validation(self):
        bad = self.client.post(
            "/api/exams",
            json={"date": "bad", "class_names": [], "period": 0, "subject": ""},
            headers={"X-Admin-Pin": "secret-pin"},
        )
        self.assertEqual(bad.status_code, 400)


if __name__ == "__main__":
    unittest.main()
