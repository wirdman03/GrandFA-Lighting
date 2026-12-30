// Minimal bundle entry point. The embedded interpreter has no general
// command-line interface, startup files or path from the caller's environment.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <mach-o/dyld.h>
#include <limits.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static int compose(char *out, const char *base, const char *part) {
    int length = snprintf(out, PATH_MAX, "%s/%s", base, part);
    return length > 0 && length < PATH_MAX;
}

static PyStatus add_path(PyConfig *config, const char *path) {
    wchar_t *tmp = Py_DecodeLocale(path, NULL);
    if (!tmp) return PyStatus_Error("library path");
    PyStatus rc = PyWideStringList_Append(&config->module_search_paths, tmp);
    PyMem_RawFree(tmp);
    return rc;
}

#define CHECK(call) do { status = (call); if (PyStatus_Exception(status)) goto error; } while (0)

int main(int argc, char **argv) {
    char path[PATH_MAX], exe[PATH_MAX], contents[PATH_MAX];
    uint32_t length = sizeof path;
    if (_NSGetExecutablePath(path, &length) || !realpath(path, exe)) return 70;
    memcpy(contents, exe, strlen(exe) + 1);
    for (int i = 0; i < 2; i++) {
        char *end = strrchr(contents, '/');
        if (!end) return 70;
        *end = 0;
    }
    // The Cocoa and Tcl resources must be taken from this exact bundle.
    unsetenv("TCLLIBPATH");
    unsetenv("TCL_PACKAGE_PATH");
    unsetenv("TCL_TM_PATH");
    if (!compose(path, contents, "Resources/runtime/tcl") || setenv("TCL_LIBRARY", path, 1) ||
        !compose(path, contents, "Resources/runtime/tk") || setenv("TK_LIBRARY", path, 1))
        return 70;
    // Isolated CPython does not install its usual SIGPIPE disposition.
    // A closing engine or OSCQuery peer must surface as BrokenPipeError.
    if (signal(SIGPIPE, SIG_IGN) == SIG_ERR) return 70;
    PyPreConfig pre;
    PyPreConfig_InitIsolatedConfig(&pre);
    pre.utf8_mode = 1;
    PyStatus status = Py_PreInitialize(&pre);
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.write_bytecode = 0;
    config.site_import = 0;
    config.user_site_directory = 0;
    config.safe_path = 1;
    config.parse_argv = 0;
    config.module_search_paths_set = 1;
    CHECK(PyConfig_SetBytesArgv(&config, argc, argv));
    CHECK(PyConfig_SetBytesString(&config, &config.program_name, exe));
    CHECK(PyConfig_SetBytesString(&config, &config.executable, exe));
    if (!compose(path, contents, "Resources/runtime")) return 70;
    CHECK(PyConfig_SetBytesString(&config, &config.home, path));
    if (!compose(path, contents, "Resources/runtime/python314.zip")) return 70;
    CHECK(add_path(&config, path));
    if (!compose(path, contents, "Frameworks")) return 70;
    CHECK(add_path(&config, path));
    if (!compose(path, contents, "Resources/tools/desktop_launcher.py")) return 70;
    CHECK(PyConfig_SetBytesString(&config, &config.run_filename, path));
    CHECK(Py_InitializeFromConfig(&config));
    PyConfig_Clear(&config);
    return Py_RunMain();
error:
    PyConfig_Clear(&config);
    Py_ExitStatusException(status);
}
