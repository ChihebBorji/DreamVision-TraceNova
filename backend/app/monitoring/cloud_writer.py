"""Bounded background delivery to native Loki API; local JSONL remains intact."""
import json
import os
import sys
import time
from datetime import datetime, timezone
from queue import Queue, Full, Empty
from threading import Event, Thread
from urllib.parse import urlsplit
import httpx

class CloudWriter:
    def __init__(self):
        self.url = os.environ['TRACENOVA_LOKI_URL'].rstrip('/')
        self.auth = (os.environ['TRACENOVA_LOKI_USER'], os.environ['TRACENOVA_LOKI_TOKEN'])
        if urlsplit(self.url).scheme != 'https' or not all(self.auth):
            raise RuntimeError('Invalid cloud Loki configuration')
        self.queue = Queue(maxsize=512)
        self.stop = Event()
        self.worker = Thread(target=self.run, daemon=True, name='tracenova-cloud')
        self.worker.start()

    def submit(self, event):
        try:
            self.queue.put_nowait(event)
        except Full:
            print('TraceNova: cloud queue full; event retained locally', file=sys.stderr)

    def run(self):
        with httpx.Client(auth=self.auth, timeout=5, trust_env=False) as client:
            while not self.stop.is_set() or not self.queue.empty():
                try:
                    event = self.queue.get(timeout=0.25)
                except Empty:
                    continue
                try:
                    labels = {k: str(event[k]) for k in ('project','environment','service','component','level')}
                    labels['job'] = 'tracenova'
                    dt = datetime.fromisoformat(event['timestamp']) - datetime(1970,1,1,tzinfo=timezone.utc)
                    ns = ((dt.days*86400+dt.seconds)*1000000+dt.microseconds)*1000
                    payload = {'streams':[{'stream':labels,'values':[[str(ns),json.dumps(event,ensure_ascii=False)]]}]}
                    delivered = False
                    for attempt in range(2):
                        try:
                            r = client.post(self.url+'/loki/api/v1/push',json=payload)
                            if r.status_code == 204:
                                delivered = True
                                break
                            if r.status_code < 500 and r.status_code != 429:
                                break
                        except httpx.HTTPError:
                            pass
                        if attempt == 0:
                            time.sleep(0.5)
                    if not delivered:
                        print('TraceNova: cloud delivery failed; event retained locally',file=sys.stderr)
                except Exception:
                    print('TraceNova: cloud delivery exception',file=sys.stderr)
                finally:
                    self.queue.task_done()

    def close(self):
        self.stop.set()
        self.worker.join(timeout=8)
        if self.worker.is_alive():
            print('TraceNova: shutdown before cloud queue drained',file=sys.stderr)
