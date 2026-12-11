import json
import os
import subprocess
import sys
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from support import DeskCase, EDGE, REG
from tileloom.fieldkit import bench, replay
from tileloom.httpd import RendererServer

SRC_DIR = str(Path(__file__).resolve().parents[1] / 'src')


class TestEntry(DeskCase):
    def test_real_cli_registers_sqlite_material_for_http_readback(self):
        self.persist()
        env = os.environ | {'PYTHONDONTWRITEBYTECODE': '1',
                            'PYTHONPATH': SRC_DIR + os.pathsep + os.environ.get('PYTHONPATH', '')}
        result = subprocess.run([sys.executable, '-m', 'tileloom', '--db', str(self.path), 'register-strip',
                                 '--json', json.dumps(REG)], capture_output=True, check=True, text=True, env=env,
                                timeout=4)
        self.assertTrue(json.loads(result.stdout)['created'])
        with RendererServer(('127.0.0.1', 0), self.desk) as server:
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
            thread.start()
            try:
                url = f'http://127.0.0.1:{server.server_port}'
                with urlopen(url + '/healthz', timeout=2) as reply:
                    self.assertTrue(json.load(reply)['ready'])
                request = Request(url + '/v1/read-image', data=json.dumps(EDGE).encode())
                with urlopen(request, timeout=2) as response:
                    image = json.load(response)
                self.assertEqual(image['tiles'][1]['data'], '646566')
                with self.assertRaises(HTTPError) as failure:
                    urlopen(Request(url + '/v1/read-image', data=b'{'), timeout=2)
                with failure.exception as response:
                    self.assertEqual(response.code, 400)
                    self.assertEqual(json.load(response), {'error': 'malformed JSON'})
            finally:
                server.shutdown()
                thread.join(timeout=2)
                self.assertFalse(thread.is_alive())

    def test_bench_executes_the_byte_encoder(self):
        output = bench(20)
        self.assertEqual(output['iterations'], 20)
        self.assertEqual(output['payload_bytes'], 11_840)
        self.assertGreater(output['p95_ms'], 0)
        self.assertGreater(output['peak_bytes'], 0)

    def test_fault_replay_keeps_renderer_image_unpublished(self):
        result = replay()
        self.assertEqual(result['generation'], 0)
        self.assertEqual([row['status'] for row in result['checks']], [404, 409, 409])
