"""Inventaire en coordonnées de fenêtres Tk. Une réponse vide reste incertaine."""
from functools import lru_cache
import os
from pathlib import Path
import re
import sys
import threading

_LIMIT = 32


def _ordered(rows, size, metrics=None):
    if not 1 <= len(rows) <= _LIMIT:
        return ()
    monitors, primary = set(), set()
    for x, y, w, h, flag in rows:
        if (w < 96 or h < 120 or flag not in (0, 1)
                or max(abs(x), abs(y), w, h) > 1_000_000):
            return ()
        monitors.add((x, y, w, h))
        if flag:
            primary.add((x, y, w, h))
    left = min(r[0] for r in monitors)
    top = min(r[1] for r in monitors)
    width = max(x + w for x, y, w, h in monitors) - left
    height = max(y + h for x, y, w, h in monitors) - top
    if metrics is not None:
        # Tk Win annonce la taille du principal. SM_CMONITORS omet les pseudo-écrans.
        if (primary != {(0, 0, *size)} or metrics[:-1] != (*size, left, top, width, height)
                or not len(monitors) <= metrics[-1] <= len(rows)):
            return ()
    else:
        # Tk X11 annonce toute la racine. RandR peut ne désigner aucun principal.
        if (width, height) != size:
            return ()
        if not primary:
            primary = {r for r in monitors if r[0] <= 0 < r[0] + r[2] and r[1] <= 0 < r[1] + r[3]}
    if len(primary) != 1:
        return ()
    return (*primary, *sorted(monitors - primary))


def _function(fn, result, *args):
    fn.restype, fn.argtypes = result, args
    return fn


@lru_cache(maxsize=1)
def _win_types(c):
    class Box(c.Structure):
        _fields_ = [(k, c.c_int32) for k in ("left", "top", "right", "bottom")]

        def rect(self):
            return self.left, self.top, self.right - self.left, self.bottom - self.top

    class Info(c.Structure):
        _fields_ = [("size", c.c_uint32), ("monitor", Box), ("work", Box), ("flags", c.c_uint32)]

    return Box, Info


@lru_cache(maxsize=1)
def _user32(c):
    return c.WinDLL("user32.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32


def _windows(c, size):
    Box, Info = _win_types(c)
    user = _user32(c)
    visitor = c.WINFUNCTYPE(c.c_int, c.c_void_p, c.c_void_p, c.POINTER(Box), c.c_ssize_t)
    enum = _function(user.EnumDisplayMonitors, c.c_int, c.c_void_p, c.POINTER(Box), visitor, c.c_ssize_t)
    read = _function(user.GetMonitorInfoW, c.c_int, c.c_void_p, c.POINTER(Info))
    metric = _function(user.GetSystemMetrics, c.c_int, c.c_int)

    def metrics():
        return tuple(metric(k) for k in (0, 1, 76, 77, 78, 79, 80))

    rows = []
    failed = False

    @visitor
    def collect(handle, dc, clip, data):
        nonlocal failed
        try:
            info = Info(c.sizeof(Info))
            if (not failed and handle and clip and len(rows) < _LIMIT
                    and read(handle, c.byref(info)) and info.monitor.rect() == clip.contents.rect()):
                rows.append((*info.monitor.rect(), info.flags & 1))
                return 1
        except Exception:
            # Aucune exception Python ne doit franchir le rappel Win32.
            pass
        failed = True
        return 0

    before = metrics()
    if not enum(None, None, collect, 0) or failed or metrics() != before:
        return ()
    return _ordered(rows, size, before)


def local_x(name):
    return re.fullmatch(r"(?:unix/?)?:[0-9]{1,5}(?:\.([0-9]{1,3}))?", name)


_SYSTEM = ("/usr/lib", "/usr/lib64", "/usr/local/lib", "/lib", "/lib64")


def _system_file(path):
    if path and os.path.isabs(path):
        real = Path(path).resolve()
        if real.is_file() and any(Path(base) in real.parents for base in _SYSTEM):
            return str(real)
    return None


@lru_cache(maxsize=1)
def _libraries(c, extension):
    # Pas de recherche via le répertoire courant, de processus ni de nouveau Tk.
    module = _system_file(extension)
    if not module or "LD_LIBRARY_PATH" in os.environ:
        return None
    tk = c.PyDLL(module, mode=os.RTLD_NOLOAD | os.RTLD_NOW)
    dirs = list(_SYSTEM)
    arch = getattr(sys.implementation, "_multiarch", "")
    if re.fullmatch(r"[a-zA-Z0-9_]+-linux-[a-zA-Z0-9_]+", arch):
        dirs[:0] = [f"/usr/lib/{arch}", f"/lib/{arch}"]
    for directory in dirs:
        path = _system_file(f"{directory}/libXrandr.so.2")
        if path:
            rr = c.PyDLL(path, mode=os.RTLD_NOW)
            if c.cast(tk.XRootWindow, c.c_void_p).value == c.cast(rr.XRootWindow, c.c_void_p).value:
                return tk, rr
            break
    return None


@lru_cache(maxsize=1)
def _monitor_type(c):
    class Monitor(c.Structure):
        _fields_ = ([("name", c.c_ulong)] +
                    [(k, c.c_int) for k in ("primary", "automatic", "noutput", "x", "y",
                                            "width", "height", "mwidth", "mheight")] +
                    [("outputs", c.POINTER(c.c_ulong))])

    return Monitor


def _x_rows(c, rr, display, window):
    Monitor = _monitor_type(c)
    integer = c.POINTER(c.c_int)
    extension = _function(rr.XRRQueryExtension, c.c_int, c.c_void_p, integer, integer)
    version = _function(rr.XRRQueryVersion, c.c_int, c.c_void_p, integer, integer)
    read = _function(rr.XRRGetMonitors, c.POINTER(Monitor), c.c_void_p, c.c_ulong, c.c_int, integer)
    free = _function(rr.XRRFreeMonitors, None, c.POINTER(Monitor))
    major, minor, count = c.c_int(), c.c_int(), c.c_int()
    if (not extension(display, c.byref(major), c.byref(minor))
            or not version(display, c.byref(major), c.byref(minor))
            or (major.value, minor.value) < (1, 5)):
        return []
    ptr = read(display, window, 1, c.byref(count))
    if not ptr:
        return []
    try:
        if not 1 <= count.value <= _LIMIT:
            return []
        return [(m.x, m.y, m.width, m.height, m.primary) for m in ptr[:count.value]]
    finally:
        free(ptr)


def _x11(c, root, size):
    import _tkinter

    app = root.tk
    screen = root.winfo_screen()
    match = local_x(screen)
    if (not match or match[1] is None or sys.implementation.name != "cpython"
            or type(app) is not _tkinter.TkappType
            or app.call("winfo", "screen", ".") != screen
            or _tkinter.TK_VERSION not in ("8.6", "9.0")
            or not str(app.call("package", "provide", "Tk")).startswith(_tkinter.TK_VERSION + ".")):
        return ()
    libs = _libraries(c, _tkinter.__file__)
    if not libs:
        return ()
    tk, rr = libs
    main = _function(tk.Tk_MainWindow, c.POINTER(c.c_void_p), c.c_void_p)
    default = _function(tk.XDefaultScreen, c.c_int, c.c_void_p)
    root_id = _function(tk.XRootWindow, c.c_ulong, c.c_void_p, c.c_int)
    interp = app.interpaddr()
    win = main(interp) if interp else None
    # Expansion publique de Tk_Display(tkwin) dans tk.h, premier champ Display *.
    # Emprunt le temps de l'appel uniquement. Aucun XOpenDisplay ni XCloseDisplay.
    display = win[0] if win else None
    number = int(match[1])
    if not display or default(display) != number:
        return ()
    window = root_id(display, number)
    return _ordered(_x_rows(c, rr, display, window), size) if window else ()


def displays(root, backend):
    if threading.current_thread() is not threading.main_thread():
        return ()
    try:
        import ctypes as c
    except (ImportError, OSError):
        return ()
    try:
        size = root.winfo_screenwidth(), root.winfo_screenheight()
        if sys.platform == "win32" and backend == "win32":
            return _windows(c, size)
        if sys.platform == "linux" and backend == "x11":
            return _x11(c, root, size)
    except (AttributeError, OSError, ValueError, TypeError, OverflowError, RuntimeError,
            ImportError, c.ArgumentError):
        pass
    return ()
