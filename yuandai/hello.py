"""Windows Hello 确认：重要操作前让你刷一下脸（或指纹 / PIN），确认是你本人在操作。

远黛只拿到“是你 / 不是你 / 取消了”，拿不到脸的任何数据。对话框由远黛的后台直接弹出，
网页没法替你点“通过”，所以别人坐在你电脑前、或者别的网页想冒充你点按钮都没用。

做法：桌面程序要用 IUserConsentVerifierInterop::RequestVerificationForWindowAsync（Windows 11 起有），
把对话框挂在你正在用的窗口上（就是你刚点按钮的浏览器），不然它可能弹在别的窗口后面。用 ctypes 直接调
Windows 的 COM 接口，不需要额外安装组件。拿不到这个接口时（老版本 Windows）退回普通的
UserConsentVerifier.RequestVerificationAsync（需要 winrt 组件，对话框可能在后面，要在任务栏里找“Windows 安全中心”）。

**未在真机上验证**（开发环境没有 Windows）。
"""
from __future__ import annotations

import sys
import threading
import time
import uuid

# Windows SDK userconsentverifierinterop.h
IID_INTEROP = "39E050C3-4E74-441A-8DC0-B81104DF949C"
IID_ASYNC_INFO = "00000036-0000-0000-C000-000000000046"
CLASS_NAME = "Windows.Security.Credentials.UI.UserConsentVerifier"
WINRT_PINTERFACE_NS = "11f47ad5-7b73-42c0-abae-878b1e16adee"
IASYNC_OPERATION = "9fc2b0bb-e446-44e2-aa61-9cab8f636af2"

RESULTS = {   # UserConsentVerificationResult
    0: ("verified", "确认是你"),
    1: ("no_device", "没有可用的 Windows Hello 设备"),
    2: ("not_configured", "这台电脑还没设置 Windows Hello（设置 → 账户 → 登录选项）"),
    3: ("disabled", "Windows Hello 被系统策略禁用了"),
    4: ("busy", "Windows Hello 设备正忙，稍后再试"),
    5: ("retries", "试了太多次没通过"),
    6: ("canceled", "你取消了"),
}
TIMEOUT = 120.0


def pinterface_iid(signature: str) -> str:
    """WinRT 参数化接口的 IID（SHA-1 算法，和 Windows SDK 一致）。"""
    import hashlib
    h = bytearray(hashlib.sha1(uuid.UUID(WINRT_PINTERFACE_NS).bytes + signature.encode("utf-8")).digest()[:16])
    h[6] = (h[6] & 0x0F) | 0x50
    h[8] = (h[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(h)))


# IAsyncOperation<UserConsentVerificationResult>：fd596ffd-2318-558f-9dbe-d21df43764a5
IID_ASYNC_RESULT = pinterface_iid(
    f"pinterface({{{IASYNC_OPERATION}}};enum(Windows.Security.Credentials.UI.UserConsentVerificationResult;i4))")


class WindowsHello:
    def __init__(self):
        self.lock = threading.Lock()      # 一次只弹一个对话框
        self._avail: tuple[bool, str] | None = None

    # ----- 能不能用
    def availability(self, refresh: bool = False) -> tuple[bool, str]:
        if sys.platform != "win32":
            return False, "只有 Windows 上能用"
        if self._avail is not None and not refresh:
            return self._avail
        try:
            import asyncio

            from winrt.windows.security.credentials.ui import UserConsentVerifier, UserConsentVerifierAvailability
            a = asyncio.run(_await(UserConsentVerifier.check_availability_async()))
            ok = a == UserConsentVerifierAvailability.AVAILABLE
            why = {UserConsentVerifierAvailability.AVAILABLE: "可以用",
                   UserConsentVerifierAvailability.DEVICE_NOT_PRESENT: "没有可用的 Windows Hello 设备",
                   UserConsentVerifierAvailability.NOT_CONFIGURED_FOR_USER: "还没设置 Windows Hello（设置 → 账户 → 登录选项）",
                   UserConsentVerifierAvailability.DISABLED_BY_POLICY: "被系统策略禁用了",
                   UserConsentVerifierAvailability.DEVICE_BUSY: "设备正忙"}.get(a, f"状态 {a}")
            self._avail = (ok, why)
        except ImportError:
            self._avail = (True, "应该可以用（没装 winrt 组件，查不了详细状态；点“试一下”确认）")
        except Exception as e:  # noqa: BLE001
            self._avail = (False, f"查不到 Windows Hello 的状态：{type(e).__name__}: {e}")
        return self._avail

    # ----- 确认
    def verify(self, message: str) -> tuple[bool, str]:
        """弹出 Windows Hello。返回（是不是你，说明）。会一直等到你刷完脸 / 取消（最多 2 分钟）。"""
        if sys.platform != "win32":
            return False, "只有 Windows 上能用 Windows Hello"
        if not self.lock.acquire(timeout=TIMEOUT):
            return False, "已经有一个 Windows Hello 确认在等你了"
        try:
            try:
                code = _verify_for_window(message)
            except _NoInterop as e:
                try:
                    code = _verify_plain(message)
                except ImportError:
                    return False, f"这个版本的 Windows 不支持桌面程序弹 Windows Hello（{e}），也没装 winrt 组件"
            except Exception as e:  # noqa: BLE001
                return False, f"弹不出 Windows Hello：{type(e).__name__}: {e}"
            key, text = RESULTS.get(code, ("unknown", f"结果 {code}"))
            return key == "verified", text
        finally:
            self.lock.release()


async def _await(op):
    return await op


class _NoInterop(Exception):
    pass


def _verify_plain(message: str) -> int:
    import asyncio

    from winrt.windows.security.credentials.ui import UserConsentVerifier
    return int(asyncio.run(_await(UserConsentVerifier.request_verification_async(message))))


def _verify_for_window(message: str) -> int:
    """用 ctypes 调 IUserConsentVerifierInterop（COM 的函数表按 IInspectable 的布局写）。"""
    import ctypes
    from ctypes import POINTER, byref, c_int, c_uint, c_void_p, wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("d1", c_uint), ("d2", ctypes.c_ushort), ("d3", ctypes.c_ushort), ("d4", ctypes.c_ubyte * 8)]

    def guid(s: str) -> GUID:
        u = uuid.UUID(s)
        g = GUID(u.time_low, u.time_mid, u.time_hi_version)
        g.d4[:] = list(u.bytes[8:])
        return g

    combase = ctypes.WinDLL("combase.dll")
    user32 = ctypes.WinDLL("user32.dll")
    HRESULT = ctypes.c_long
    combase.RoInitialize.argtypes = [c_int]
    combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, c_uint, POINTER(c_void_p)]
    combase.WindowsDeleteString.argtypes = [c_void_p]
    combase.RoGetActivationFactory.argtypes = [c_void_p, POINTER(GUID), POINTER(c_void_p)]
    user32.GetForegroundWindow.restype = wintypes.HWND

    def method(obj: c_void_p, index: int, *argtypes):
        vtbl = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        return ctypes.WINFUNCTYPE(HRESULT, c_void_p, *argtypes)(vtbl[index])

    def check(hr: int, what: str) -> None:
        if hr < 0:
            raise OSError(f"{what} 失败（0x{hr & 0xFFFFFFFF:08X}）")

    def release(obj: c_void_p) -> None:
        if obj:
            method(obj, 2)(obj)

    combase.RoInitialize(1)      # 多线程；已经初始化过会返回 S_FALSE / RPC_E_CHANGED_MODE，都不影响
    hcls, hmsg = c_void_p(), c_void_p()
    check(combase.WindowsCreateString(CLASS_NAME, len(CLASS_NAME), byref(hcls)), "WindowsCreateString")
    check(combase.WindowsCreateString(message, len(message), byref(hmsg)), "WindowsCreateString")
    factory, op, info = c_void_p(), c_void_p(), c_void_p()
    try:
        hr = combase.RoGetActivationFactory(hcls, byref(guid(IID_INTEROP)), byref(factory))
        if hr < 0:
            raise _NoInterop(f"0x{hr & 0xFFFFFFFF:08X}")
        hwnd = user32.GetForegroundWindow()       # 你刚点按钮的那个窗口（浏览器）
        # IUserConsentVerifierInterop：IUnknown 3 个 + IInspectable 3 个之后，第 6 个是 RequestVerificationForWindowAsync
        req = method(factory, 6, wintypes.HWND, c_void_p, POINTER(GUID), POINTER(c_void_p))
        check(req(factory, hwnd, hmsg, byref(guid(IID_ASYNC_RESULT)), byref(op)), "RequestVerificationForWindowAsync")
        # 等它结束：IAsyncInfo.get_Status（第 7 个）；0 进行中、1 完成、2 取消、3 出错
        check(method(op, 0, POINTER(GUID), POINTER(c_void_p))(op, byref(guid(IID_ASYNC_INFO)), byref(info)),
              "QueryInterface(IAsyncInfo)")
        status = c_int(0)
        get_status = method(info, 7, POINTER(c_int))
        end = time.monotonic() + TIMEOUT
        while True:
            check(get_status(info, byref(status)), "IAsyncInfo.get_Status")
            if status.value != 0:
                break
            if time.monotonic() > end:
                method(info, 9)(info)        # Cancel
                return 6
            time.sleep(0.1)
        if status.value == 2:
            return 6
        if status.value == 3:
            err = HRESULT(0)
            method(info, 8, POINTER(HRESULT))(info, byref(err))
            raise OSError(f"Windows Hello 出错（0x{err.value & 0xFFFFFFFF:08X}）")
        # IAsyncOperation<T>.GetResults：IInspectable 之后 put_Completed、get_Completed、GetResults → 第 8 个
        result = c_int(-1)
        check(method(op, 8, POINTER(c_int))(op, byref(result)), "GetResults")
        return result.value
    finally:
        release(info)
        release(op)
        release(factory)
        combase.WindowsDeleteString(hmsg)
        combase.WindowsDeleteString(hcls)
