/* A python command for the collector: loads the libpython that is already in the APK. It has to be a separate program because the
   collector runs as root, through su. */
#include <dlfcn.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
    char p[PATH_MAX];
    ssize_t n = readlink("/proc/self/exe", p, sizeof p - sizeof PYLIB - 1);
    if (n <= 0) { perror("readlink"); return 126; }
    p[n] = 0;
    char *s = strrchr(p, '/');
    strcpy(s ? s + 1 : p, PYLIB);
    void *h = dlopen(p, RTLD_NOW | RTLD_GLOBAL);
    int (*utama)(int, char **) = h ? (int (*)(int, char **)) dlsym(h, "Py_BytesMain") : NULL;
    if (!utama) { fprintf(stderr, "%s\n", dlerror()); return 126; }
    return utama(argc, argv);
}
