import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.monitoring.cloud_writer import CloudWriter

class ProductionTests(unittest.TestCase):
    def test_authorized_demo_and_browser(self):
        env={'TRACENOVA_ENV':'production','TRACENOVA_ALLOWED_ORIGINS':'https://demo.example.org','TRACENOVA_PRODUCTION_DEMO':'1','TRACENOVA_ADMIN_TOKEN':'test-only-secret'}
        with TemporaryDirectory() as tmp, patch.dict(os.environ,env):
            root=Path(tmp)
            with TestClient(create_app(root/'test.sqlite3',demo_enabled=False)) as client:
                self.assertEqual(client.get('/api/v1/monitoring/overview').status_code,401)
                self.assertEqual(client.post('/api/v1/demo/sql-error').status_code,401)
                headers={'Origin':'https://demo.example.org','Authorization':'Bearer test-only-secret'}
                preflight=client.options('/api/v1/demo/sql-error',headers={'Origin':headers['Origin'],'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization'})
                self.assertEqual(preflight.status_code,200)
                r=client.post('/api/v1/demo/sql-error',headers=headers)
                self.assertEqual(r.status_code,500)
                self.assertIn('x-trace-id',r.headers['access-control-expose-headers'].lower())
                trace=r.headers['x-trace-id']
                self.assertEqual(client.post('/api/v1/telemetry/browser',headers={'Origin':'https://other.example.org'},json={'kind':'API_ERROR','trace_id':trace}).status_code,403)
                self.assertEqual(client.post('/api/v1/telemetry/browser',headers={'Origin':headers['Origin']},json={'kind':'API_ERROR','trace_id':trace}).status_code,202)
                self.assertEqual(client.get('/api/v1/dreams').json(),[])
            events=[json.loads(line) for line in (root/'tracenova.jsonl').read_text().splitlines()]
            self.assertEqual([e['component'] for e in events if e['trace_id']==trace],['database','api','browser'])
            self.assertNotIn('test-only-secret',json.dumps(events))

    def test_cloud_payload(self):
        captured=[]
        def receive(request):
            captured.append((request.url.path, json.loads(request.content)))
            return httpx.Response(204)
        client=httpx.Client(transport=httpx.MockTransport(receive))
        event={'event_id':'test-event','timestamp':'2026-12-04T00:00:00.123456+00:00','project':'dreamvision','environment':'production','service':'backend','component':'api','level':'INFO'}
        env={'TRACENOVA_LOKI_URL':'https://logs.example.org','TRACENOVA_LOKI_USER':'test','TRACENOVA_LOKI_TOKEN':'test-only-secret'}
        with patch.dict(os.environ,env), patch('backend.app.monitoring.cloud_writer.httpx.Client',return_value=client):
            writer=CloudWriter()
            writer.submit(event)
            writer.close()
        self.assertEqual(len(captured),1)
        path,payload=captured[0]
        self.assertEqual(path,'/loki/api/v1/push')
        stream=payload['streams'][0]
        self.assertEqual(stream['stream']['job'],'tracenova')
        self.assertEqual(json.loads(stream['values'][0][1]),event)
        self.assertEqual(int(stream['values'][0][0])%1000000000,123456000)
