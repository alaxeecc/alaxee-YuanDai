"""P1 专用进程变量。命令行只作离线体检，不导入正式配置、不发送请求。"""
from __future__ import annotations

from contextlib import contextmanager
import os
import sys

KEY_ENV = 'YUANDAI_P1_DEEPSEEK_KEY'


class AccessUnavailable(RuntimeError):
    pass


@contextmanager
def _temporary_access():
    """只在独立试验进程内取一次。先移出环境，再把值交给受限调用方，绝不回填。"""
    value = os.environ.pop(KEY_ENV, '')
    try:
        if not value:
            raise AccessUnavailable('P1 专用临时变量未设置')
        if (len(value) > 512 or not value.isascii() or not value.isprintable()
                or any(c.isspace() for c in value)):
            raise AccessUnavailable('P1 专用临时变量格式无效')
        yield value
    finally:
        # 只释放当前引用，非内存擦除保证。进程结束后不保留，不改变父进程。
        del value


def checkup() -> str:
    """只报告变量是否可读取，不校验服务端身份，不返回片段、长度或摘要。"""
    with _temporary_access():
        return 'P1 专用临时变量已设置（仅本地格式检查）'


@contextmanager
def pair_authorizer():
    """先取走专用变量，再载入程序。只给出一次性首段签名能力，不把密钥放回环境。"""
    with _temporary_access() as value:
        @contextmanager
        def authorize(messages):
            nonlocal value
            from scripts import m1_pilot_pair as pair
            if not value or len(messages) != 2:
                raise AccessUnavailable('只允许 P1 首段一次')
            requests = tuple(pair.request(i, msg) for i, msg in enumerate(messages, 1))
            try:
                for req in requests:
                    req.headers['Authorization'] = 'Bearer ' + value
                value = ''
                yield requests
            finally:
                for req in requests:
                    req.headers.pop('Authorization', None)
        try:
            yield authorize
        finally:
            value = ''


@contextmanager
def first_pair_access(messages):
    with pair_authorizer() as authorize, authorize(messages) as requests:
        yield requests


def main() -> int:
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode) or len(sys.argv) != 1:
        print('只支持独立进程 -I -S -B，无命令行参数。不要把密钥写在命令中。', file=sys.stderr)
        return 2
    try:
        print(checkup())
    except AccessUnavailable as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        print('仅检查传递方式：未联网、未预留预算、未启动试验。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
