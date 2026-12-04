import json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi.testclient import TestClient
from backend.app.main import create_app
from unittest.mock import patch

class BrowserTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root=Path(tmp.name); self.log=root/'events.jsonl'
        self.client=TestClient(create_app(root/'test.sqlite3',log_path=self.log,demo_enabled=True))
        self.client.__enter__(); self.addCleanup(self.client.__exit__,None,None,None)
    def report(self,kind,trace=None,origin='http://127.0.0.1:5173',**extra):
        return self.client.post('/api/v1/telemetry/browser',headers={'Origin':origin},json={'kind':kind,'trace_id':trace,**extra})
    def rows(self):
        return [json.loads(x) for x in self.log.read_text().splitlines()]
    def test_three_layers(self):
        r=self.client.post('/api/v1/demo/sql-error'); t=r.headers['x-trace-id']
        self.assertEqual(r.status_code,500)
        self.assertEqual(self.report('API_ERROR',t).status_code,202)
        self.assertEqual([e['component'] for e in self.rows() if e['trace_id']==t],['database','api','browser'])
        self.assertEqual(self.report('API_ERROR',t).status_code,409)
    def test_unknown_trace(self):
        self.assertEqual(self.report('API_ERROR','a'*32).status_code,409)
    def test_browser_errors(self):
        for kind in ['JS_ERROR','NETWORK_ERROR','UNHANDLED_REJECTION']:
            r=self.report(kind); self.assertEqual(r.status_code,202)
            e=next(e for e in self.rows() if e['trace_id']==r.json()['trace_id'])
            self.assertEqual(e['service'],'frontend'); self.assertIsNone(e['http_status'])
    def test_bad_origin_and_payload(self):
        self.assertEqual(self.report('JS_ERROR',origin='https://example.org').status_code,403)
        self.assertEqual(self.report('JS_ERROR',message='SECRET').status_code,422)
        self.assertNotIn('SECRET',self.log.read_text())
    def test_production_disabled(self):
        with TemporaryDirectory() as t, patch.dict('os.environ',{'TRACENOVA_ENV':'production'}):
            with TestClient(create_app(Path(t)/'test.sqlite3',demo_enabled=True)) as c:
                self.assertEqual(c.post('/api/v1/telemetry/browser',json={'kind':'JS_ERROR'}).status_code,404)
