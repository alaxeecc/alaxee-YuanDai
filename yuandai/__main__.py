"""python -m yuandai           打开网页界面（默认）
python -m yuandai --cli     命令行界面
"""
import argparse


def main() -> None:
    ap = argparse.ArgumentParser(prog="yuandai", description="远黛 Yuandai Agent")
    ap.add_argument("--cli", action="store_true", help="使用命令行界面，而不是网页界面")
    ap.add_argument("--port", type=int, default=8765, help="网页界面端口（默认 8765，被占用时自动换）")
    ap.add_argument("--host", default="127.0.0.1", help="监听地址（默认只允许本机访问）")
    ap.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    ap.add_argument("--allow-any-host", action="store_true",
                    help="关闭本机访问检查（仅用于反向代理/远程预览，不要在公共网络上使用）")
    args = ap.parse_args()
    if args.cli:
        from .cli import main as cli_main
        cli_main()
    else:
        from .server import serve
        serve(args.host, args.port, open_browser=not args.no_browser, allow_any_host=args.allow_any_host)


if __name__ == "__main__":
    main()
