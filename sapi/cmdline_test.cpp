/* The host's command line, as a host receives it (outspoken-speech#13).
 *
 * The SAPI engine starts `osp_host.exe --serve <data folder> --inflection N
 * --numbers <style>`.  This builds that line with the engine's own
 * host_command_line for the folders that used to break it -- a drive root,
 * a path with spaces and a trailing backslash -- and reads it back twice:
 * with CommandLineToArgvW, and by starting a real child process and asking
 * what its C runtime made of it, which is what the host is.
 *
 * Built and run by build.ps1 and by tests/test_sapi_drive_root.py.
 * Started with --serve it is the child: it prints its arguments and leaves.
 */
#include "cmdline.h"
#include <shellapi.h>
#include <cstdio>
#include <string>
#include <vector>
using namespace outspoken_sapi;

static int g_fail;
static void check(bool ok, const std::string &what) {
    if (!ok) { g_fail++; printf("  FAIL  %s\n", what.c_str()); }
    else       printf("  ok    %s\n", what.c_str());
}
static std::string narrow(const std::wstring &s) {
    int n = WideCharToMultiByte(CP_UTF8, 0, s.data(), (int)s.size(), 0, 0, 0, 0);
    std::string r(n, 0);
    if (n) WideCharToMultiByte(CP_UTF8, 0, s.data(), (int)s.size(), &r[0], n, 0, 0);
    return r;
}
static std::wstring widen(const std::string &s) {
    int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), 0, 0);
    std::wstring r(n, 0);
    if (n) MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), &r[0], n);
    return r;
}

/* What Windows itself makes of a command line. */
static std::vector<std::wstring> parsed(const std::wstring &line) {
    std::vector<std::wstring> out;
    int n = 0;
    wchar_t **v = CommandLineToArgvW(line.c_str(), &n);
    for (int i = 0; v && i < n; i++) out.push_back(v[i]);
    if (v) LocalFree(v);
    return out;
}

/* What a child process's C runtime makes of it: one argument per line. */
static std::vector<std::wstring> received(const std::wstring &line) {
    std::vector<std::wstring> out;
    SECURITY_ATTRIBUTES sa = { sizeof(sa), 0, TRUE };
    HANDLE r, w;
    if (!CreatePipe(&r, &w, &sa, 1 << 16)) return out;
    SetHandleInformation(r, HANDLE_FLAG_INHERIT, 0);
    STARTUPINFOW si = { sizeof(si) };
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdOutput = w;
    si.hStdError = GetStdHandle(STD_ERROR_HANDLE);
    si.hStdInput = GetStdHandle(STD_INPUT_HANDLE);
    PROCESS_INFORMATION pi;
    std::vector<wchar_t> mutableLine(line.begin(), line.end());
    mutableLine.push_back(0);
    if (!CreateProcessW(0, mutableLine.data(), 0, 0, TRUE, CREATE_NO_WINDOW, 0, 0, &si, &pi)) {
        CloseHandle(r); CloseHandle(w);
        return out;
    }
    CloseHandle(w);
    std::string all;
    char buf[4096]; DWORD got;
    while (ReadFile(r, buf, sizeof buf, &got, 0) && got) all.append(buf, got);
    WaitForSingleObject(pi.hProcess, 10000);
    CloseHandle(pi.hThread); CloseHandle(pi.hProcess); CloseHandle(r);
    size_t at = 0;
    while (at < all.size()) {
        size_t end = all.find('\n', at);
        if (end == std::string::npos) end = all.size();
        out.push_back(widen(all.substr(at, end - at)));
        at = end + 1;
    }
    return out;
}

static bool same(const std::vector<std::wstring> &got, const std::vector<std::wstring> &want) {
    return got == want;
}

int wmain(int argc, wchar_t **argv) {
    if (argc > 1 && !wcscmp(argv[1], L"--serve")) {
        /* The child.  Bytes, not text: a newline must stay one byte. */
        HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
        for (int i = 1; i < argc; i++) {
            std::string line = narrow(argv[i]) + "\n";
            DWORD wrote;
            WriteFile(out, line.data(), (DWORD)line.size(), &wrote, 0);
        }
        return 0;
    }

    wchar_t self[MAX_PATH];
    GetModuleFileNameW(0, self, MAX_PATH);
    const wchar_t *roots[] = {
        L"E:\\",                    /* a drive root, as a folder picker returns it */
        L"C:\\Data Folder\\",       /* spaces and a trailing backslash */
        L"C:\\Data Folder\\\\",     /* two of them */
        L"C:\\Data Folder",
        L"C:\\plain",
        L"\\\\server\\my share\\",
        L"C:\\a \"quoted\" name\\", /* not a legal folder name; still one argument */
    };
    for (size_t i = 0; i < sizeof roots / sizeof roots[0]; i++) {
        std::wstring root = roots[i];
        std::vector<std::wstring> want;
        want.push_back(L"--serve"); want.push_back(root);
        want.push_back(L"--inflection"); want.push_back(L"30");
        want.push_back(L"--numbers"); want.push_back(L"digits");

        std::wstring line = host_command_line(self, root, 30, L"digits");
        std::vector<std::wstring> viaWindows = parsed(line);
        if (!viaWindows.empty()) viaWindows.erase(viaWindows.begin());
        check(same(viaWindows, want), "Windows parses every argument back: " + narrow(root));
        check(same(received(line), want), "a child process receives every argument: " + narrow(root));
    }

    /* A style with a space in it -- a settings file somebody edited -- stays
     * one argument and cannot become two. */
    {
        std::vector<std::wstring> got = received(host_command_line(self, L"C:\\plain", 0, L"words --serve X"));
        check(got.size() == 6 && got[5] == L"words --serve X", "a style with spaces is one argument");
    }

    /* The control: the line as it used to be built loses the drive root, so
     * this test can tell the difference. */
    {
        std::wstring root = L"E:\\";
        std::wstring old = L"\"" + std::wstring(self) + L"\" --serve \"" + root + L"\" --inflection 30 --numbers digits";
        std::vector<std::wstring> got = received(old);
        check(got.size() == 2 && got[1] == L"E:\" --inflection 30 --numbers digits",
              "control: quoted by hand, a drive root swallows the settings");
    }

    printf("%d failed\n", g_fail);
    return g_fail ? 1 : 0;
}
