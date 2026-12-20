/* The command line the SAPI engine starts its host with.
 *
 * Its own header so cmdline_test.cpp can hold it to what a child process
 * actually receives, without the rest of the engine. */
#pragma once
#include <windows.h>
#include <cstdio>
#include <string>

namespace outspoken_sapi {

/* One argument for a Windows command line, quoted by the rules the C
 * runtime of the program at the other end parses it with.
 *
 * A backslash is literal except in front of a quote, where it escapes the
 * quote.  The command line used to be built as `"` + folder + `"`, so a
 * data folder at a drive root -- `E:\`, exactly as a folder picker returns
 * it and as the voice tokens store it -- escaped its own closing quote: the
 * host was started with `--serve "E:\" --inflection 30 --numbers digits`
 * and read that as ONE argument, a folder named `E:" --inflection 30
 * --numbers digits`.  No voices there, and no settings either
 * (outspoken-speech#13).  Backslashes in front of a quote, and at the very
 * end, are doubled; a quote inside is escaped. */
inline std::wstring quote_argument(const std::wstring &arg) {
    std::wstring out(1, L'"');
    size_t i = 0;
    for (;;) {
        size_t slashes = 0;
        while (i < arg.size() && arg[i] == L'\\') { ++i; ++slashes; }
        if (i == arg.size()) { out.append(slashes * 2, L'\\'); break; }
        if (arg[i] == L'"') { out.append(slashes * 2 + 1, L'\\'); out.push_back(L'"'); }
        else { out.append(slashes, L'\\'); out.push_back(arg[i]); }
        ++i;
    }
    out.push_back(L'"');
    return out;
}

/* `"<host>" --serve "<data folder>" --inflection N --numbers <style>`.
 * The style comes from a settings file somebody can edit, so it is quoted
 * like the paths: a value with a space in it must stay one argument. */
inline std::wstring host_command_line(const std::wstring &host, const std::wstring &dataRoot,
                                      DWORD inflection, const std::wstring &numbers) {
    wchar_t infl[16];
    swprintf_s(infl, 16, L"%u", (unsigned)inflection);
    return quote_argument(host) + L" --serve " + quote_argument(dataRoot) +
           L" --inflection " + infl + L" --numbers " + quote_argument(numbers);
}

}
