"""api 里几个文件都要用的零碎东西（不 import server，免得循环）。

为什么单独一个文件：`server.py` 里的 `_mask` / `_host_name` / `_check_base_url` 原来只是
那个大函数旁边的私有小函数，拆路由以后每个 domain 都要用，就提到这里来。
名字去掉了下划线：这是模块里的东西了，不是谁的私有。
"""
from __future__ import annotations

from fastapi import HTTPException

# 只允许本机访问的 Host（server.py 的中间件和 WebSocket 校验都用它）
LOCAL_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


def host_name(host_header: str) -> str:
    """"127.0.0.1:8765" → "127.0.0.1"；"[::1]:8765" → "[::1]"。"""
    if host_header.startswith("["):
        return host_header.split("]", 1)[0] + "]"
    return host_header.rsplit(":", 1)[0]


def mask(key: str) -> str:
    """Key 只露最后四位（界面上显示"已保存"用）。"""
    return f"••••{key[-4:]}" if len(key) >= 8 else ("已保存" if key else "")


def check_base_url(url: str) -> str:
    """接口地址必须以 http(s):// 开头（去掉末尾的 /）。"""
    url = url.strip().rstrip("/")
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(400, "地址要以 http:// 或 https:// 开头")
    return url
