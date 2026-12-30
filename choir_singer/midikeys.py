"""用 MIDI 键盘写音：听着接在电脑上的琴键。直接用 Windows 和 macOS 自己带的 MIDI，不用另外的库。"""
import ctypes
import queue
import sys
import threading
import time


def read(data, status=0):
    """一串 MIDI 数据里按下和松开的键：([(哪个键, 是不是按下)], 最后一个状态)。别的（踏板、弯音、时钟）都不管。"""
    found, i = [], 0
    while i < len(data):
        if data[i] >= 0xF8:                  # 时钟之类，可以夹在任何地方
            i += 1
            continue
        if data[i] >= 0xF0:                  # 系统消息：跳到下一个状态
            status = 0
            i += 1
            while i < len(data) and data[i] < 0x80:
                i += 1
            continue
        if data[i] >= 0x80:
            status = data[i]
            i += 1
        size = 1 if status >> 4 in (0xC, 0xD) else 2
        if not status or i + size > len(data):
            i += 1
            continue
        if status >> 4 in (0x8, 0x9):
            found.append((data[i], status >> 4 == 0x9 and data[i + 1] > 0))
        i += size
    return found, status


class _Windows:
    """winmm。"""

    def __init__(self, heard):
        from ctypes import wintypes as w
        self.mm = ctypes.WinDLL("winmm")
        self.kind = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, w.UINT, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t)
        self.call = self.kind(self._heard)   # 要一直留着，不能被收走
        self.heard, self.open, self.busy = heard, [], []
        for name in ("midiInStart", "midiInStop", "midiInReset", "midiInClose"):
            getattr(self.mm, name).argtypes = [ctypes.c_void_p]
        self.mm.midiInOpen.argtypes = [ctypes.POINTER(ctypes.c_void_p), w.UINT, self.kind, ctypes.c_size_t, w.DWORD]
        self.mm.midiInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.c_void_p, w.UINT]

    def count(self):
        return self.mm.midiInGetNumDevs()

    def _heard(self, device, message, _, data, when):
        if message == 0x3C3:                 # MIM_DATA：三个字节合在一个数里
            self.heard(bytes((data & 255, data >> 8 & 255, data >> 16 & 255)))

    def _name(self, i):
        caps = (ctypes.c_wchar * 40)()       # 前面 8 个字节是编号和版本
        if self.mm.midiInGetDevCapsW(i, caps, 76):
            return "MIDI"
        return ctypes.wstring_at(ctypes.addressof(caps) + 8, 32).split("\0")[0] or "MIDI"

    def connect(self):
        names = []
        for i in range(self.count()):
            device = ctypes.c_void_p()
            if self.mm.midiInOpen(ctypes.byref(device), i, self.call, 0, 0x30000):
                self.busy.append(self._name(i))          # 多半是别的软件正用着
                continue
            self.mm.midiInStart(device)
            self.open.append(device)
            names.append(self._name(i))
        return names

    def close(self):
        for device in self.open:
            self.mm.midiInStop(device), self.mm.midiInReset(device), self.mm.midiInClose(device)
        self.open = []


class _Mac:
    """CoreMIDI。"""

    def __init__(self, heard):
        load = lambda name: ctypes.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")
        self.core, self.base = load("CoreMIDI"), load("CoreFoundation")
        self.base.CFStringCreateWithCString.restype = ctypes.c_void_p
        self.base.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        self.base.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        self.base.CFStringGetCString.restype = ctypes.c_bool
        self.base.CFRelease.argtypes = [ctypes.c_void_p]
        ref, out = ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)
        self.kind = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        c = self.core
        c.MIDIClientCreate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, out]
        c.MIDIInputPortCreate.argtypes = [ref, ctypes.c_void_p, self.kind, ctypes.c_void_p, out]
        c.MIDIGetNumberOfSources.restype = ctypes.c_ulong
        c.MIDIGetSource.argtypes, c.MIDIGetSource.restype = [ctypes.c_ulong], ref
        c.MIDIPortConnectSource.argtypes = [ref, ref, ctypes.c_void_p]
        c.MIDIPortDispose.argtypes = c.MIDIClientDispose.argtypes = [ref]
        c.MIDIObjectGetStringProperty.argtypes = [ref, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        self.call, self.heard, self.busy = self.kind(self._heard), heard, []
        self.client, self.port, self.status = ref(), ref(), 0
        name = self.text("Choir Singer")
        if c.MIDIClientCreate(name, None, None, ctypes.byref(self.client)):
            raise OSError("CoreMIDI")

    def text(self, words):
        return self.base.CFStringCreateWithCString(None, words.encode(), 0x08000100)

    def count(self):
        return self.core.MIDIGetNumberOfSources()

    def _heard(self, packets, *_):
        at = packets + 4                     # 开头是有几包；每一包是 8 字节时间、2 字节长度、数据，下一包从 4 的倍数开始
        for _ in range(ctypes.c_uint32.from_address(packets).value):
            size = ctypes.c_uint16.from_address(at + 8).value
            self.heard(ctypes.string_at(at + 10, size))
            at = at + 10 + size + 3 & ~3

    def _name(self, source):
        found, words = ctypes.c_void_p(), ctypes.create_string_buffer(200)
        key = ctypes.c_void_p.in_dll(self.core, "kMIDIPropertyDisplayName")
        if self.core.MIDIObjectGetStringProperty(source, key, ctypes.byref(found)) or not found:
            return "MIDI"
        self.base.CFStringGetCString(found, words, 200, 0x08000100)
        self.base.CFRelease(found)
        return words.value.decode("utf-8", "replace") or "MIDI"

    def connect(self):
        if self.core.MIDIInputPortCreate(self.client, self.text("in"), self.call, None, ctypes.byref(self.port)):
            raise OSError("CoreMIDI")
        names = []
        for i in range(self.count()):
            source = self.core.MIDIGetSource(i)
            if not self.core.MIDIPortConnectSource(self.port, source, None):
                names.append(self._name(source))
        return names

    def close(self):
        if self.port:
            self.core.MIDIPortDispose(self.port)
            self.port = ctypes.c_uint32()


class Keys:
    """开着的时候一直听着所有的 MIDI 键盘；中途插上的也会接上。"""

    def __init__(self):
        self.events, self.held, self.status, self.names = queue.SimpleQueue(), set(), 0, []
        self.system, self.looked, self.seen = None, 0.0, -1
        self.lock = threading.Lock()

    def heard(self, data):
        """系统在别的线程里送来的数据。"""
        with self.lock:
            found, self.status = read(data, self.status)
        for event in found:
            self.events.put(event)

    def start(self):
        """返回接上了哪些键盘。这台电脑不支持就报 OSError。"""
        kind = {"win32": _Windows, "darwin": _Mac}.get(sys.platform)
        if kind is None:
            raise OSError("MIDI")
        self.system = self.system or kind(self.heard)
        return self.look(True)

    def look(self, now=False):
        """每两秒看一次有没有新插上的键盘。"""
        if self.system and (now or time.monotonic() - self.looked > 2):
            self.looked = time.monotonic()
            count = self.system.count()
            if now or count != self.seen:
                self.system.close()
                self.system.busy, self.held, self.seen = [], set(), count
                self.names = self.system.connect()
        return self.names

    @property
    def busy(self):
        """插着，可是被别的软件占着的键盘。"""
        return self.system.busy if self.system else []

    def pressed(self):
        """从上次到现在按下的键：[(哪个键, 按下时是不是还按着别的键)]。"""
        found = []
        while not self.events.empty():
            key, down = self.events.get()
            if down:
                found.append((key, bool(self.held)))
                self.held.add(key)
            else:
                self.held.discard(key)
        return found

    def stop(self):
        if self.system:
            self.system.close()
        self.system, self.names, self.held = None, [], set()
