/* StormPeek loader.
 *
 * The release root holds this single executable; the real application and
 * its runtime live in the app/ subfolder next to it. The loader exists
 * because the OS resolves the app's python312.dll import from the
 * executable's own directory before any code runs, and that DLL must not
 * sit in the root. This exe has no runtime dependencies of its own, starts
 * app\StormPeek.exe, forwards its arguments, and passes through its exit
 * code.
 */

#include <windows.h>
#include <string.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, LPWSTR cmdline,
                    int show)
{
    wchar_t myself[MAX_PATH * 2];
    wchar_t appexe[MAX_PATH * 2];
    wchar_t command[MAX_PATH * 4];
    wchar_t *args;
    STARTUPINFOW startup;
    PROCESS_INFORMATION process;
    DWORD code = 1;

    if (GetModuleFileNameW(NULL, myself, MAX_PATH * 2) == 0)
        return 1;

    /* Argument tail. A launcher normally puts this exe's path first in the
     * command line; PowerShell's Start-Process and shortcuts often omit
     * it. Skip the program name only when the command line really starts
     * with it, so a leading argument is never mistaken for the name. */
    args = cmdline;
    while (*args == L' ')
        args++;
    {
        size_t mylen = wcslen(myself);
        int quoted = (*args == L'"');
        wchar_t *probe = args + (quoted ? 1 : 0);
        size_t i;
        int match = 1;
        for (i = 0; i < mylen; i++) {
            wchar_t a = probe[i];
            wchar_t b = myself[i];
            if (a >= L'a' && a <= L'z')
                a -= 32;
            if (b >= L'a' && b <= L'z')
                b -= 32;
            if (a != b) {
                match = 0;
                break;
            }
        }
        if (match) {
            wchar_t next = probe[mylen];
            if (quoted ? next == L'"'
                       : (next == L'\0' || next == L' ')) {
                args = probe + mylen;
                if (quoted && *args == L'"')
                    args++;
                while (*args == L' ')
                    args++;
            }
        }
    }

    /* Truncate myself to the directory holding the app folder. */
    wchar_t *slash = wcsrchr(myself, L'\\');
    if (slash != NULL)
        *slash = L'\0';
    wsprintfW(appexe, L"%s\\app\\StormPeek.exe", myself);
    wsprintfW(command, L"\"%s\" %s", appexe, args);

    ZeroMemory(&startup, sizeof(startup));
    startup.cb = sizeof(startup);
    if (!CreateProcessW(appexe, command, NULL, NULL, FALSE, 0, NULL, myself,
                        &startup, &process)) {
        wchar_t message[320];
        wsprintfW(message,
                  L"StormPeek could not start.\n\n%s\n\nError %lu", appexe,
                  GetLastError());
        MessageBoxW(NULL, message, L"StormPeek", MB_ICONERROR);
        return 1;
    }

    WaitForSingleObject(process.hProcess, INFINITE);
    GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hProcess);
    CloseHandle(process.hThread);
    return (int) code;
}