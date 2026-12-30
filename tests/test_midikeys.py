"""MIDI 键盘。"""
import ctypes
import sys
import time
import unittest
from types import SimpleNamespace

from choir_singer import midikeys


class MidiKeysTest(unittest.TestCase):
    def test_reading(self):
        read = lambda *data, status=0: midikeys.read(bytes(data), status)
        self.assertEqual(read(0x90, 60, 80), ([(60, True)], 0x90))
        self.assertEqual(read(0x92, 60, 80, 64, 0, 0xB0, 64, 127, 0x82, 60, 0)[0], [(60, True), (64, False), (60, False)])
        self.assertEqual(read(62, 90, status=0x90)[0], [(62, True)])              # 状态不变时可以省掉
        self.assertEqual(read(0xF0, 1, 2, 3, 0xF7, 0x90, 61, 5)[0], [(61, True)])
        self.assertEqual(read(0xC0, 5, 0xE0, 0, 64, 0x90, 60)[0], [])

    def test_chords(self):
        keys = midikeys.Keys()
        keys.heard(bytes((0x90, 60, 80, 64, 80, 60, 0, 64, 0, 67, 80)))
        self.assertEqual(keys.pressed(), [(60, False), (64, True), (67, False)])
        self.assertEqual(keys.pressed(), [])

    def test_plugged_in_later(self):
        keys, plugged = midikeys.Keys(), []
        keys.system = SimpleNamespace(count=lambda: len(plugged), connect=lambda: list(plugged), close=lambda: None, busy=[])
        self.assertEqual(keys.look(True), [])
        plugged.append("Piano")
        self.assertEqual(keys.look(), [])                    # 两秒才看一次
        keys.looked -= 3
        self.assertEqual(keys.look(), ["Piano"])

    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_windows(self):
        keys = midikeys.Keys()
        self.addCleanup(keys.stop)
        self.assertEqual(len(keys.start()) + len(keys.busy), keys.system.count())
        keys.system.call(None, 0x3C3, 0, 0x90 | 60 << 8 | 80 << 16, 0)           # 像驱动程序那样送一个音来
        self.assertEqual(keys.pressed(), [(60, False)])

    @unittest.skipUnless(sys.platform == "darwin", "macOS")
    def test_mac(self):
        """自己做一个虚拟的键盘，弹一下。"""
        keys = midikeys.Keys()
        self.addCleanup(keys.stop)
        keys.start()
        core, source = keys.system.core, ctypes.c_uint32()
        core.MIDISourceCreate.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        core.MIDIReceived.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        if core.MIDISourceCreate(keys.system.client, keys.system.text("Test Keys"), ctypes.byref(source)):
            self.skipTest("no MIDI server")
        self.assertIn("Test Keys", keys.look(True))
        packet = (1).to_bytes(4, "little") + bytes(8) + (6).to_bytes(2, "little") + bytes((0x90, 60, 80, 0x90, 64, 80)) + bytes(4)
        core.MIDIReceived(source, ctypes.create_string_buffer(packet, len(packet)))
        until, found = time.time() + 5, []
        while time.time() < until and len(found) < 2:
            found += keys.pressed()
            time.sleep(.02)
        self.assertEqual(found, [(60, False), (64, True)])


if __name__ == "__main__":
    unittest.main()
