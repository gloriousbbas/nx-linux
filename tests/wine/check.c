/* Checks the behaviour that the patches in ../../patches add to Wine.
 * Build: x86_64-w64-mingw32-gcc -O1 -municode check.c -o check.exe -lhttpapi -lgdi32 -luser32 -lole32 -ld2d1 -lmsi -luuid */
#define COBJMACROS
#define WINVER 0x0A00
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <http.h>
#include <msi.h>
#include <msiquery.h>
#include <stdio.h>
#include <stdint.h>

static int failed;
#define CHECK(c, ...) do { int ok_ = !!(c); failed += !ok_; printf("%s  ", ok_ ? "ok  " : "FAIL"); printf(__VA_ARGS__); puts(""); fflush(stdout); } while (0)

/* ---- 0005 httpapi ---- */
static HANDLE queue;
static DWORD WINAPI waiter(void *arg)
{
    static BYTE buf[4096];
    ULONG got = 0;
    return HttpReceiveHttpRequest(queue, HTTP_NULL_ID, 0, (HTTP_REQUEST *)buf, sizeof(buf), &got, NULL);
}

static void test_httpapi(void)
{
    ULONG (WINAPI *shutdown)(HANDLE) = (void *)GetProcAddress(GetModuleHandleW(L"httpapi.dll"), "HttpShutdownRequestQueue");
    HTTPAPI_VERSION v = HTTPAPI_VERSION_2;
    DWORD code = 0, wait;
    ULONG r = HttpInitialize(v, HTTP_INITIALIZE_SERVER, NULL);
    HANDLE t;

    CHECK(!r, "HttpInitialize %lu", r);
    r = HttpCreateRequestQueue(v, NULL, NULL, 0, &queue);
    CHECK(!r, "HttpCreateRequestQueue %lu", r);
    if (r) return;
    r = shutdown(queue);
    CHECK(!r, "shutdown of an idle queue %lu", r);
    t = CreateThread(NULL, 0, waiter, NULL, 0, NULL);
    CHECK(WaitForSingleObject(t, 500) == WAIT_TIMEOUT, "receiver waits");
    r = shutdown(queue);
    wait = WaitForSingleObject(t, 3000);
    GetExitCodeThread(t, &code);
    CHECK(!r && !wait && code == ERROR_OPERATION_ABORTED, "shutdown wakes the receiver: %lu wait %lu code %lu", r, wait, code);
    CHECK(!HttpCloseRequestQueue(queue), "close");
}

/* ---- 0006 ucrtbase ---- */
static void test_watson(const WCHAR *self)
{
    STARTUPINFOW si = { sizeof(si) };
    PROCESS_INFORMATION pi;
    WCHAR cmd[MAX_PATH + 20];
    DWORD code = 0;

    swprintf(cmd, ARRAYSIZE(cmd), L"\"%ls\" watson", self);
    CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi);
    WaitForSingleObject(pi.hProcess, 10000);
    GetExitCodeProcess(pi.hProcess, &code);
    CHECK(code == 0xC0000417 || code == 0xC0000409, "_invoke_watson ends the process: %08lx", code);
}

/* ---- 0001, 0007 user32 ---- */
static int text_height(HDC dc, const WCHAR *s, int width, UINT flags)
{
    RECT r = { 0, 0, width, 0 };
    return DrawTextW(dc, s, -1, &r, DT_CALCRECT | DT_WORDBREAK | flags);
}

static void test_drawtext(void)
{
    HDC dc = CreateCompatibleDC(NULL);
    SIZE all, half;
    int line;

    GetTextExtentPoint32W(dc, L"wwww-wwww", 9, &all);
    GetTextExtentPoint32W(dc, L"wwww-", 5, &half);
    line = text_height(dc, L"w", 1000, 0);
    CHECK(text_height(dc, L"wwww-wwww", half.cx + 2, 0) == line, "no line break after a hyphen");
    CHECK(text_height(dc, L"wwww wwww", half.cx + 2, 0) == 2 * line, "line break at a space");
    CHECK(text_height(dc, L"wwww/wwww.wwww", half.cx + 2, 0) == line, "no line break inside a path");
    CHECK(text_height(dc, L"\x4e2d\x6587\x4e2d\x6587\x4e2d\x6587", 3, 0) > line, "line break between CJK characters");
    /* must come back at all, whatever the width: NX used to hang here */
    for (int w = 0; w < 60; w++)
    {
        RECT r = { 0, 0, w, 40 };
        DrawTextW(dc, L"a-b c\x00ad-d  \x4e2d-e\tf.g/h", -1, &r, DT_WORDBREAK | DT_EDITCONTROL);
        DrawTextW(dc, L"a-b c\x00ad-d  \x4e2d-e\tf.g/h", -1, &r, DT_WORDBREAK | DT_END_ELLIPSIS | DT_NOFULLWIDTHCHARBREAK);
    }
    CHECK(1, "DrawText returns for every width");
    DeleteDC(dc);
}

static void test_popup(void)
{
    BOOL (WINAPI *calc)(const POINT *, const SIZE *, UINT, RECT *, RECT *) =
        (void *)GetProcAddress(GetModuleHandleW(L"user32.dll"), "CalculatePopupWindowPosition");
    BOOL (WINAPI *skip)(UINT32) = (void *)GetProcAddress(GetModuleHandleW(L"user32.dll"), "SkipPointerFrameMessages");
    MONITORINFO mi = { sizeof(mi) };
    POINT p = { 0, 0 };
    SIZE s = { 200, 100 };
    RECT r, x, m;

    CHECK(calc && skip, "user32 exports");
    if (!calc || !skip) return;
    GetMonitorInfoW(MonitorFromPoint(p, MONITOR_DEFAULTTOPRIMARY), &mi);
    m = mi.rcMonitor;
    p.x = m.left + 300; p.y = m.top + 300;
    CHECK(calc(&p, &s, 0, NULL, &r) && r.left == p.x && r.top == p.y && r.right == p.x + 200, "popup at the anchor");
    CHECK(calc(&p, &s, TPM_RIGHTALIGN | TPM_BOTTOMALIGN, NULL, &r) && r.right == p.x && r.bottom == p.y, "right and bottom alignment");
    p.x = m.right - 1; p.y = m.bottom - 1;
    CHECK(calc(&p, &s, 0, NULL, &r) && r.right == m.right && r.bottom == m.bottom, "popup stays on the monitor");
    p.x = m.left + 300; p.y = m.top + 300;
    SetRect(&x, p.x - 10, p.y - 10, p.x + 50, p.y + 20);
    CHECK(calc(&p, &s, TPM_VERTICAL, &x, &r) && r.top == x.bottom && r.left == p.x, "vertical: below the excluded area");
    CHECK(calc(&p, &s, 0, &x, &r) && r.left == x.right && r.top == p.y, "horizontal: right of the excluded area");
    CHECK(!calc(NULL, &s, 0, NULL, &r) && GetLastError() == ERROR_INVALID_PARAMETER, "no anchor is an error");
    CHECK(skip(1), "SkipPointerFrameMessages");
}

/* ---- 0002 dssenh ---- */
static void test_dsa(void)
{
    HCRYPTPROV prov = 0;
    HCRYPTKEY key = 0, imported = 0;
    HCRYPTHASH hash = 0;
    BYTE sig[64], blob[2048];
    DWORD len, bits = 0, n;
    BOOL ret;

    ret = CryptAcquireContextW(&prov, NULL, NULL, PROV_DSS_DH, CRYPT_VERIFYCONTEXT);
    CHECK(ret, "DSS provider %08lx", GetLastError());
    ret = CryptGenKey(prov, AT_SIGNATURE, (1024 << 16) | CRYPT_EXPORTABLE, &key);
    CHECK(ret, "generate a DSA key %08lx", GetLastError());
    if (!ret) return;
    len = sizeof(bits);
    ret = CryptGetKeyParam(key, KP_KEYLEN, (BYTE *)&bits, &len, 0);
    CHECK(ret && bits == 1024, "key length %lu", bits);
    CryptCreateHash(prov, CALG_SHA1, 0, 0, &hash);
    CryptHashData(hash, (const BYTE *)"nx", 2, 0);
    len = sizeof(sig);
    ret = CryptSignHashW(hash, AT_SIGNATURE, NULL, 0, sig, &len);
    CHECK(ret && len == 40, "sign, %lu bytes", len);
    n = sizeof(blob);
    ret = CryptExportKey(key, 0, PUBLICKEYBLOB, 0, blob, &n);
    CHECK(ret, "export the public key %08lx", GetLastError());
    ret = CryptImportKey(prov, blob, n, 0, 0, &imported);
    CHECK(ret, "import the public key %08lx", GetLastError());
    ret = ret && CryptVerifySignatureW(hash, sig, len, imported, NULL, 0);
    CHECK(ret, "verify with the imported key %08lx", GetLastError());
    sig[3] ^= 1;
    CHECK(!CryptVerifySignatureW(hash, sig, len, imported, NULL, 0), "a changed signature is refused");
    sig[3] ^= 1;

    {   /* version 3 blobs, laid out as in "DSS Version 3 Private Key BLOBs" and "... Public Key BLOBs" on learn.microsoft.com */
        enum { P = 128, Q = 20, HEAD = sizeof(BLOBHEADER) + sizeof(DSSPUBKEY) };
        BYTE priv[1024], v3[1024], sig2[40], *to;
        DWORD privlen = sizeof(priv), len2, is_private, with_j;

        ret = CryptExportKey(key, 0, PRIVATEKEYBLOB, 0, priv, &privlen); /* version 2: P, Q, G, X, counter, seed */
        CHECK(ret && privlen == HEAD + P + Q + P + Q + 24, "export the private key, %lu bytes", privlen);
        for (is_private = 0; is_private < 2; is_private++) for (with_j = 0; with_j < 2; with_j++)
        {
            DWORD sizes[4] = { P * 8, Q * 8, with_j ? 108 * 8 : 0, Q * 8 };
            memcpy(v3, priv, sizeof(BLOBHEADER));
            v3[0] = is_private ? PRIVATEKEYBLOB : PUBLICKEYBLOB;
            v3[1] = 3;
            to = v3 + sizeof(BLOBHEADER);
            memcpy(to, is_private ? "DSS4" : "DSS3", 4); to += 4;
            memcpy(to, sizes, is_private ? 16 : 12); to += is_private ? 16 : 12;
            memcpy(to, priv + HEAD + P + Q + P + Q, 24); to += 24;                     /* counter and seed */
            memcpy(to, priv + HEAD, P + Q + P); to += P + Q + P;
            if (with_j) { memset(to, 0x55, 108); to += 108; }                          /* J is not needed */
            memcpy(to, blob + HEAD + P + Q + P, P); to += P;                           /* Y from the public key */
            if (is_private) { memcpy(to, priv + HEAD + P + Q + P, Q); to += Q; }
            imported = 0;
            ret = CryptImportKey(prov, v3, to - v3, 0, 0, &imported);
            CHECK(ret, "import a version 3 %s key%s %08lx", is_private ? "private" : "public", with_j ? " with J" : "", GetLastError());
            if (ret && is_private)
            {
                len2 = sizeof(sig2);
                ret = CryptSignHashW(hash, AT_SIGNATURE, NULL, 0, sig2, &len2);
                CHECK(ret && CryptVerifySignatureW(hash, sig2, len2, key, NULL, 0), "it signs for the original key");
            }
            else if (ret) CHECK(CryptVerifySignatureW(hash, sig, len, imported, NULL, 0), "it verifies the original signature");
            CHECK(!CryptImportKey(prov, v3, to - v3 - 1, 0, 0, &imported), "one byte less is refused");
        }
    }

    {   /* a version 3 blob that ends right after its header, followed by an unreadable page */
        BYTE *page = VirtualAlloc(NULL, 8192, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        DWORD old, size = sizeof(BLOBHEADER) + sizeof(DSSPUBKEY);
        BLOBHEADER *hdr = (BLOBHEADER *)(page + 4096 - size);
        DSSPUBKEY *dss = (DSSPUBKEY *)(hdr + 1);
        VirtualProtect(page + 4096, 4096, PAGE_NOACCESS, &old);
        hdr->bType = PUBLICKEYBLOB;
        hdr->bVersion = 3;
        hdr->aiKeyAlg = CALG_DSS_SIGN;
        dss->magic = 0x34535344; /* "DSS4" */
        dss->bitlen = 1024;
        CHECK(!CryptImportKey(prov, (BYTE *)hdr, size, 0, 0, &imported), "a cut key is refused without reading past its end");
    }
}

/* ---- 0010 msi ---- */
static void test_format(void)
{
    static const WCHAR *sql[] = {
        L"CREATE TABLE `Property` (`Property` CHAR(72) NOT NULL, `Value` CHAR(0) NOT NULL PRIMARY KEY `Property`)",
        L"INSERT INTO `Property` (`Property`,`Value`) VALUES ('ProductCode','{12345678-1234-1234-1234-123456789013}')",
        L"INSERT INTO `Property` (`Property`,`Value`) VALUES ('ProductVersion','1.0.0')",
        L"INSERT INTO `Property` (`Property`,`Value`) VALUES ('ProductName','t')",
        L"INSERT INTO `Property` (`Property`,`Value`) VALUES ('ProductLanguage','1033')",
        L"INSERT INTO `Property` (`Property`,`Value`) VALUES ('Manufacturer','t')" };
    static const WCHAR *text[][2] = {
        { L"[{\"Code\":\"{F2F1}\",\"Type\":\"Main\"}]", L"[{\"Code\":\"{F2F1}\",\"Type\":\"Main\"}]" },
        { L"a[Prop]b", L"avalueb" }, { L"{x[None]y}", L"" }, { L"[None]", L"" } };
    MSIHANDLE db = 0, info, view, package = 0, rec;
    WCHAR file[MAX_PATH], name[32], out[200];
    UINT ret, i;
    DWORD len;

    GetTempPathW(MAX_PATH - 20, file);
    lstrcatW(file, L"nx-check.msi");
    MsiSetInternalUI(INSTALLUILEVEL_NONE, NULL);
    ret = MsiOpenDatabaseW(file, MSIDBOPEN_CREATE, &db);
    MsiGetSummaryInformationW(db, NULL, 10, &info);
    MsiSummaryInfoSetPropertyW(info, 7, VT_LPSTR, 0, NULL, L"x64;1033");
    MsiSummaryInfoSetPropertyW(info, 9, VT_LPSTR, 0, NULL, L"{12345678-1234-1234-1234-123456789012}");
    MsiSummaryInfoSetPropertyW(info, 14, VT_I4, 200, NULL, NULL);
    MsiSummaryInfoSetPropertyW(info, 15, VT_I4, 0, NULL, NULL);
    MsiSummaryInfoPersist(info);
    MsiCloseHandle(info);
    for (i = 0; i < ARRAYSIZE(sql); i++)
    {
        MsiDatabaseOpenViewW(db, sql[i], &view);
        MsiViewExecute(view, 0);
        MsiCloseHandle(view);
    }
    MsiDatabaseCommit(db);
    wsprintfW(name, L"#%lu", db);
    if (!ret) ret = MsiOpenPackageW(name, &package);
    CHECK(!ret, "open an installer package %u", ret);
    MsiSetPropertyW(package, L"Prop", L"value");
    for (i = 0; !ret && i < ARRAYSIZE(text); i++)
    {
        rec = MsiCreateRecord(1);
        MsiRecordSetStringW(rec, 0, text[i][0]);
        len = ARRAYSIZE(out);
        out[0] = 0;
        MsiFormatRecordW(package, rec, out, &len);
        CHECK(!lstrcmpW(out, text[i][1]), "installer text %ls -> %ls", text[i][0], out);
        MsiCloseHandle(rec);
    }
    MsiCloseHandle(package);
    MsiCloseHandle(db);
    DeleteFileW(file);
}

/* ---- 0011 ole32 ---- */
static HRESULT WINAPI target_query(IDropTarget *t, REFIID iid, void **out) { *out = t; return S_OK; }
static ULONG WINAPI target_ref(IDropTarget *t) { return 2; }
static HRESULT WINAPI target_over(IDropTarget *t, DWORD keys, POINTL pt, DWORD *effect) { return S_OK; }
static HRESULT WINAPI target_leave(IDropTarget *t) { return S_OK; }
static HRESULT WINAPI target_drop(IDropTarget *t, IDataObject *data, DWORD keys, POINTL pt, DWORD *effect) { return S_OK; }
static IDropTargetVtbl target_vtbl = { target_query, target_ref, target_ref, target_drop, target_over, target_leave, target_drop };
static IDropTarget target = { &target_vtbl };

/* A child process owns a window that takes dropped files, like msedgewebview2.exe does */
static int drop_child(void)
{
    HWND hwnd = CreateWindowW(L"static", L"nx-check drop", 0, 0, 0, 10, 10, NULL, NULL, NULL, NULL);
    HANDLE ready = OpenEventW(EVENT_ALL_ACCESS, FALSE, L"nx-check ready"), stop = OpenEventW(EVENT_ALL_ACCESS, FALSE, L"nx-check stop");
    MSG msg;

    OleInitialize(NULL);
    if (RegisterDragDrop(hwnd, &target)) return 1;
    SetEvent(ready);
    while (MsgWaitForMultipleObjects(1, &stop, FALSE, 10000, QS_ALLINPUT) == WAIT_OBJECT_0 + 1)
        while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) DispatchMessageW(&msg);
    return RevokeDragDrop(hwnd) ? 2 : 0;
}

static void test_revoke(const WCHAR *self)
{
    HANDLE ready = CreateEventW(NULL, FALSE, FALSE, L"nx-check ready"), stop = CreateEventW(NULL, TRUE, FALSE, L"nx-check stop");
    STARTUPINFOW si = { sizeof(si) };
    PROCESS_INFORMATION pi;
    WCHAR cmd[MAX_PATH + 10];
    DWORD code = ~0u;
    HRESULT hr;

    OleInitialize(NULL);
    wsprintfW(cmd, L"\"%s\" drop", self);
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, NULL, &si, &pi)) { CHECK(0, "start the drop process"); return; }
    CHECK(!WaitForSingleObject(ready, 10000), "a drop target in another process");
    fflush(stdout);
    /* unpatched Wine calls Release() on a pointer of the other process and crashes here */
    hr = RevokeDragDrop(FindWindowW(L"static", L"nx-check drop"));
    CHECK(hr == DRAGDROP_E_INVALIDHWND, "revoke a foreign drop target %08lx", hr);
    SetEvent(stop);
    WaitForSingleObject(pi.hProcess, 10000);
    GetExitCodeProcess(pi.hProcess, &code);
    CHECK(!code, "the owner can still revoke it, %lu", code);
}

/* ---- 0012 user32 ---- */
static void test_popup_glyphs(void)
{
    static const UINT glyph[] = { DFCS_CAPTIONCLOSE, DFCS_CAPTIONMIN, DFCS_CAPTIONMAX, DFCS_CAPTIONRESTORE };
    HDC screen = GetDC(NULL), dc = CreateCompatibleDC(screen);
    int i, x, y, ink, last = -1;
    BOOL ret;

    SelectObject(dc, CreateCompatibleBitmap(screen, 20, 20));
    for (i = 0; i < ARRAYSIZE(glyph); i++)
    {
        RECT r = { 0, 0, 20, 20 };
        ret = DrawFrameControl(dc, &r, DFC_POPUPMENU, glyph[i]);
        for (ink = y = 0; y < 20; y++)
            for (x = 0; x < 20; x++) ink += GetPixel(dc, x, y) != GetSysColor(COLOR_MENU);
        CHECK(ret && ink > 5 && ink < 300 && ink != last, "window button %d has a picture, %d pixels", i, ink);
        last = ink;
    }
}

int wmain(int argc, WCHAR **argv)
{
    if (argc > 1 && !lstrcmpW(argv[1], L"drop")) return drop_child();
    if (argc > 1)
    {
        void (__cdecl *watson)(const wchar_t *, const wchar_t *, const wchar_t *, unsigned, uintptr_t) =
            (void *)GetProcAddress(LoadLibraryW(L"ucrtbase.dll"), "_invoke_watson");
        watson(L"expr", L"func", L"file", 1, 0);
        return 1;
    }
    test_drawtext();
    test_popup();
    test_dsa();
    test_watson(argv[0]);
    test_httpapi();
    test_format();
    test_popup_glyphs();
    test_revoke(argv[0]);
    printf("%d failed\n", failed);
    return failed;
}
