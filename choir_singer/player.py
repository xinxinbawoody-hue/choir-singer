"""播放混音，随时可以暂停和跳转。"""
import numpy as np

from .i18n import Text
from .mixer import SR


class PlayerError(Exception):
    """没法播放，消息可以直接给用户看。"""


class Player:
    def __init__(self, mixer):
        self.mixer = mixer
        self.position = 0                    # 单位是采样
        self.playing = False
        self.audio = self.stream = None

    @property
    def seconds(self):
        return self.position / SR

    def seek(self, seconds):
        self.position = max(0, min(int(seconds * SR), self.mixer.length))

    def toggle(self):
        self.pause() if self.playing else self.play()

    def play(self):
        if self.position >= self.mixer.length:
            self.position = 0
        if self.stream is None:
            try:
                import pyaudio
                self.audio = self.audio or pyaudio.PyAudio()
                self.stream = self.audio.open(rate=SR, channels=2, format=pyaudio.paFloat32, output=True,
                                              frames_per_buffer=1024, stream_callback=self._fill)
            except Exception as e:
                raise PlayerError(Text("找不到音频设备，没法播放。导出的文件不受影响。")) from e
        self.playing = True

    def pause(self):
        self.playing = False

    def _fill(self, data, count, info, status):
        """声卡每次要下一小段声音时调用。暂停时给静音，设备一直开着，所以再按播放没有延迟。"""
        return self.next_block(count).tobytes(), 0   # 0 就是 pyaudio.paContinue

    def next_block(self, count):
        if not self.playing:
            return np.zeros((count, 2), np.float32)
        out = self.mixer.block(self.position, count)
        self.position += count
        if self.position >= self.mixer.length:
            self.position, self.playing = self.mixer.length, False
        peak = float(np.abs(out).max())
        if peak > .98:                       # 播放时把音量或力度调大了：总音量跟着降，不破音
            self.mixer.master *= .98 / peak
            out *= .98 / peak
        return out

    def close(self):
        if self.stream:
            self.stream.close()
        if self.audio:
            self.audio.terminate()
