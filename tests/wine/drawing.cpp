/* Checks patches 0003 and 0004: SVG documents and windows inside a window of another process.
 * Build: x86_64-w64-mingw32-g++ -O1 -municode -static drawing.cpp -o drawing.exe -ld2d1 -lole32 -lwindowscodecs -lshlwapi -lgdi32 -luuid */
#define WINVER 0x0A00
#define _WIN32_WINNT 0x0A00
#include <initguid.h>
#include <windows.h>
#include <d2d1_3.h>
#include <d2d1svg.h>
#include <shlwapi.h>
#include <wincodec.h>
#include <stdio.h>
#include <string.h>

static int failed;
#define CHECK(c, ...) do { int ok_ = !!(c); failed += !ok_; printf("%s  ", ok_ ? "ok  " : "FAIL"); printf(__VA_ARGS__); puts(""); fflush(stdout); } while (0)

/* ---- 0003 d2d1 ---- */
enum { SIDE = 100 };
static IWICBitmap *bitmap;
static ID2D1DeviceContext5 *context;

static HRESULT draw(const char *text, float viewport, const D2D1_MATRIX_3X2_F &matrix, float later = 0)
{
    IStream *stream = text ? SHCreateMemStream((const BYTE *)text, strlen(text)) : NULL;
    ID2D1SvgDocument *doc = NULL;
    HRESULT hr;

    context->BeginDraw();
    context->Clear(NULL);
    context->SetTransform(matrix);
    hr = context->CreateSvgDocument(stream, D2D1::SizeF(viewport, viewport), &doc);
    if (SUCCEEDED(hr))
    {
        if (later) doc->SetViewportSize(D2D1::SizeF(later, later));
        context->DrawSvgDocument(doc);
        doc->Release();
    }
    if (stream) stream->Release();
    HRESULT end = context->EndDraw();
    return FAILED(hr) ? hr : end;
}

static DWORD pixel(int x, int y)
{
    WICRect r = { x, y, 1, 1 };
    DWORD value = 0;
    bitmap->CopyPixels(&r, 4, 4, (BYTE *)&value);
    return value;
}

static void test_svg(void)
{
    static const char square[] = "<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'><rect width='10' height='10' fill='#f00'/></svg>";
    static const char half[] = "<svg viewBox='0 0 10 10'><rect width='5' height='10' fill='#00f'/></svg>";
    static const char glass[] = "<svg width='10px' height='10px'><rect width='10' height='10' fill='#fff' fill-opacity='0.5'/></svg>";
    D2D1_RENDER_TARGET_PROPERTIES desc = D2D1::RenderTargetProperties(D2D1_RENDER_TARGET_TYPE_DEFAULT,
            D2D1::PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM, D2D1_ALPHA_MODE_PREMULTIPLIED), 96.0f, 96.0f);
    ID2D1RenderTarget *target;
    IWICImagingFactory *wic;
    ID2D1Factory *factory;
    HRESULT hr;
    DWORD c;

    CoInitialize(NULL);
    hr = CoCreateInstance(CLSID_WICImagingFactory, NULL, CLSCTX_INPROC_SERVER, IID_IWICImagingFactory, (void **)&wic);
    if (SUCCEEDED(hr)) hr = wic->CreateBitmap(SIDE, SIDE, GUID_WICPixelFormat32bppPBGRA, WICBitmapCacheOnDemand, &bitmap);
    if (SUCCEEDED(hr)) hr = D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, &factory);
    if (SUCCEEDED(hr)) hr = factory->CreateWicBitmapRenderTarget(bitmap, desc, &target);
    if (SUCCEEDED(hr)) hr = target->QueryInterface(__uuidof(ID2D1DeviceContext5), (void **)&context);
    CHECK(SUCCEEDED(hr), "a drawing surface with SVG functions %08lx", hr);
    if (FAILED(hr)) return;

    hr = draw(square, 50, D2D1::Matrix3x2F::Translation(20, 30));
    CHECK(SUCCEEDED(hr) && pixel(20, 30) == 0xffff0000 && pixel(29, 39) == 0xffff0000, "a square fills its pixels %08lx %08lx", hr, pixel(20, 30));
    CHECK(!pixel(19, 30) && !pixel(30, 30) && !pixel(20, 29) && !pixel(20, 40), "and no others");
    draw(square, 50, D2D1::Matrix3x2F::Translation(20.5f, 30));
    c = pixel(20, 35);
    CHECK((c >> 24) > 100 && (c >> 24) < 155 && pixel(25, 35) == 0xffff0000, "half a pixel to the right %08lx", c);
    draw(square, 50, D2D1::Matrix3x2F::Scale(3, 3));
    CHECK(pixel(29, 29) == 0xffff0000 && !pixel(30, 29), "enlarged three times it stays sharp");
    draw(square, 50, D2D1::Matrix3x2F(4, 0, 0, 2, 0, 0));
    CHECK(pixel(37, 17) == 0xffff0000 && !pixel(42, 10) && !pixel(10, 22), "different scales for width and height");
    draw(square, 50, D2D1::Matrix3x2F::Rotation(45) * D2D1::Matrix3x2F::Translation(50, 50));
    CHECK(pixel(50, 57) == 0xffff0000 && !pixel(56, 51), "rotated");
    draw(half, 40, D2D1::Matrix3x2F::Identity());
    CHECK(pixel(19, 39) == 0xff0000ff && !pixel(20, 20) && !pixel(10, 40), "without a size it fills the viewport");
    draw(half, 40, D2D1::Matrix3x2F::Identity(), 80);
    CHECK(pixel(39, 79) == 0xff0000ff && !pixel(41, 20), "also after the viewport has changed");
    draw(glass, 50, D2D1::Matrix3x2F::Identity());
    c = pixel(5, 5);
    CHECK((c >> 24) > 125 && (c >> 24) < 130 && (c & 0xff) == (c >> 24), "half transparent white %08lx", c);
    CHECK(SUCCEEDED(draw(NULL, 50, D2D1::Matrix3x2F::Identity())) && !pixel(5, 5), "a document without contents");
    CHECK(SUCCEEDED(draw("<svg><path d='M0", 50, D2D1::Matrix3x2F::Identity())), "a damaged document");
    CHECK(FAILED(draw(square, 0, D2D1::Matrix3x2F::Identity())), "a viewport without a size is an error");
}

/* ---- 0004 win32u ---- */
/* Draws like msedgewebview2.exe: keeps one device context for a window inside a window of the other process. */
static int guest(HWND parent)
{
    HANDLE ready = OpenEventW(EVENT_ALL_ACCESS, FALSE, L"nx-draw ready"), go = OpenEventW(EVENT_ALL_ACCESS, FALSE, L"nx-draw go");
    HWND hwnd = CreateWindowW(L"static", L"", WS_CHILD | WS_VISIBLE, 0, 0, 300, 300, parent, NULL, NULL, NULL);
    HDC dc = GetDC(hwnd);
    RECT before, after;
    MSG msg;

    GetClipBox(dc, &before);
    SetEvent(ready);
    while (MsgWaitForMultipleObjects(1, &go, FALSE, 10000, QS_ALLINPUT) == WAIT_OBJECT_0 + 1)
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
    GetClipBox(dc, &after);
    return before.right * 1000 + after.right;
}

static void test_foreign_window(const WCHAR *self)
{
    HANDLE ready = CreateEventW(NULL, FALSE, FALSE, L"nx-draw ready"), go = CreateEventW(NULL, TRUE, FALSE, L"nx-draw go");
    HWND top = CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, L"static", L"", WS_POPUP | WS_VISIBLE, 0, 0, 200, 200, NULL, NULL, NULL, NULL);
    HWND panel = CreateWindowW(L"static", L"", WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN, 0, 0, 50, 50, top, NULL, NULL, NULL);
    STARTUPINFOW si = { sizeof(si) };
    PROCESS_INFORMATION pi;
    WCHAR cmd[MAX_PATH + 30];
    DWORD code = 0;
    MSG msg;

    wsprintfW(cmd, L"\"%s\" %u", self, HandleToUlong(panel));
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) { CHECK(0, "start the other process"); return; }
    while (MsgWaitForMultipleObjects(1, &ready, FALSE, 10000, QS_ALLINPUT) == WAIT_OBJECT_0 + 1)
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
    SetWindowPos(panel, 0, 0, 0, 150, 150, SWP_NOZORDER | SWP_NOMOVE);
    SetEvent(go);
    while (MsgWaitForMultipleObjects(1, &pi.hProcess, FALSE, 10000, QS_ALLINPUT) == WAIT_OBJECT_0 + 1)
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
    GetExitCodeProcess(pi.hProcess, &code);
    CHECK(code == 50150, "the other process sees the new size of our window, %lu", code);
    DestroyWindow(top);
}

int wmain(int argc, WCHAR **argv)
{
    if (argc > 1) return guest((HWND)ULongToHandle(wcstoul(argv[1], NULL, 10)));
    test_svg();
    test_foreign_window(argv[0]);
    printf("%d failed\n", failed);
    return failed;
}
