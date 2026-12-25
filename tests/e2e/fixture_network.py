"""Copied to the disposable app as sitecustomize.py; only Python socket traffic is covered."""
import os
import socket
import sys

_ports = {int(p) for p in os.environ["UI_TEST_PORTS"].split(",")}
_local = {"127.0.0.1", "localhost", "::1"}


def _check(event, args):
    if event == "socket.getaddrinfo" and args[0] is not None and args[0] not in _local:
        raise OSError("UI fixture: external DNS blocked")
    if event == "socket.connect":
        sock, address = args
        # Windows 的 asyncio 用 socketpair 在进程内唤醒事件循环，端口由系统临时分配。
        if sys.platform == "win32" and sys._getframe(1).f_code is getattr(socket.socketpair, "__code__", None):
            return
        if sock.family in (socket.AF_INET, socket.AF_INET6) and (
            address[0] not in _local or (sock.type == socket.SOCK_STREAM and address[1] not in _ports)
        ):
            raise ConnectionRefusedError("UI fixture: not a test service")


sys.addaudithook(_check)

if os.environ.get("YD_TEST_OFFLINE_VOICE") == "1":
    # sitecustomize 普通异常会被解释器忽略；隔离没装好时不能退回真实模型。
    try:
        from fixture_voice import install
        install()
    except Exception as exc:
        raise SystemExit(f"离线语音夹具初始化失败：{exc}") from exc
