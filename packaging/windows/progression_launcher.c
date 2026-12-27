/* Single classroom entry point. No shell, policy change, download or elevation.
 * Reuse the already packaged CPython in place; do not copy executable code
 * into a writable session. All orchestration lives in progression_launcher.py.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

#define LIMIT 32768
static BOOL WINAPI ignore_parent_interrupt(DWORD event) {
    return event == CTRL_C_EVENT || event == CTRL_BREAK_EVENT;
}

int wmain(int argc, wchar_t **argv) {
    wchar_t root[LIMIT], python[LIMIT], script[LIMIT];
    /* Explorer creates a console for this executable. Hide only a private
       console in the no-argument pupil entry, never an inherited CLI. */
    DWORD console_processes[2];
    BOOL classroom = argc == 1 && GetConsoleProcessList(console_processes, 2) == 1;
    if (classroom && GetConsoleWindow()) ShowWindow(GetConsoleWindow(), SW_HIDE);
    wchar_t *command = NULL;
    DWORD status = 1;
    DWORD length = GetModuleFileNameW(NULL, root, LIMIT);
    if (!length || length >= LIMIT) goto failure;
    wchar_t *slash = wcsrchr(root, L'\\');
    if (!slash) goto failure;
    *slash = L'\0';
    int python_len = swprintf(python, LIMIT, L"%ls\\runtime\\python\\webeeblocks-gp-python.exe", root);
    int script_len = swprintf(script, LIMIT, L"%ls\\progression_launcher.py", root);
    if (python_len < 0 || python_len >= LIMIT || script_len < 0 || script_len >= LIMIT) goto failure;

    /* Keep the caller's exact Windows argument quoting. The first token is
       the executable name (special argv[0] rules); its tail is unchanged. */
    const wchar_t *tail = GetCommandLineW();
    BOOL quoted = FALSE;
    while (*tail) {
        if (*tail == L'"') quoted = !quoted;
        else if (!quoted && (*tail == L' ' || *tail == L'\t')) break;
        ++tail;
    }
    if (quoted) goto failure;
    command = calloc(LIMIT, sizeof(wchar_t));
    if (!command) goto failure;
    int count = swprintf(command, LIMIT, L"\"%ls\" -I -B -u -X utf8 \"%ls\"%ls", python, script, tail);
    if (count < 0 || count >= LIMIT) goto failure;

    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process = {0};
    startup.cb = sizeof(startup);
    startup.dwFlags = STARTF_USESTDHANDLES;
    startup.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    startup.hStdOutput = GetStdHandle(STD_OUTPUT_HANDLE);
    startup.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    /* Inherit the existing console/redirected streams; the child's exact
       exit status is the launcher exit status. No command interpreter. */
    if (!CreateProcessW(python, command, NULL, NULL, TRUE, 0, NULL, root, &startup, &process)) {
        fwprintf(stderr, L"WebeeBlocks: Python startup refused or unavailable (Windows error %lu).\n",
                 (unsigned long)GetLastError());
        goto done;
    }
    CloseHandle(process.hThread);
    SetConsoleCtrlHandler(ignore_parent_interrupt, TRUE);
    if (WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(process.hProcess, &status);
    CloseHandle(process.hProcess);
    SetConsoleCtrlHandler(ignore_parent_interrupt, FALSE);
    goto done;

failure:
    fwprintf(stderr, L"WebeeBlocks: invalid launcher path or command line.\n");
done:
    free(command);
    if (status != 0 && classroom) {
        MessageBoxW(NULL, L"Démarrage interrompu. Consultez votre enseignant et le journal local WebeeBlocks.",
                    L"WebeeBlocks", MB_OK | MB_ICONERROR);
    } else if (status != 0 && argc == 1) {
        fwprintf(stderr, L"Demarrage refuse ou interrompu. Consultez votre enseignant. Entree pour fermer.\n");
        wchar_t ignored[8];
        (void)fgetws(ignored, 8, stdin);
    }
    (void)argv;
    return (int)status;
}
