/* TagForge.exe: spustí přibalený Python (_internal\python312.dll) s aplikací. */
#include <windows.h>
#include <stdlib.h>
#include <wchar.h>

typedef int (*py_main)(int, wchar_t **);

static int fail(const wchar_t *what)
{
    wchar_t m[600];
    _snwprintf(m, 599, L"TagForge se nepoda\x0159ilo spustit: %ls (chyba %lu).\nZkuste program nainstalovat znovu.", what, GetLastError());
    m[599] = 0;
    MessageBoxW(NULL, m, L"TagForge", MB_ICONERROR);
    return 1;
}

int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR c, int d)
{
    static wchar_t dir[32768], dll[32800], script[32800];
    DWORD n = GetModuleFileNameW(NULL, dir, 32768);
    if (!n || n >= 32700) return fail(L"cesta");
    *wcsrchr(dir, L'\\') = 0;
    wcscpy(dll, dir);
    wcscat(dll, L"\\_internal\\python312.dll");
    wcscpy(script, dir);
    wcscat(script, L"\\_internal\\app\\tagforge.py");
    HMODULE h = LoadLibraryExW(dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    if (!h) return fail(L"python312.dll");
    py_main run = (py_main)(void *)GetProcAddress(h, "Py_Main");
    if (!run) return fail(L"Py_Main");
    wchar_t **v = calloc(__argc + 2, sizeof *v);
    if (!v) return 1;
    v[0] = __wargv[0];
    v[1] = script;
    for (int i = 1; i < __argc; i++) v[i + 1] = __wargv[i];
    return run(__argc + 1, v);
}
