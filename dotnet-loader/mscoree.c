/* Loader of .NET Framework 4 for Wine.
 *
 * In Windows mscoree.dll belongs to the system, so the .NET 4.8 installer does not
 * bring it along, and Wine's mscoree.dll can only start Mono. This library finds
 * the installed .NET and passes every call on to its mscoreei.dll, which holds the
 * implementation.
 */
#include <windows.h>

#ifdef _WIN64
#define FRAMEWORK L"\\Microsoft.NET\\Framework64\\v4.0.30319\\mscoreei.dll"
#else
#define FRAMEWORK L"\\Microsoft.NET\\Framework\\v4.0.30319\\mscoreei.dll"
#endif

/* #24 has no name, .NET finds it by its number. */
static const char *const names[] = {
#define X(n, name) #name,
#include "exports.h"
#undef X
};
static void *targets[ARRAYSIZE(names)];

__attribute__((used)) void *resolve(unsigned int i)
{
    static HMODULE impl;
    WCHAR path[MAX_PATH + ARRAYSIZE(FRAMEWORK)];
    DWORD error = GetLastError();

    if (!targets[i])
    {
        if (!impl)
        {
            GetSystemWindowsDirectoryW(path, MAX_PATH);
            lstrcatW(path, FRAMEWORK);
            impl = LoadLibraryExW(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
        }
        if (!impl || !(targets[i] = (void *)GetProcAddress(impl, names[i][0] == '#' ? MAKEINTRESOURCEA(24) : names[i])))
        {
            static const char text[] = "nx-linux: .NET Framework 4.8 is missing or damaged, cannot call ";
            DWORD n;
            WriteFile(GetStdHandle(STD_ERROR_HANDLE), text, sizeof(text) - 1, &n, NULL);
            WriteFile(GetStdHandle(STD_ERROR_HANDLE), names[i], lstrlenA(names[i]), &n, NULL);
            WriteFile(GetStdHandle(STD_ERROR_HANDLE), "\n", 1, &n, NULL);
            TerminateProcess(GetCurrentProcess(), 0x80131700 /* CLR_E_SHIM_RUNTIMELOAD */);
        }
    }
    SetLastError(error);
    return targets[i];
}

/* The stub saves the arguments, looks up the address and jumps to it, so their number and types do not matter. */
#ifdef _WIN64
asm(".text\n"
    "forward:\n"
    "  push %rcx\n  push %rdx\n  push %r8\n  push %r9\n  sub $0x68, %rsp\n"
    "  movups %xmm0, 0x20(%rsp)\n  movups %xmm1, 0x30(%rsp)\n  movups %xmm2, 0x40(%rsp)\n  movups %xmm3, 0x50(%rsp)\n"
    "  mov %eax, %ecx\n  call resolve\n"
    "  movups 0x20(%rsp), %xmm0\n  movups 0x30(%rsp), %xmm1\n  movups 0x40(%rsp), %xmm2\n  movups 0x50(%rsp), %xmm3\n"
    "  add $0x68, %rsp\n  pop %r9\n  pop %r8\n  pop %rdx\n  pop %rcx\n  jmp *%rax\n");
#define X(n, name) asm(".globl stub_" #n "\nstub_" #n ":\n  mov $" #n ", %eax\n  jmp forward\n");
#else
asm(".text\n"
    "forward:\n  push %ecx\n  push %edx\n  push %eax\n  call _resolve\n  add $4, %esp\n  pop %edx\n  pop %ecx\n  jmp *%eax\n");
#define X(n, name) asm(".globl _stub_" #n "\n_stub_" #n ":\n  mov $" #n ", %eax\n  jmp forward\n");
#endif
#include "exports.h"
#undef X

/* mscoreei.dll does not have these two. Wine validates images itself. */
LONG WINAPI _CorValidateImage(void **base, const WCHAR *name) { return 0; }
void WINAPI _CorImageUnloading(void *base) { }

BOOL WINAPI DllMain(HINSTANCE inst, DWORD reason, void *reserved)
{
    if (reason == DLL_PROCESS_ATTACH) DisableThreadLibraryCalls(inst);
    return TRUE;
}
