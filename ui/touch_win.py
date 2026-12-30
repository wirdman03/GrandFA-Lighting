"""WM_POINTER sur le seul Canvas des rails. Aucune écoute ni DLL à l'import."""
import ctypes as c
import os
import time

if __package__:
    from .touch import Event, MAX_AGE
else:
    from touch import Event, MAX_AGE

UPDATE, DOWN, UP = 0x245, 0x246, 0x247
ENTER, LEAVE, CAPTURE = 0x249, 0x24A, 0x24C
POINTER = {UPDATE, DOWN, UP, ENTER, LEAVE, CAPTURE, 0x24E, 0x24F}
NCDESTROY = 0x82
TOUCH = 2
INCONTACT, CONFIDENCE, CANCELED, CAPTURE_CHANGED = 4, 0x4000, 0x8000, 0x200000
PINS = {}   # le système ne garde qu'une adresse, jamais une référence Python


class Point(c.Structure):
    _fields_ = [("x", c.c_int32), ("y", c.c_int32)]


class Info(c.Structure):
    # POINTER_INFO de winuser.h. Un LONG Windows fait 32 bits sur les deux ABI.
    _fields_ = [
        ("pointerType", c.c_uint32), ("pointerId", c.c_uint32),
        ("frameId", c.c_uint32), ("pointerFlags", c.c_uint32),
        ("sourceDevice", c.c_void_p), ("hwndTarget", c.c_void_p),
        ("ptPixelLocation", Point), ("ptHimetricLocation", Point),
        ("ptPixelLocationRaw", Point), ("ptHimetricLocationRaw", Point),
        ("dwTime", c.c_uint32), ("historyCount", c.c_uint32),
        ("InputData", c.c_int32), ("dwKeyStates", c.c_uint32),
        ("PerformanceCount", c.c_uint64), ("ButtonChangeType", c.c_uint32)]


class Win32:
    """Résoudre uniquement les points d'entrée documentés des DLL système."""
    def __init__(self):
        if os.name != "nt":
            raise OSError("WM_POINTER requiert Windows.")
        user, com, kernel = (c.WinDLL(name, winmode=0x800)
                             for name in ("user32.dll", "comctl32.dll", "kernel32.dll"))
        ptr, u, word, result, yes = c.c_void_p, c.c_uint32, c.c_size_t, c.c_ssize_t, c.c_int32
        signature = (ptr, u, word, result)
        self.callback = c.WINFUNCTYPE(result, *signature, word, word)

        def bind(fn, output, *args):
            fn.argtypes, fn.restype = args, output
            return fn

        self.install = bind(com.SetWindowSubclass, yes, ptr, self.callback, word, word)
        self.remove = bind(com.RemoveWindowSubclass, yes, ptr, self.callback, word)
        self.forward = bind(com.DefSubclassProc, result, *signature)
        self.read = bind(user.GetPointerInfo, yes, u, c.POINTER(Info))
        self.logical = bind(user.PhysicalToLogicalPointForPerMonitorDPI, yes, ptr, c.POINTER(Point))
        self.client = bind(user.ScreenToClient, yes, ptr, c.POINTER(Point))
        self.ancestor = bind(user.GetAncestor, ptr, ptr, u)
        self.visible = bind(user.IsWindowVisible, yes, ptr)
        self.front = bind(user.GetForegroundWindow, ptr)
        self.owner = bind(user.GetWindowThreadProcessId, u, ptr, c.POINTER(u))
        self.thread = bind(kernel.GetCurrentThreadId, u)
        self.millis = bind(kernel.GetTickCount, u)
        self.posted = bind(user.GetMessageTime, c.c_int32)

    def local(self, hwnd):
        owner = c.c_uint32()
        return self.owner(hwnd, c.byref(owner)) == self.thread() and owner.value == os.getpid()

    def current(self, hwnd):
        root = self.ancestor(hwnd, 2)  # GA_ROOT, wrapper de la Toplevel
        return bool(root and root == self.front() and self.visible(hwnd))

    def point(self, hwnd, pointer):
        data = Info()
        if not self.read(pointer, c.byref(data)):
            return None
        # dwTime et GetMessageTime sont des compteurs 32 bits, y compris
        # après 49,7 jours de fonctionnement. Ne jamais prédire la position.
        if not data.dwTime:
            data.dwTime = self.posted() & 0xffffffff
        age = ((self.millis()-data.dwTime) & 0xffffffff) / 1000
        raw = data.ptPixelLocationRaw
        if (age >= MAX_AGE or not self.logical(hwnd, c.byref(raw))
                or not self.client(hwnd, c.byref(raw))):
            return None
        return data, raw.x, raw.y, age


class PointerWindow:
    """Le callback de fenêtre ne fait que remplir la file du thread graphique."""
    def __init__(self, hwnd, events, api=None):
        self.api = api if api is not None else Win32()
        if not hwnd or not self.api.local(hwnd):
            raise OSError("Fenêtre de faders indisponible.")
        self.hwnd, self.events = hwnd, events
        self.latest = {}
        self.token = id(self)
        self.callback = self.api.callback(self._procedure)
        self.open = bool(self.api.install(hwnd, self.callback, self.token, 0))
        if not self.open:
            raise OSError("Écoute des contacts indisponible.")
        PINS[self.token] = self

    def current(self):
        return self.open and self.api.current(self.hwnd)

    def close(self, destroyed=False):
        self.open = False
        # Si le retrait échoue, garder le callback inerte en mémoire jusqu'au
        # WM_NCDESTROY de cette fenêtre pour ne jamais laisser d'adresse morte.
        if self.token in PINS and (self.api.remove(self.hwnd, self.callback, self.token) or destroyed):
            PINS.pop(self.token, None)

    def _event(self, msg, pointer):
        now = time.monotonic()
        if msg == ENTER:
            return  # également reçu juste APRÈS un DOWN tactile
        if msg in (UP, LEAVE, CAPTURE):
            self.latest.pop(pointer, None)
            self.events.put(Event("up" if msg == UP else "cancel", pointer, 0, 0, now))
            return
        if msg not in (DOWN, UPDATE):
            return
        if not self.current():
            self.events.put(Event("abort", 0, 0, 0, now))
            return
        # Lire tout de suite. Le prochain message peut invalider ces données.
        sample = self.api.point(self.hwnd, pointer)
        if sample:
            info, x, y, age = sample
            f = info.pointerFlags
            change = 0x10000 if msg == DOWN else 0x20000
            if (info.pointerType == TOUCH and info.pointerId == pointer
                    and info.hwndTarget == self.hwnd and f & INCONTACT and f & CONFIDENCE
                    and f & 0x70000 == change and not f & (CANCELED | CAPTURE_CHANGED)):
                kind = "down" if msg == DOWN else "move"
                previous = self.latest.get(pointer)
                # Deux messages très proches peuvent partager le même tick
                # Windows, tandis que l'horloge Python continue d'avancer.
                if msg == DOWN or previous and ((info.dwTime-previous[0]) & 0xffffffff) < 0x80000000:
                    at = now-age if msg == DOWN else max(previous[1], now-age)
                    if len(self.latest) >= 16 and previous is None:
                        self.events.put(Event("abort", 0, 0, 0, now))
                        return
                    self.latest[pointer] = info.dwTime, at
                    self.events.put(Event(kind, pointer, x, y, at))
                    return
        self.latest.pop(pointer, None)
        self.events.put(Event("cancel", pointer, 0, 0, now))

    def _procedure(self, hwnd, msg, wparam, lparam, token, reference):
        try:
            if msg == NCDESTROY:
                self.events.put(Event("abort", 0, 0, 0, 0))
                self.close(destroyed=True)
            elif self.open:
                if msg in POINTER:
                    self._event(msg, wparam & 0xFFFF)
                    return 0  # ne pas promouvoir ces contacts en clics ou gestes
                # WM_CANCELMODE, WM_KILLFOCUS, WM_CAPTURECHANGED, désactivation,
                # désaffichage ou désactivation du contrôle.
                if msg in (0x1F, 0x08, 0x215) or (msg in (0x1C, 0x18, 0x0A) and not wparam):
                    self.events.put(Event("abort", 0, 0, 0, 0))
        except BaseException:
            # Aucune exception Python ne doit atteindre une pile Win32.
            self.events.lost = True
            if msg in POINTER:
                return 0
        return self.api.forward(hwnd, msg, wparam, lparam)
