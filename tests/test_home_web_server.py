"""网页预览只提供指定静态文件，模型不存在时返回 404。"""
import functools
import importlib.util
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('home_web_server', ROOT / 'design/home/web/serve.py')
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


def test_viewer_server_limits_paths_and_handles_missing_model(tmp_path, monkeypatch):
    model = tmp_path / 'home.glb'
    web = tmp_path / 'web'
    web.mkdir()
    (web / 'index.html').write_text('<script src="viewer.js"></script>', encoding='utf-8')
    (tmp_path / 'secret.txt').write_text('private', encoding='utf-8')
    try:
        (web / 'outside.txt').symlink_to(tmp_path / 'secret.txt')
    except OSError:
        pass  # Windows 上没有创建符号链接的权限时仍检查普通路径。
    monkeypatch.setattr(server, 'MODEL', model)
    monkeypatch.setattr(server, 'WEB', web)
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(server.Handler, directory=str(server.WEB)))
    worker = threading.Thread(target=httpd.serve_forever, daemon=True)
    worker.start()
    base = f'http://127.0.0.1:{httpd.server_port}'
    try:
        with urlopen(base + '/') as response:
            assert b'viewer.js' in response.read()
            assert response.headers['Cache-Control'] == 'no-store'
        for path in ('/assets/home.glb', '/.env', '/%2e%2e/%2e%2e/config.yaml', '/outside.txt'):
            with pytest.raises(HTTPError) as exc:
                urlopen(base + path)
            assert exc.value.code == 404
        model.write_bytes(b'glTF-test')
        with urlopen(base + '/assets/home.glb?test=1') as response:
            assert response.read() == b'glTF-test'
        with urlopen(base + '/fonts/serif-sc-400.woff2') as response:
            assert response.status == 200
        for name in ('day', 'dusk', 'night'):
            with urlopen(base + f'/assets/view_{name}.jpg') as response:
                assert response.headers.get_content_type() == 'image/jpeg'
                assert response.read(2) == b'\xff\xd8'
        with pytest.raises(HTTPError) as exc:
            urlopen(base + '/assets/view_other.jpg')
        assert exc.value.code == 404
    finally:
        httpd.shutdown()
        worker.join(timeout=5)
        httpd.server_close()
