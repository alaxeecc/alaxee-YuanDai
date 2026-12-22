"""本地家居三维预览：只开放网页目录、两份字体和指定 GLB，不暴露仓库。"""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import argparse

WEB = Path(__file__).resolve().parent
ROOT = WEB.parents[2]
MODEL = ROOT / 'design/home/export/yuandai_home_web.glb'
FONT = ROOT / 'yuandai/webui/fonts/serif-sc-400.woff2'
VIEWS = {f'/assets/view_{name}.jpg': ROOT / f'design/home/view/view_{name}.jpg'
         for name in ('day', 'dusk', 'night')}


class Handler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = urlsplit(path).path
        if path == '/assets/home.glb':
            return str(MODEL)
        if path == '/fonts/serif-sc-400.woff2':
            return str(FONT)
        if path in VIEWS:
            return str(VIEWS[path])
        candidate = Path(super().translate_path(path)).resolve()
        # 预览服务可以绑定到预览主机；不要跟随指向仓库其他地方的符号链接。
        if not candidate.is_relative_to(WEB):
            return str(WEB / '__not_found__')
        return str(candidate)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8794)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), partial(Handler, directory=str(WEB)))
    print(f'家居网页预览：http://{args.host}:{args.port}/', flush=True)
    print(f'模型：{MODEL}' + ('' if MODEL.is_file() else '（尚未生成，可在页面选择本地文件）'), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
