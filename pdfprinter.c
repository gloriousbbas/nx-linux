/* Adds the printer "PDF" to a Wine environment. Without a printer NX crashes at the command Print:
 * Windows always has "Microsoft Print to PDF", and NX relies on it.
 *
 * Build:  x86_64-w64-mingw32-gcc -O2 -municode pdfprinter.c -o pdfprinter.exe -lwinspool
 * Run:    wine pdfprinter.exe /path/to/command
 * The command gets the print job (PostScript) on its standard input.
 */
#include <windows.h>
#include <winspool.h>
#include <stdio.h>

static WCHAR name[] = L"PDF", processor[] = L"wineps", driver[] = L"wineps.drv", raw[] = L"RAW", none[] = L"";

/* The printer description with the formats A0 to A5 is inside winspool.drv of Wine */
static BOOL write_ppd(const WCHAR *path)
{
    HMODULE lib = LoadLibraryW(L"winspool.drv");
    HRSRC res = FindResourceW(lib, MAKEINTRESOURCEW(1), L"PPDFILE");
    const char *text = res ? LockResource(LoadResource(lib, res)) : NULL;
    DWORD size, written = 0;
    HANDLE file;

    if (!text) return FALSE;
    size = strnlen(text, SizeofResource(lib, res));
    file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
    if (file == INVALID_HANDLE_VALUE) return FALSE;
    WriteFile(file, text, size, &written, NULL);
    CloseHandle(file);
    return written == size;
}

static BOOL add_driver(WCHAR *env, WCHAR *ppd)
{
    DRIVER_INFO_3W info = { 3, name, env, driver, ppd, driver };

    info.pDefaultDataType = raw;
    return AddPrinterDriverExW(NULL, 3, (BYTE *)&info, APD_COPY_NEW_FILES | APD_COPY_FROM_DIRECTORY) ||
           GetLastError() == ERROR_PRINTER_DRIVER_ALREADY_INSTALLED;
}

int wmain(int argc, WCHAR **argv)
{
    WCHAR ppd[MAX_PATH], port[1024], current[256];
    PRINTER_INFO_2W info = { 0 };
    DWORD len = ARRAYSIZE(current);
    HANDLE printer;
    BOOL ok;

    if (argc != 2 || lstrlenW(argv[1]) > 1000) return 2;
    if (OpenPrinterW(name, &printer, NULL)) /* the command may have moved, so the printer is installed again */
    {
        DeletePrinter(printer);
        ClosePrinter(printer);
    }
    GetTempPathW(MAX_PATH - 20, ppd);
    lstrcatW(ppd, L"nx-linux-pdf.ppd");
    ok = write_ppd(ppd);
    AddPrintProcessorW(NULL, NULL, driver, processor);
    ok = ok && add_driver((WCHAR *)L"Windows x64", ppd) && add_driver((WCHAR *)L"Windows NT x86", ppd);
    DeleteFileW(ppd);
    if (!ok)
    {
        fprintf(stderr, "driver: %lu\n", GetLastError());
        return 1;
    }

    wsprintfW(port, L"|'%s'", argv[1]);
    info.pPrinterName = info.pDriverName = name;
    info.pPortName = port;
    info.pPrintProcessor = processor;
    info.pDatatype = raw;
    info.pComment = info.pLocation = info.pParameters = info.pShareName = info.pSepFile = none;
    if (!(printer = AddPrinterW(NULL, 2, (BYTE *)&info)))
    {
        fprintf(stderr, "printer: %lu\n", GetLastError());
        return 1;
    }
    ClosePrinter(printer);
    if (!GetDefaultPrinterW(current, &len)) SetDefaultPrinterW(name); /* a real printer goes first */
    return 0;
}
