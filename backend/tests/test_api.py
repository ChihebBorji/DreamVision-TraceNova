import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from backend.app.main import create_app


class DreamVisionTests(unittest.TestCase):

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.db = Path(self.temp.name) / "test.sqlite3"
        self.client = TestClient(create_app(self.db))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()

    def test_health(self):
        response = self.client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["database"], "connected")

    def test_empty_gallery(self):
        response = self.client.get("/api/v1/dreams")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_create_dream(self):
        response = self.client.post(
            "/api/v1/dreams",
            json={"theme": "space"},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["simulated"], 1)

        gallery = self.client.get("/api/v1/dreams").json()
        self.assertEqual(len(gallery), 1)

    def test_invalid_theme(self):
        response = self.client.post(
            "/api/v1/dreams",
            json={"theme": "invalid"},
        )
        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()