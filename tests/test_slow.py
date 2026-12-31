"""放慢播放：音高不变，长音平滑，起音只响一下，而且响在该响的时候。"""
import unittest

import numpy as np

from choir_singer.mixer import SR
from choir_singer.slow import Slow, step

BLOCK = 1024


def played(wave, speed, count=BLOCK):
    wave = np.stack([wave, .5 * wave], 1).astype(np.float32)
    slow, at, out = Slow(lambda a, n: np.concatenate([wave[a:a + n], np.zeros((n - len(wave[a:a + n]), 2), np.float32)])), 0, []
    for _ in range(int(len(wave) / speed) // count):
        out.append(slow.next(at, count, speed))
        at += step(count, speed)
    return np.concatenate(out)


class SlowTest(unittest.TestCase):
    def test_long_notes_stay_smooth_and_in_tune(self):
        t = np.arange(3 * SR) / SR
        chord = sum(np.sin(2 * np.pi * f * h * t) / h for f in (98.0, 196.6, 293.1, 392.9) for h in range(1, 6)) * .08
        for speed in .5, .75, 1.1:
            out = played(chord, speed)
            self.assertAlmostEqual(len(out) / SR, 3 / speed, delta=.05)
            np.testing.assert_allclose(out[:, 1], .5 * out[:, 0], atol=1e-5)         # 左右还是原来的左右
            middle = out[SR // 2:SR // 2 + 2 * SR, 0] if speed < 1 else out[SR // 2:2 * SR, 0]
            power = np.abs(np.fft.rfft(middle * np.blackman(len(middle)))) ** 2
            tones = np.fft.rfftfreq(len(middle), 1 / SR)
            near = np.min([np.abs(tones - f * h) for f in (98.0, 196.6, 293.1, 392.9) for h in range(1, 6)], 0) < 4
            self.assertLess(10 * np.log10(power[~near].sum() / power.sum()), -34, speed)       # 切碎了再拼的话，这里只有 -31

    def test_a_struck_note_sounds_once_and_on_time(self):
        t, wave = np.arange(4 * SR) / SR, np.zeros(4 * SR)
        for k in range(1, 8):
            since = np.maximum(t - .5 * k, 0)
            wave += (t >= .5 * k) * np.exp(-6 * since) * sum(np.sin(2 * np.pi * 262 * h * since) / h for h in range(1, 20)) * .1
        out = played(wave, .5)[:, 0]
        seen = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(out, 512)[::128] * np.hanning(512), axis=1))[:, 20:].sum(1)
        jump = np.maximum(seen[3:] - seen[:-3], 0)
        for k in range(1, 7):
            i = round(k * SR / 128)
            here = jump[i - 60:i + 200]
            self.assertLess(abs(int(here.argmax()) - 60) * 128 / SR, .035)
            self.assertLess(np.delete(here, range(max(here.argmax() - 12, 0), here.argmax() + 13)).max(), .3 * here.max())

    def test_jumping_starts_again(self):
        wave = np.sin(2 * np.pi * 220 * np.arange(2 * SR) / SR)[:, None].repeat(2, 1).astype(np.float32)
        slow = Slow(lambda a, n: wave[a:a + n])
        slow.next(0, BLOCK, .5)
        self.assertEqual(slow.next(SR // 2, BLOCK, .5).shape, (BLOCK, 2))
        self.assertEqual(slow.expect, SR // 2 + BLOCK // 2)
        self.assertAlmostEqual(float(np.abs(slow.next(slow.expect, BLOCK, .5)).max()), 1, 1)


if __name__ == "__main__":
    unittest.main()
