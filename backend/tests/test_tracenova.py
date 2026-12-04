import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.app.main import create_app


class TraceNovaTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.log = self.root / 'events.jsonl'
        self.app = create_app(self.root / 'test.sqlite3', log_path=self.log, demo_enabled=True)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def events(self, trace=None):
        rows = [json.loads(line) for line in self.log.read_text(encoding='utf-8').splitlines()]
        return [r for r in rows if trace is None or r['trace_id'] == trace]

    def test_trace_on_success_and_unique(self):
        a = self.client.get('/api/v1/health', headers={'X-Trace-ID': 'forged'})
        b = self.client.get('/api/v1/dreams')
        self.assertEqual(a.status_code, 200)
        self.assertRegex(a.headers['X-Trace-ID'], r'^[0-9a-f]{32}$')
        self.assertNotEqual(a.headers['X-Trace-ID'], b.headers['X-Trace-ID'])
        self.assertEqual(self.events(a.headers['X-Trace-ID'])[0]['level'], 'INFO')

    def test_validation_and_not_found_no_sensitive_content(self):
        secret = 'SECRET-MUST-NOT-APPEAR'
        a = self.client.post('/api/v1/dreams?token='+secret, json={'theme': secret}, headers={'Authorization': secret})
        b = self.client.get('/'+secret)
        self.assertEqual(a.status_code, 422)
        self.assertEqual(b.status_code, 404)
        self.assertEqual(self.events(a.headers['X-Trace-ID'])[0]['error_code'], 'HTTP_422')
        self.assertEqual(self.events(b.headers['X-Trace-ID'])[0]['error_code'], 'HTTP_404')
        self.assertNotIn(secret, self.log.read_text(encoding='utf-8'))

    def test_actual_database_failure_and_correlation(self):
        self.client.post('/api/v1/dreams', json={'theme': 'space'})
        before = self.client.get('/api/v1/dreams').json()
        r = self.client.post('/api/v1/demo/sql-error')
        self.assertEqual(r.status_code, 500)
        trace = r.headers['X-Trace-ID']
        self.assertEqual(r.json()['trace_id'], trace)
        rows = self.events(trace)
        self.assertEqual([x['component'] for x in rows], ['database', 'api'])
        self.assertEqual([x['error_code'] for x in rows], ['SQL_CONSTRAINT_VIOLATION', 'HTTP_500'])
        self.assertTrue(all(x['level']=='ERROR' for x in rows))
        self.assertNotEqual(rows[0]['event_id'], rows[1]['event_id'])
        self.assertEqual(self.client.get('/api/v1/dreams').json(), before)
        self.assertEqual(self.client.post('/api/v1/dreams', json={'theme':'nature'}).status_code, 201)

    def test_unhandled_application_exception_sanitized(self):
        @self.app.get('/test-exception')
        def fail():
            raise RuntimeError('SECRET-MUST-NOT-APPEAR')
        r = self.client.get('/test-exception')
        self.assertEqual(r.status_code, 500)
        rows = self.events(r.headers['X-Trace-ID'])
        self.assertEqual([x['error_code'] for x in rows], ['UNHANDLED_EXCEPTION', 'HTTP_500'])
        self.assertNotIn('SECRET-MUST-NOT-APPEAR', self.log.read_text(encoding='utf-8'))

    def test_demo_disabled_and_production(self):
        for demo, env in [(False, 'development'), (True, 'production')]:
            with patch.dict('os.environ', {'TRACENOVA_ENV': env}):
                app = create_app(self.root / f'{env}.sqlite3', log_path=self.root / f'{env}.jsonl', demo_enabled=demo)
                with TestClient(app) as client:
                    self.assertEqual(client.post('/api/v1/demo/sql-error').status_code, 404)

    def test_persistence_and_required_fields(self):
        r = self.client.get('/api/v1/health')
        first = self.events(r.headers['X-Trace-ID'])[0]
        for key in ['timestamp','event_id','component','message','level','trace_id','duration_ms','route','http_status']:
            self.assertIn(key, first)
        # A separate application using the same log appends instead of truncating.
        with TestClient(create_app(self.root / 'other.sqlite3', log_path=self.log, demo_enabled=False)) as client:
            client.get('/api/v1/health')
        self.assertIn(first, self.events())
        self.assertGreaterEqual(len(self.events()), 2)

    def test_demo_rejects_remote_client(self):
        # TestClient uses a synthetic host by default; override ASGI client via a wrapper.
        async def remote(scope, receive, send):
            if scope['type']=='http':
                scope['client'] = ('192.0.2.1', 12345)
            await self.app(scope, receive, send)
        client = TestClient(remote)
        try:
            self.assertEqual(client.post('/api/v1/demo/sql-error').status_code, 404)
        finally:
            client.close()
