/* 远黛.exe —— 安装文件夹最上面那个带她图标的程序（packaging/windows/build.ps1 用 zig 编译）。
 *
 * 双击它（桌面 / 开始菜单 / 任务栏上的“远黛”都指向它）：
 *   1. 马上出一个启动画面（她的图标自己的动画，没有外框，浮在桌面上）：以前点了图标要等十来秒什么都没有；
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
#define COBJMACROS
#include <windows.h>
#include <shellapi.h>
#include <objbase.h>
#include <wincodec.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <wchar.h>

#define SPLASH_CLASS L"YuanDaiSplash"
#define APP_TITLE L"\u8fdc\u9edb"                       /* 远黛 */
#define ENTRY_NAME L"\u8fdc\u9edb.pyw"                  /* 远黛.pyw */
#define APP_ID L"Alaxee.YuanDai"
#define GIVE_UP_MS 120000                                /* 两分钟还没见到窗口：启动画面自己收起来 */
#define SLOW_MS 12000                                    /* 过了这么久还没好：底下加一行字 */
#define TIMER_ANIM 1
#define TIMER_CHECK 2
#define TIMER_FADE 3

typedef int (*PyMainFn)(int, wchar_t **);

static WCHAR g_exe[MAX_PATH], g_home[MAX_PATH], g_app[MAX_PATH], g_py[MAX_PATH];
static HWND g_splash;
static HANDLE g_ready;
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

/* 启动画面就是图标自己的动画（12-03 他说：启动动画用图标本身的动画，不要外框）：
 * 没有底板、没有圆角方框和阴影，只有那幅画浮在桌面上，四周柔柔地淡进桌面（每个像素自己的透明度，UpdateLayeredWindow）。
 * 帧是 packaging/windows/splash/make.py 预先画好的 JPEG（资源 200 起是开场、300 起是循环的一次呼吸），
 * 用 Windows 自带的 WIC 解码、按屏幕缩放；透明那一圈在这里算（和软件里无框图标的圆形羽化同一条曲线）。 */
#define SPLASH_FPS 15
#define SPLASH_INTRO 63                                  /* 开场几帧（frames.json 的 intro） */
#define SPLASH_LOOP 54                                   /* 循环几帧（loop） */
#define SPLASH_LOOP_FROM 9                               /* 开场放完从循环的第几帧接上（loop_from） */
#define RES_INTRO 200
#define RES_LOOP 300
#define RES_SLOW 400

static const GUID MY_CLSID_WICImagingFactory = {0xcacaf262, 0x9370, 0x4615, {0xa1, 0x3b, 0x9f, 0x55, 0x39, 0xda, 0x4c, 0x0a}};
static const GUID MY_IID_IWICImagingFactory = {0xec5ec8a9, 0xc395, 0x4314, {0x9c, 0x77, 0x54, 0xd7, 0xa9, 0x35, 0xff, 0x70}};
static const GUID MY_WICPixelFormat32bppBGRA = {0x6fddc324, 0x4e03, 0x4bfe, {0xb1, 0x85, 0x3d, 0x77, 0x76, 0x8d, 0xc9, 0x0f}};
static const GUID MY_WICPixelFormat32bppPBGRA = {0x6fddc324, 0x4e03, 0x4bfe, {0xb1, 0x85, 0x3d, 0x77, 0x76, 0x8d, 0xc9, 0x10}};

static IWICImagingFactory *g_wic;
static HDC g_mem;                                        /* 画好的一帧（32 位预乘透明） */
static HBITMAP g_dib, g_olddib;
static BYTE *g_bits, *g_mask, *g_slow;
static int g_w, g_h, g_icon, g_slow_w, g_slow_h, g_frame = -1, g_slow_on;

/* 资源里的一张图解码成 w×h、32 位（fmt：BGRA 或预乘的 PBGRA），按屏幕缩放（Fant 插值，缩小放大都清楚） */
static int decode(int id, const GUID *fmt, int w, int h, BYTE *out) {
    HRSRC r = FindResourceW(NULL, MAKEINTRESOURCEW(id), MAKEINTRESOURCEW(10));     /* RT_RCDATA */
    if (!r || !g_wic) return 0;
    HGLOBAL g = LoadResource(NULL, r);
    BYTE *data = g ? (BYTE *)LockResource(g) : NULL;
    DWORD n = SizeofResource(NULL, r);
    if (!data || !n) return 0;
    IWICStream *st = NULL;
    IWICBitmapDecoder *dec = NULL;
    IWICBitmapFrameDecode *fr = NULL;
    IWICBitmapScaler *sc = NULL;
    IWICFormatConverter *cv = NULL;
    int ok = 0;
    if (SUCCEEDED(IWICImagingFactory_CreateStream(g_wic, &st)) &&
        SUCCEEDED(IWICStream_InitializeFromMemory(st, data, n)) &&
        SUCCEEDED(IWICImagingFactory_CreateDecoderFromStream(g_wic, (IStream *)st, NULL, WICDecodeMetadataCacheOnDemand, &dec)) &&
        SUCCEEDED(IWICBitmapDecoder_GetFrame(dec, 0, &fr)) &&
        SUCCEEDED(IWICImagingFactory_CreateBitmapScaler(g_wic, &sc)) &&
        SUCCEEDED(IWICBitmapScaler_Initialize(sc, (IWICBitmapSource *)fr, (UINT)w, (UINT)h, WICBitmapInterpolationModeFant)) &&
        SUCCEEDED(IWICImagingFactory_CreateFormatConverter(g_wic, &cv)) &&
        SUCCEEDED(IWICFormatConverter_Initialize(cv, (IWICBitmapSource *)sc, fmt, WICBitmapDitherTypeNone, NULL, 0.0, WICBitmapPaletteTypeCustom)) &&
        SUCCEEDED(IWICFormatConverter_CopyPixels(cv, NULL, (UINT)w * 4, (UINT)(w * h * 4), out)))
        ok = 1;
    if (cv) IWICFormatConverter_Release(cv);
    if (sc) IWICBitmapScaler_Release(sc);
    if (fr) IWICBitmapFrameDecode_Release(fr);
    if (dec) IWICBitmapDecoder_Release(dec);
    if (st) IWICStream_Release(st);
    return ok;
}

/* 圆形羽化：半径 68% 以内不透明，到 88% 处剩一半，到边上没了（build_icons.BARE_MASK） */
static BYTE feather(double t) {
    double a = t <= 0.68 ? 1.0 : t <= 0.88 ? 1.0 - (t - 0.68) / 0.2 * 0.5 : t < 1.0 ? 0.5 * (1.0 - (t - 0.88) / 0.12) : 0.0;
    return (BYTE)(a * 255.0 + 0.5);
}

static void free_canvas(void) {
    if (g_mem) { SelectObject(g_mem, g_olddib); DeleteDC(g_mem); g_mem = NULL; }
    if (g_dib) { DeleteObject(g_dib); g_dib = NULL; }
    free(g_mask); g_mask = NULL;
    free(g_slow); g_slow = NULL;
    g_bits = NULL;
}

/* 按这块屏幕的缩放准备画布：图标 200 像素（100% 时），下面留一行字的地方 */
static int canvas(HWND h) {
    int d = dpi_of(h);
    int icon = MulDiv(200, d, 96), sw = MulDiv(300, d, 96), sh = MulDiv(32, d, 96);
    int w = icon > sw ? icon : sw, ht = icon + MulDiv(8, d, 96) + sh;
    if (g_mem && w == g_w && ht == g_h) return 1;
    free_canvas();
    BITMAPINFO bi = {0};
    bi.bmiHeader.biSize = sizeof bi.bmiHeader;
    bi.bmiHeader.biWidth = w;
    bi.bmiHeader.biHeight = -ht;                         /* 自上而下 */
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    HDC screen = GetDC(NULL);
    void *bits = NULL;
    g_dib = CreateDIBSection(screen, &bi, DIB_RGB_COLORS, &bits, NULL, 0);
    g_mem = CreateCompatibleDC(screen);
    ReleaseDC(NULL, screen);
    if (!g_dib || !g_mem || !bits) { free_canvas(); return 0; }
    g_olddib = SelectObject(g_mem, g_dib);
    g_bits = (BYTE *)bits;
    g_w = w; g_h = ht; g_icon = icon; g_frame = -1;
    g_mask = (BYTE *)malloc((size_t)icon * icon);
    if (g_mask) {
        double c = icon / 2.0;
        for (int y = 0; y < icon; y++)
            for (int x = 0; x < icon; x++) {
                double dx = x + 0.5 - c, dy = y + 0.5 - c;
                g_mask[y * icon + x] = feather(sqrt(dx * dx + dy * dy) / c);
            }
    }
    g_slow_w = sw; g_slow_h = sh;
    g_slow = (BYTE *)malloc((size_t)sw * sh * 4);
    if (g_slow && !decode(RES_SLOW, &MY_WICPixelFormat32bppPBGRA, sw, sh, g_slow)) { free(g_slow); g_slow = NULL; }
    SetWindowPos(h, NULL, 0, 0, w, ht, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE);
    return 1;
}

static int frame_now(void) {
    DWORD k = (GetTickCount() - g_start) * SPLASH_FPS / 1000;
    if (k < SPLASH_INTRO) return RES_INTRO + (int)k;
    return RES_LOOP + (int)((SPLASH_LOOP_FROM + (k - SPLASH_INTRO)) % SPLASH_LOOP);
}

/* 画这一刻的那一帧（帧没变、字没变就不重画） */
static void compose(HWND h) {
    if (!canvas(h)) return;
    int id = frame_now(), slow = GetTickCount() - g_start > SLOW_MS;
    if (id == g_frame && slow == g_slow_on) return;
    BYTE *px = (BYTE *)malloc((size_t)g_icon * g_icon * 4);
    if (!px) return;
    if (!decode(id, &MY_WICPixelFormat32bppBGRA, g_icon, g_icon, px)) { free(px); return; }
    g_frame = id; g_slow_on = slow;
    memset(g_bits, 0, (size_t)g_w * g_h * 4);
    int ox = (g_w - g_icon) / 2;
    for (int y = 0; y < g_icon; y++) {
        BYTE *dst = g_bits + ((size_t)y * g_w + ox) * 4, *src = px + (size_t)y * g_icon * 4;
        for (int x = 0; x < g_icon; x++, dst += 4, src += 4) {
            unsigned a = g_mask ? g_mask[y * g_icon + x] : 255;
            dst[0] = (BYTE)(src[0] * a / 255); dst[1] = (BYTE)(src[1] * a / 255); dst[2] = (BYTE)(src[2] * a / 255); dst[3] = (BYTE)a;
        }
    }
    free(px);
    if (slow && g_slow) {                                /* 还在准备，第一次打开会慢一点…… */
        int sx = (g_w - g_slow_w) / 2, sy = g_h - g_slow_h;
        for (int y = 0; y < g_slow_h; y++)
            memcpy(g_bits + ((size_t)(sy + y) * g_w + sx) * 4, g_slow + (size_t)y * g_slow_w * 4, (size_t)g_slow_w * 4);
    }
}

/* 交给 Windows 显示（淡入淡出只改整体透明度，不用重画） */
static void present(HWND h) {
    if (!g_mem) return;
    RECT r;
    GetWindowRect(h, &r);
    POINT pos = { r.left, r.top }, zero = { 0, 0 };
    SIZE size = { g_w, g_h };
    BLENDFUNCTION bf = { AC_SRC_OVER, 0, (BYTE)(g_alpha < 0 ? 0 : g_alpha > 255 ? 255 : g_alpha), AC_SRC_ALPHA };
    HDC screen = GetDC(NULL);
    UpdateLayeredWindow(h, screen, &pos, &size, g_mem, &zero, 0, &bf, ULW_ALPHA);
    ReleaseDC(NULL, screen);
}

static void place_splash(HWND h) {
    POINT pt;
    GetCursorPos(&pt);
    MONITORINFO mi = {0};
    mi.cbSize = sizeof mi;
    GetMonitorInfoW(MonitorFromPoint(pt, MONITOR_DEFAULTTOPRIMARY), &mi);
    canvas(h);
    RECT a = mi.rcWork;
    SetWindowPos(h, NULL, a.left + (a.right - a.left - g_w) / 2, a.top + (a.bottom - a.top - g_h) / 2 - g_h / 8, g_w, g_h,
                 SWP_NOZORDER | SWP_NOACTIVATE);
}

static LRESULT CALLBACK splash_proc(HWND h, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
    case WM_TIMER:
        if (wp == TIMER_ANIM) {
            compose(h);
            present(h);
        } else if (wp == TIMER_CHECK) {
            if (her_window(1) || GetTickCount() - g_start > GIVE_UP_MS) PostMessageW(h, WM_CLOSE, 0, 0);
        } else if (wp == TIMER_FADE) {
            g_alpha += g_closing ? -40 : 32;
            if (g_alpha >= 255) { g_alpha = 255; KillTimer(h, TIMER_FADE); }
            if (g_alpha <= 0) { DestroyWindow(h); return 0; }
            present(h);
        }
        return 0;
    case WM_CLOSE:                                   /* 远黛（desktop.py）或者上面的检查说“窗口出来了”：淡出 */
        if (!g_closing) { g_closing = 1; KillTimer(h, TIMER_CHECK); SetTimer(h, TIMER_FADE, 15, NULL); }
        return 0;
    case WM_DPICHANGED: {
        RECT *r = (RECT *)lp;
        SetWindowPos(h, NULL, r->left, r->top, r->right - r->left, r->bottom - r->top, SWP_NOZORDER | SWP_NOACTIVATE);
        compose(h);
        present(h);
        return 0;
    }
    case WM_NCHITTEST:
        return HTCAPTION;                            /* 挡住了别的东西可以拖开（透明的地方点得穿） */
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

    HRESULT co = CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    if (FAILED(CoCreateInstance(&MY_CLSID_WICImagingFactory, NULL, CLSCTX_INPROC_SERVER, &MY_IID_IWICImagingFactory, (void **)&g_wic)))
        g_wic = NULL;
    HINSTANCE inst = GetModuleHandleW(NULL);
    if (!g_wic || !FindResourceW(inst, MAKEINTRESOURCEW(RES_INTRO), MAKEINTRESOURCEW(10))) {
        SetEvent(g_ready);                           /* 画不出来就不出启动画面（窗口照常会出来） */
        if (SUCCEEDED(co)) CoUninitialize();
        return 0;
    }
    WNDCLASSEXW wc = {0};
    wc.cbSize = sizeof wc;
    wc.lpfnWndProc = splash_proc;
    wc.hInstance = inst;
    wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_APPSTARTING);
    wc.hIcon = LoadIconW(inst, MAKEINTRESOURCEW(1));
    wc.lpszClassName = SPLASH_CLASS;
    RegisterClassExW(&wc);
    /* 任务栏上也有她（和之后的窗口一组），不在最前面挡着别的程序 */
    g_splash = CreateWindowExW(WS_EX_LAYERED | WS_EX_APPWINDOW, SPLASH_CLASS, APP_TITLE, WS_POPUP,
                               0, 0, 200, 200, NULL, NULL, inst, NULL);
    if (!g_splash) { SetEvent(g_ready); if (SUCCEEDED(co)) CoUninitialize(); return 0; }
    g_start = GetTickCount();
    place_splash(g_splash);
    g_alpha = 0;
    compose(g_splash);
    present(g_splash);                               /* 先把第一帧交给它（完全透明），再显示：不会闪一块黑 */
    ShowWindow(g_splash, SW_SHOWNORMAL);
    SetTimer(g_splash, TIMER_ANIM, 1000 / SPLASH_FPS, NULL);
    SetTimer(g_splash, TIMER_CHECK, 250, NULL);
    SetTimer(g_splash, TIMER_FADE, 15, NULL);
    SetEvent(g_ready);
    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) { TranslateMessage(&m); DispatchMessageW(&m); }
    g_splash = NULL;
    free_canvas();
    if (g_wic) { IWICImagingFactory_Release(g_wic); g_wic = NULL; }
    if (SUCCEEDED(co)) CoUninitialize();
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
