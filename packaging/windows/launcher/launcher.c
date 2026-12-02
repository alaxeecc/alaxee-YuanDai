/* 远黛.exe —— 安装文件夹最上面那个带她图标的程序（packaging/windows/build.ps1 用 zig 编译）。
 *
 * 双击它（桌面 / 开始菜单 / 任务栏上的“远黛”都指向它）：
 *   1. 马上出一个启动画面（她的 logo，底下一道粉色的光来回走）：以前点了图标要等十来秒什么都没有；
 *   2. 在自己这个进程里运行自带的 Python（app\python）和 app\远黛.pyw——任务管理器、麦克风提示、
 *      安装时“这些程序正在使用文件”里显示的都是“远黛”和她的图标，不再是“Python”；
 *   3. 远黛的窗口出来（或者她已经开着、只是把窗口拿出来）时，启动画面淡出。
 *
 *   远黛.exe            打开远黛（有启动画面）
 *   远黛.exe --quiet    开机自动启动：只在托盘里，不弹窗口、不出启动画面
 *   远黛.exe -m ... / -c ... / 脚本.py ...   就是一个普通的 Python（远黛自己启动后台服务时这样用）
 *
 * 万一在这台电脑上没法在自己进程里跑 Python（打包时试过不行会留下 app\spawn-python），
 * 就退回老办法：启动 app\python\pythonw.exe 远黛.pyw，启动画面照样有。
 */
#define WIN32_LEAN_AND_MEAN
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <shellapi.h>
#include <stdlib.h>
#include <wchar.h>

#define SPLASH_CLASS L"YuanDaiSplash"
#define APP_TITLE L"\u8fdc\u9edb"                       /* 远黛 */
#define ENTRY_NAME L"\u8fdc\u9edb.pyw"                  /* 远黛.pyw */
#define APP_ID L"Alaxee.YuanDai"
#define SPLASH_W 440                                     /* 启动画面多大（100% 缩放时）；图按 2 倍画的 */
#define SPLASH_H 270
#define GIVE_UP_MS 120000                                /* 两分钟还没见到窗口：启动画面自己收起来 */
#define SLOW_MS 12000                                    /* 过了这么久还没好：底下加一行字 */
#define TIMER_ANIM 1
#define TIMER_CHECK 2
#define TIMER_FADE 3

typedef int (*PyMainFn)(int, wchar_t **);

static WCHAR g_exe[MAX_PATH], g_home[MAX_PATH], g_app[MAX_PATH], g_py[MAX_PATH];
static HWND g_splash;
static HANDLE g_ready;
static HBITMAP g_art;
static int g_art_w, g_art_h;
static DWORD g_start;
static int g_alpha, g_closing;

/* ---------------------------------------------------------------- 小工具 */

static int exists(const WCHAR *p) { return GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES; }

static void join(WCHAR *out, const WCHAR *a, const WCHAR *b) {
    lstrcpynW(out, a, MAX_PATH);
    int n = lstrlenW(out);
    if (n && out[n - 1] != L'\\' && n + 1 < MAX_PATH) { out[n++] = L'\\'; out[n] = 0; }
    lstrcpynW(out + n, b, MAX_PATH - n);
}

static void parent(WCHAR *p) {
    WCHAR *s = wcsrchr(p, L'\\');
    if (s) *s = 0;
}

static void fail(const WCHAR *text) {
    MessageBoxW(NULL, text, APP_TITLE, MB_ICONERROR | MB_OK);
}

/* 程序文件在哪：安装好的是 远黛.exe 旁边的 app\；老的排法（文件都在一层）也认 */
static int locate(void) {
    GetModuleFileNameW(NULL, g_exe, MAX_PATH);
    lstrcpynW(g_home, g_exe, MAX_PATH);
    parent(g_home);
    WCHAR probe[MAX_PATH];
    join(g_app, g_home, L"app");
    join(probe, g_app, ENTRY_NAME);
    if (!exists(probe)) {
        lstrcpynW(g_app, g_home, MAX_PATH);
        join(probe, g_app, ENTRY_NAME);
        if (!exists(probe)) return 0;
    }
    join(g_py, g_app, L"python");
    return 1;
}

/* 自带的 Python 的 DLL（python312.dll 这样的；不要 python3.dll） */
static int find_python_dll(WCHAR *out) {
    WCHAR pat[MAX_PATH];
    WIN32_FIND_DATAW fd;
    join(pat, g_py, L"python3*.dll");
    HANDLE h = FindFirstFileW(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return 0;
    int ok = 0;
    do {
        if (lstrcmpiW(fd.cFileName, L"python3.dll") != 0) { join(out, g_py, fd.cFileName); ok = 1; break; }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    return ok;
}

/* ---------------------------------------------------------------- 已经开着的远黛 / 她的窗口出来了没有 */

typedef struct { int want_visible; int found; } FindArgs;

static BOOL CALLBACK find_window(HWND h, LPARAM lp) {
    FindArgs *a = (FindArgs *)lp;
    if (h == g_splash) return TRUE;
    if (a->want_visible && !IsWindowVisible(h)) return TRUE;
    WCHAR title[64], cls[64];
    if (!GetWindowTextW(h, title, 64) || lstrcmpW(title, APP_TITLE) != 0) return TRUE;
    GetClassNameW(h, cls, 64);
    int own = wcsncmp(cls, L"WindowsForms10.", 15) == 0;             /* 远黛自己的窗口（pywebview） */
    int edge = lstrcmpW(cls, L"Chrome_WidgetWin_1") == 0;            /* 退回 Edge 应用窗口的时候 */
    int dialog = lstrcmpW(cls, L"#32770") == 0;                      /* 出错的对话框 */
    if (a->want_visible ? !(own || edge || dialog) : !own) return TRUE;
    a->found = 1;
    return FALSE;
}

/* want_visible=1：屏幕上有没有一个叫“远黛”的窗口（她的窗口、Edge 应用窗口、出错的对话框都算）；
   want_visible=0：有没有远黛自己的窗口（收在托盘里看不见的也算 = 远黛已经开着） */
static int her_window(int want_visible) {
    FindArgs a = { want_visible, 0 };
    EnumWindows(find_window, (LPARAM)&a);
    return a.found;
}

/* ---------------------------------------------------------------- 启动画面 */

static int dpi_of(HWND h) {
    typedef UINT (WINAPI *Fn)(HWND);
    static Fn fn;
    static int tried;
    if (!tried) { tried = 1; fn = (Fn)(void *)GetProcAddress(GetModuleHandleW(L"user32.dll"), "GetDpiForWindow"); }
    if (fn && h) { UINT d = fn(h); if (d) return (int)d; }
    HDC dc = GetDC(NULL);
    int d = GetDeviceCaps(dc, LOGPIXELSX);
    ReleaseDC(NULL, dc);
    return d ? d : 96;
}

static void paint(HWND h, HDC target) {
    RECT rc;
    GetClientRect(h, &rc);
    int w = rc.right, ht = rc.bottom;
    HDC dc = CreateCompatibleDC(target);
    HBITMAP buf = CreateCompatibleBitmap(target, w, ht);
    HGDIOBJ oldbuf = SelectObject(dc, buf);

    if (g_art) {
        HDC src = CreateCompatibleDC(target);
        HGDIOBJ old = SelectObject(src, g_art);
        SetStretchBltMode(dc, HALFTONE);
        SetBrushOrgEx(dc, 0, 0, NULL);
        StretchBlt(dc, 0, 0, w, ht, src, 0, 0, g_art_w, g_art_h, SRCCOPY);
        SelectObject(src, old);
        DeleteDC(src);
    } else {
        HBRUSH bg = CreateSolidBrush(RGB(0x1A, 0x12, 0x18));
        FillRect(dc, &rc, bg);
        DeleteObject(bg);
    }

    /* 底下一道细细的光来回走：告诉他“在动，没卡住” */
    int scale = dpi_of(h);
    int line = MulDiv(2, scale, 96), margin = MulDiv(56, scale, 96), y = ht - MulDiv(40, scale, 96);
    RECT track = { margin, y, w - margin, y + line };
    HBRUSH tb = CreateSolidBrush(RGB(0x3A, 0x26, 0x34));
    FillRect(dc, &track, tb);
    DeleteObject(tb);
    int span = track.right - track.left, seg = span / 4;
    DWORD t = (GetTickCount() - g_start) % 1800;
    double p = t / 1800.0;
    p = p < 0.5 ? 2 * p * p : 1 - 2 * (1 - p) * (1 - p);          /* 缓入缓出 */
    int x = track.left - seg + (int)((span + seg) * p);
    for (int i = 0; i < seg; i++) {                                 /* 中间亮、两头淡 */
        int xx = x + i;
        if (xx < track.left || xx >= track.right) continue;
        double k = 1.0 - (2.0 * i / seg - 1.0) * (2.0 * i / seg - 1.0);
        COLORREF c = RGB(0x3A + (int)((0xF2 - 0x3A) * k), 0x26 + (int)((0x8D - 0x26) * k), 0x34 + (int)((0xB8 - 0x34) * k));
        RECT r = { xx, y, xx + 1, y + line };
        HBRUSH b = CreateSolidBrush(c);
        FillRect(dc, &r, b);
        DeleteObject(b);
    }

    if (GetTickCount() - g_start > SLOW_MS) {
        HFONT f = CreateFontW(-MulDiv(12, scale, 96), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0,
                              CLEARTYPE_QUALITY, 0, L"Microsoft YaHei UI");
        HGDIOBJ of = SelectObject(dc, f);
        SetBkMode(dc, TRANSPARENT);
        SetTextColor(dc, RGB(0xB8, 0xA5, 0xAE));
        RECT tr = { 0, y + MulDiv(10, scale, 96), w, ht };
        DrawTextW(dc, L"\u8fd8\u5728\u51c6\u5907\uff0c\u7b2c\u4e00\u6b21\u6253\u5f00\u4f1a\u6162\u4e00\u70b9\u2026\u2026", -1, &tr,
                  DT_CENTER | DT_TOP | DT_SINGLELINE | DT_NOPREFIX);      /* 还在准备，第一次打开会慢一点…… */
        SelectObject(dc, of);
        DeleteObject(f);
    }

    BitBlt(target, 0, 0, w, ht, dc, 0, 0, SRCCOPY);
    SelectObject(dc, oldbuf);
    DeleteObject(buf);
    DeleteDC(dc);
}

static void place_splash(HWND h) {
    POINT pt;
    GetCursorPos(&pt);
    MONITORINFO mi = {0};
    mi.cbSize = sizeof mi;
    GetMonitorInfoW(MonitorFromPoint(pt, MONITOR_DEFAULTTOPRIMARY), &mi);
    int d = dpi_of(h);
    int w = MulDiv(SPLASH_W, d, 96), ht = MulDiv(SPLASH_H, d, 96);
    RECT a = mi.rcWork;
    SetWindowPos(h, NULL, a.left + (a.right - a.left - w) / 2, a.top + (a.bottom - a.top - ht) / 2 - ht / 8, w, ht,
                 SWP_NOZORDER | SWP_NOACTIVATE);
}

static LRESULT CALLBACK splash_proc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_TIMER:
        if (wp == TIMER_ANIM) {
            RECT rc;
            GetClientRect(h, &rc);
            InvalidateRect(h, &rc, FALSE);
        } else if (wp == TIMER_CHECK) {
            if (her_window(1) || GetTickCount() - g_start > GIVE_UP_MS) PostMessageW(h, WM_CLOSE, 0, 0);
        } else if (wp == TIMER_FADE) {
            g_alpha += g_closing ? -40 : 32;
            if (g_alpha >= 255) { g_alpha = 255; KillTimer(h, TIMER_FADE); }
            if (g_alpha <= 0) { DestroyWindow(h); return 0; }
            SetLayeredWindowAttributes(h, 0, (BYTE)g_alpha, LWA_ALPHA);
        }
        return 0;
    case WM_CLOSE:                                   /* 远黛（desktop.py）或者上面的检查说“窗口出来了”：淡出 */
        if (!g_closing) { g_closing = 1; KillTimer(h, TIMER_CHECK); SetTimer(h, TIMER_FADE, 15, NULL); }
        return 0;
    case WM_DPICHANGED: {
        RECT *r = (RECT *)lp;
        SetWindowPos(h, NULL, r->left, r->top, r->right - r->left, r->bottom - r->top, SWP_NOZORDER | SWP_NOACTIVATE);
        return 0;
    }
    case WM_ERASEBKGND:
        return 1;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(h, &ps);
        paint(h, dc);
        EndPaint(h, &ps);
        return 0;
    }
    case WM_NCHITTEST:
        return HTCAPTION;                            /* 挡住了别的东西可以拖开 */
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(h, msg, wp, lp);
}

static DWORD WINAPI splash_thread(LPVOID unused) {
    (void)unused;
    /* 只有启动画面这个线程按显示器缩放画（每个屏幕都清楚）；远黛自己的窗口不受影响 */
    typedef BOOL (WINAPI *Ctx)(HANDLE);
    Ctx ctx = (Ctx)(void *)GetProcAddress(GetModuleHandleW(L"user32.dll"), "SetThreadDpiAwarenessContext");
    if (ctx) ctx((HANDLE)-4);                        /* DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 */

    HINSTANCE inst = GetModuleHandleW(NULL);
    g_art = (HBITMAP)LoadImageW(inst, MAKEINTRESOURCEW(101), IMAGE_BITMAP, 0, 0, LR_CREATEDIBSECTION);
    if (g_art) { BITMAP bm; GetObjectW(g_art, sizeof bm, &bm); g_art_w = bm.bmWidth; g_art_h = bm.bmHeight; }

    WNDCLASSEXW wc = {0};
    wc.cbSize = sizeof wc;
    wc.style = CS_DROPSHADOW;
    wc.lpfnWndProc = splash_proc;
    wc.hInstance = inst;
    wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_APPSTARTING);
    wc.hIcon = LoadIconW(inst, MAKEINTRESOURCEW(1));
    wc.lpszClassName = SPLASH_CLASS;
    RegisterClassExW(&wc);
    /* 任务栏上也有她（和之后的窗口一组），不在最前面挡着别的程序 */
    g_splash = CreateWindowExW(WS_EX_LAYERED | WS_EX_APPWINDOW, SPLASH_CLASS, APP_TITLE, WS_POPUP,
                               0, 0, SPLASH_W, SPLASH_H, NULL, NULL, inst, NULL);
    if (!g_splash) { SetEvent(g_ready); return 0; }
    place_splash(g_splash);
    typedef HRESULT (WINAPI *Dwm)(HWND, DWORD, LPCVOID, DWORD);
    HMODULE dwm = LoadLibraryW(L"dwmapi.dll");
    Dwm set = dwm ? (Dwm)(void *)GetProcAddress(dwm, "DwmSetWindowAttribute") : NULL;
    if (set) { int round = 2; set(g_splash, 33, &round, sizeof round); }   /* Windows 11：圆角 */
    SetLayeredWindowAttributes(g_splash, 0, 0, LWA_ALPHA);
    g_start = GetTickCount();
    ShowWindow(g_splash, SW_SHOWNORMAL);
    SetTimer(g_splash, TIMER_ANIM, 20, NULL);
    SetTimer(g_splash, TIMER_CHECK, 250, NULL);
    SetTimer(g_splash, TIMER_FADE, 15, NULL);
    SetEvent(g_ready);
    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) { TranslateMessage(&m); DispatchMessageW(&m); }
    g_splash = NULL;
    return 0;
}

/* ---------------------------------------------------------------- 运行 Python */

/* 环境变量要两边都设：SetEnvironmentVariableW 只改 Windows 的那份（给以后开的子进程）；Python 的 os.environ 读的是
   C 运行库（UCRT，和 python3xx.dll 用的是同一个 ucrtbase）启动时拷下来的那份，只改前者 Python 里看不到
   （2026-12-02 CI：远黛.exe 里 YUANDAI_EXE 读不到，退回了 pythonw）。_wputenv_s 两份都改。 */
static void set_env(const WCHAR *name, const WCHAR *value) {
    SetEnvironmentVariableW(name, value);
    _wputenv_s(name, value);
}

static void python_env(void) {
    WCHAR v[4 * MAX_PATH + 8], a[MAX_PATH], b[MAX_PATH];
    set_env(L"YUANDAI_EXE", g_exe);
    /* 自带的 Python 平时靠 python3xx._pth 找到自己的标准库和组件；万一没认出来，这两个兜底
       （远黛启动后会把它们从环境里去掉，免得她跑你电脑上别的 Python 时被带偏：yuandai/paths.adopt_host） */
    set_env(L"PYTHONHOME", g_py);
    WCHAR pat[MAX_PATH];
    WIN32_FIND_DATAW fd;
    join(pat, g_py, L"python3*.zip");
    HANDLE h = FindFirstFileW(pat, &fd);
    a[0] = 0;
    if (h != INVALID_HANDLE_VALUE) { join(a, g_py, fd.cFileName); FindClose(h); }
    join(b, g_py, L"Lib\\site-packages");
    wsprintfW(v, L"%s;%s;%s;%s", a, g_py, b, g_app);
    set_env(L"PYTHONPATH", v);
    SetDllDirectoryW(g_py);
    typedef PVOID (WINAPI *Add)(PCWSTR);
    Add add = (Add)(void *)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "AddDllDirectory");
    if (add) add(g_py);
}

static PyMainFn load_python(void) {
    WCHAR dll[MAX_PATH], marker[MAX_PATH];
    join(marker, g_app, L"spawn-python");
    if (exists(marker) || !find_python_dll(dll)) return NULL;
    HMODULE m = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    return m ? (PyMainFn)(void *)GetProcAddress(m, "Py_Main") : NULL;
}

/* 启动画面开着的时候退回老办法：启动 pythonw 远黛.pyw，等窗口出来或者它退出 */
static int spawn_pythonw(int argc, wchar_t **argv, int first) {
    WCHAR pyw[MAX_PATH], entry[MAX_PATH];
    join(pyw, g_py, L"pythonw.exe");
    join(entry, g_app, ENTRY_NAME);
    if (!exists(pyw)) {
        fail(L"\u8fdc\u9edb\u7684\u7a0b\u5e8f\u6587\u4ef6\u4e0d\u5168\uff08\u6ca1\u6709\u81ea\u5e26\u7684 Python\uff09\uff0c\u8bf7\u91cd\u65b0\u5b89\u88c5\u4e00\u6b21\u3002");
        return 1;                                    /* 远黛的程序文件不全（没有自带的 Python），请重新安装一次。 */
    }
    static WCHAR cmd[8192];
    wsprintfW(cmd, L"\"%s\" \"%s\"", pyw, entry);
    for (int i = first; i < argc; i++) {
        int n = lstrlenW(cmd);
        if (n + lstrlenW(argv[i]) + 4 >= 8192) break;
        wsprintfW(cmd + n, L" \"%s\"", argv[i]);
    }
    STARTUPINFOW si = {0};
    si.cb = sizeof si;
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(pyw, cmd, NULL, NULL, FALSE, 0, NULL, g_app, &si, &pi)) {
        fail(L"\u8fdc\u9edb\u6ca1\u80fd\u542f\u52a8\uff08\u81ea\u5e26\u7684 Python \u6253\u4e0d\u5f00\uff09\uff0c\u8bf7\u91cd\u65b0\u5b89\u88c5\u4e00\u6b21\u3002");
        return 1;                                    /* 远黛没能启动（自带的 Python 打不开），请重新安装一次。 */
    }
    CloseHandle(pi.hThread);
    while (g_splash && WaitForSingleObject(pi.hProcess, 200) == WAIT_TIMEOUT) {}
    if (g_splash) PostMessageW(g_splash, WM_CLOSE, 0, 0);
    CloseHandle(pi.hProcess);
    return 0;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE prev, PWSTR cmdline, int show) {
    (void)inst; (void)prev; (void)cmdline; (void)show;
    int argc = 0;
    wchar_t **argv = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!argv || !locate()) {
        fail(L"\u8fdc\u9edb\u7684\u7a0b\u5e8f\u6587\u4ef6\u4e0d\u5168\uff0c\u8bf7\u91cd\u65b0\u5b89\u88c5\u4e00\u6b21\u3002");
        return 1;                                    /* 远黛的程序文件不全，请重新安装一次。 */
    }
    typedef HRESULT (WINAPI *SetId)(PCWSTR);
    SetId setid = (SetId)(void *)GetProcAddress(LoadLibraryW(L"shell32.dll"), "SetCurrentProcessExplicitAppUserModelID");
    if (setid) setid(APP_ID);                        /* 任务栏上和她的窗口、固定的图标是同一组 */
    python_env();

    /* 带了 Python 自己的参数（-m / -c / 脚本）：就是一个普通的 Python，不出启动画面 */
    int launcher = argc < 2 || lstrcmpW(argv[1], L"--quiet") == 0;
    if (!launcher) {
        PyMainFn py_main = load_python();
        if (!py_main) {
            fail(L"\u8fdc\u9edb\u81ea\u5e26\u7684 Python \u6253\u4e0d\u5f00\uff0c\u8bf7\u91cd\u65b0\u5b89\u88c5\u4e00\u6b21\u3002");
            return 1;                                /* 远黛自带的 Python 打不开，请重新安装一次。 */
        }
        return py_main(argc, argv);
    }

    int quiet = argc >= 2 && lstrcmpW(argv[1], L"--quiet") == 0;
    if (!quiet && !her_window(0)) {                  /* 远黛已经开着：她自己会把窗口拿出来，不出启动画面 */
        g_ready = CreateEventW(NULL, TRUE, FALSE, NULL);
        CloseHandle(CreateThread(NULL, 0, splash_thread, NULL, 0, NULL));
        WaitForSingleObject(g_ready, 3000);
        if (g_splash) {
            WCHAR v[32];
            wsprintfW(v, L"%u", (unsigned)(ULONG_PTR)g_splash);
            set_env(L"YUANDAI_SPLASH", v);   /* 窗口一出来远黛就请启动画面收起（yuandai/paths.close_splash） */
        }
    }

    PyMainFn py_main = load_python();
    if (!py_main) return spawn_pythonw(argc, argv, 1);
    static wchar_t *args[64];
    WCHAR entry[MAX_PATH];
    join(entry, g_app, ENTRY_NAME);
    int n = 0;
    args[n++] = argv[0];
    args[n++] = entry;
    for (int i = 1; i < argc && n < 63; i++) args[n++] = argv[i];
    args[n] = NULL;
    SetCurrentDirectoryW(g_app);
    int code = py_main(n, args);
    if (g_splash) PostMessageW(g_splash, WM_CLOSE, 0, 0);
    return code;
}
