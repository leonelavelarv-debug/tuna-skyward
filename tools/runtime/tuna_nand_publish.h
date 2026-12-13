#pragma once

// Linux publication of an already closed, complete setting.txt. FAT/exFAT
// cannot create hard links; renameat2(RENAME_NOREPLACE) works without them.
// Never use exists()+rename(): another launcher could win between the two.
#if defined(__linux__) && !defined(__ANDROID__)
#include <cerrno>
#include <fcntl.h>
#include <sys/syscall.h>
#include <unistd.h>

namespace TunaNandSettings {
inline bool PublishNoReplace(const char* temporary, const char* destination) {
    if (::link(temporary, destination) == 0) return true;
    if (errno == EEXIST) return false;
#ifdef SYS_renameat2
    constexpr unsigned kRenameNoReplace = 1;
    return ::syscall(SYS_renameat2, AT_FDCWD, temporary, AT_FDCWD,
                     destination, kRenameNoReplace) == 0;
#else
    // Keep the link() error. An unsupported kernel must fail safely instead
    // of replacing an identity or exposing a partly written file.
    return false;
#endif
}
} // namespace TunaNandSettings
#endif
