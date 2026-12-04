/* Preloaded into Wiki's libzim helper (see src/flipwiki/zimserver.py).
 *
 * libzim maps a ZIM file's path and title indexes with MAP_POPULATE, which reads
 * them in full when the file opens: 235 MB off the SD card for English Wikipedia,
 * 10-14 s, though a lookup touches a few pages. Dropping the flag for big maps of
 * files makes the kernel read those pages when they're used. Nothing else changes.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <sys/mman.h>
#include <sys/types.h>

typedef void *(*mmap_fn)(void *, size_t, int, int, int, off_t);

static void *call(const char *name, void *addr, size_t len, int prot, int flags, int fd, off_t off) {
    mmap_fn real = (mmap_fn)dlsym(RTLD_NEXT, name);
    if (fd >= 0 && len >= (1u << 20))
        flags &= ~MAP_POPULATE;
    return real(addr, len, prot, flags, fd, off);
}

void *mmap(void *a, size_t l, int p, int f, int fd, off_t o) { return call("mmap", a, l, p, f, fd, o); }
void *mmap64(void *a, size_t l, int p, int f, int fd, off_t o) { return call("mmap64", a, l, p, f, fd, o); }
