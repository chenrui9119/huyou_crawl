"""Prepare a weekly search in an isolated tab. Never persist OpenCLI URLs."""
import json
import os
import subprocess
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
ENDPOINT = 'http://127.0.0.1:9222'


def browser(path, method='GET'):
    with urlopen(Request(ENDPOINT + '/json/' + path, method=method), timeout=5) as response:
        return response.read()


@contextmanager
def search_tab(keyword):
    cli = ROOT / 'tools/opencli/node_modules/.bin/opencli'
    if not cli.is_file():
        raise RuntimeError('opencli_missing')
    marker = 'yuqing-' + uuid.uuid4().hex
    home = ROOT / 'data/opencli_home'
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    tab = json.loads(browser('new?about:blank%23' + marker, 'PUT'))['id']
    try:
        env = dict(os.environ, HOME=str(home), OPENCLI_CDP_ENDPOINT=ENDPOINT,
                   OPENCLI_CDP_TARGET=marker)
        result = subprocess.run([cli, 'xiaohongshu', 'search', keyword, '--limit', '12',
                                 '--sort', 'latest', '--publish-time', 'week'],
                                env=env, capture_output=True, timeout=100)
        payload = json.loads(result.stdout or b'{}')
        if result.returncode or not payload.get('ok') or not payload.get('data'):
            raise RuntimeError('opencli_search_failed')
        yield tab
    finally:
        browser('close/' + tab)
