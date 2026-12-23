"""界面语言。代码里直接写中文，英文译文放在下面的表里。"""
import locale
import sys

from . import settings

LANGUAGES = {"zh": "中文", "en": "English"}
current = "zh"


class Text:
    """一句可以随时换语言的话：显示的时候才翻译。"""

    def __init__(self, key, **values):
        self.key, self.values = key, values

    def __str__(self):
        words = self.key if current == "zh" else ENGLISH.get(self.key, self.key)
        return words.format(**{k: str(v) if isinstance(v, Text) else v for k, v in self.values.items()})


def t(key, **values):
    return str(Text(key, **values))


def use(language):
    global current
    current = language


def load():
    """用上次选的语言；第一次打开时跟随系统。"""
    saved = settings.get("language")
    use(saved if saved in LANGUAGES else _system_language())


def save():
    settings.put("language", current)


def _system_language():
    if sys.platform == "win32":
        import ctypes
        # 语言编号的低 10 位是主语言，4 表示中文
        return "zh" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 4 else "en"
    return "zh" if (locale.getlocale()[0] or "").startswith("zh") else "en"


ENGLISH = {
    "合唱谱演唱": "Choir Singer",
    "把谱子拖到这里": "Drop your score here",
    "支持 MuseScore 文件（.mscz）和导出的 MusicXML": "MuseScore files (.mscz) and exported MusicXML",
    "选择文件": "Choose file",
    "换一份谱子": "Change score",
    "{count} 个声部，{time}": "Parts: {count}, {time}",
    "这不是谱子文件。请拖入 .mscz、.musicxml、.mxl 或 .xml。":
        "This is not a score. Drop a .mscz, .musicxml, .mxl or .xml file.",
    "效果": "Quality",
    "清晰（像一个人）": "Clear (like one singer)",
    "精细（慢一倍以上）": "Fine (more than twice as slow)",
    "标准": "Standard",
    "厚实（像大合唱）": "Full (like a large choir)",
    "{count} 人": "{count} people",
    "撤回": "Undo",
    "最近打开": "Recent",
    "重新读谱": "Reload score",
    "谱子文件改过了。点“重新读谱”，设置会保留，只重唱改过的句子":
        "The score file has changed. “Reload score” keeps your settings and sings only the changed phrases again",
    "谱子的强弱记号改过了，这些声部用回谱子上的力度：{names}":
        "The dynamics in the score have changed, so these parts follow the score again: {names}",
    "，大约还要 {minutes} 分钟": ", about {minutes} min left",
    "，不到 1 分钟就好": ", less than a minute left",
    "声音设备断开了。请再按一次播放": "The audio device was disconnected. Please press play again",
    "格式": "Format",
    "WAV（音质最好，文件大）": "WAV (best quality, large)",
    "MP3（文件小，方便发给别人）": "MP3 (small, easy to share)",
    "踏板：开": "Pedal: on",
    "踏板：关": "Pedal: off",
    "重做": "Redo",
    "字母歌词按": "Read Latin letters as",
    "英文": "English",
    "汉语拼音": "Pinyin",
    "开始演唱": "Sing",
    "停止": "Stop",
    "打开文件夹": "Open folder",
    "声音": "Voice",
    "音量": "Volume",
    "不唱": "Silent",
    "不弹": "Silent",
    "钢琴（自动下载）": "Piano (download)",
    "选择 SF2 音源…": "Choose an SF2 file…",
    "选择钢琴音源": "Choose a piano sound",
    "SF2 音源": "SF2 sounds",
    "雅马哈三角钢琴采样（FreePats / Zenph Studios），CC BY 3.0：可以自由使用，公开发布时注明来源。":
        "Yamaha grand piano samples (FreePats / Zenph Studios), CC BY 3.0: free to use, credit the source when you publish.",
    "这个音源打不开：{name}": "This sound file cannot be opened: {name}",
    "找不到音频设备，没法播放。导出的文件不受影响。": "No audio device was found, so playback is not possible. Exported files are not affected.",
    "恢复谱面力度": "Reset dynamics",
    "静音": "Mute",
    "独奏": "Solo",
    "导出音频": "Export audio",
    "导出": "Export",
    "轨道": "Tracks",
    "总混音（按现在的静音和独奏）": "Full mix (with the current mute and solo)",
    "文件名": "File name",
    "文件夹": "Folder",
    "浏览…": "Browse…",
    "选择文件夹": "Choose a folder",
    "请选择一个文件夹": "Choose a folder",
    "请至少选一条轨道": "Choose at least one track",
    "会存成 {count} 个文件：{names}": "Files to save: {count} ({names})",
    "这些文件已经有了，要覆盖吗？": "These files already exist. Replace them?",
    "唱好了。按 ▶ 听，或者点“导出音频”保存": "Done. Press ▶ to listen, or “Export audio” to save",
    "正在导出……": "Exporting…",
    "正在弹：{part}": "Playing: {part}",
    "正在更新钢琴……": "Updating the piano…",
    "所有声部都已经是最新的": "All parts are already up to date",
    "点时间轴可以跳转；拖动力度曲线可以调强弱，右键删除一个点": "Click the timeline to jump. Drag the dynamics curve to shape loudness, right-click a point to delete it",
    "乐谱": "Scores",
    "所有文件": "All files",
    "正在读谱……": "Reading the score…",
    "正在停止……": "Stopping…",
    "请至少给一个声部选声音。": "Choose a voice for at least one part.",
    "正在下载 {name}：{percent}": "Downloading {name}: {percent}",
    "下载声音": "Download voices",
    "第一次使用要下载声音，共约 {size} MB。它们由各自的作者免费提供，请先看使用条款：":
        "The voices need to be downloaded once, about {size} MB. "
        "Their authors provide them for free. Please read the terms first:",
    "查看完整条款": "Read the full terms",
    "同意并下载": "Agree and download",
    "取消": "Cancel",
    "出错了，请把下面的内容发给开发者：": "Something went wrong. Please send this to the developer:",
    "已保存到“{folder}”文件夹": "Saved in the folder “{folder}”",
    "这些歌词不认识，读音是猜的：{words}": "Unknown words, pronunciation guessed: {words}",
    "已停止": "Stopped",
    "没有完成": "Not finished",
    "正在准备声音……": "Preparing the voices…",
    "正在唱：{part}": "Singing: {part}",
    "正在混音……": "Mixing…",
    "合唱": "Choir",
    "演唱": "sung",
    "绮萱（女声）": "Qixuan (female)",
    "TIGER（男声）": "TIGER (male)",
    "公开发布作品时，要注明由 AI 合成，并写出“绮萱”和“DiffSinger”。声码器（OpenVPI）仅限非商业用途。":
        "When you publish a work, state that it was made with AI and credit “绮萱” (Qixuan) and “DiffSinger”. "
        "The vocoder (OpenVPI) is for non-commercial use only.",
    "CHiAKi（女声）": "CHiAKi (female)",
    "可以免费使用，也可以商用。公开发布作品时，请注明“Vocal: CHiAKi (DiffSinger)”。":
        "Free to use, also commercially. When you publish a work, credit it as “Vocal: CHiAKi (DiffSinger)”.",
    "仅限非商业用途，请注明声库“TIGER”（作者 tigermeat）。商用需要向作者购买授权。":
        "Non-commercial use only. Please credit the voice “TIGER” by tigermeat. "
        "Commercial use requires a licence from the author.",
    "下载中断了，请重试。": "The download was interrupted. Please try again.",
    "请在 MuseScore 里选“文件 → 导出 → MusicXML”，再打开导出的文件。":
        "In MuseScore, choose File → Export → MusicXML, then open the exported file.",
    "没有找到 MuseScore。{hint}": "MuseScore was not found. {hint}",
    "自动导出没有成功。{hint}": "The automatic export did not work. {hint}",
    "这个文件打不开，请确认它是 MuseScore 导出的 MusicXML。":
        "This file cannot be opened. Please check that it is MusicXML exported from MuseScore.",
    "谱子里有 D.C. 或 D.S. 记号，目前不会跳回去唱。":
        "The score has D.C. or D.S. marks. These jumps are not supported yet.",
    "这种 MusicXML 格式不支持，请用 MuseScore 重新导出。":
        "This kind of MusicXML is not supported. Please export it again from MuseScore.",
    "谱子里没有声部。": "The score has no parts.",
    "谱子里没有可以唱的声部。": "The score has no parts to sing.",
    "“{name}”没有歌词，借用了其他声部的歌词。": "“{name}” has no lyrics, so it uses the lyrics of the other parts.",
    "“{name}”没有歌词，会全部唱“啊”。": "“{name}” has no lyrics, so it will sing “ah”.",
}
