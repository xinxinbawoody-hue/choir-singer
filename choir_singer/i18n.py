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
    "支持 MuseScore 文件（.mscz）、导出的 MusicXML 和保存过的工程（.choir）": "MuseScore files (.mscz), exported MusicXML and saved projects (.choir)",
    "选择文件": "Choose file",
    "换一份谱子": "Change score",
    "{count} 个声部，{time}": "Parts: {count}, {time}",
    "这不是谱子文件。请拖入 .choir、.mscz、.musicxml、.mxl 或 .xml。":
        "This is not a score. Drop a .choir, .mscz, .musicxml, .mxl or .xml file.",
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
    # 五线谱
    "五线谱": "Score",
    "音轨": "Tracks",
    "{part}，第 {number} 小节，{what}": "{part}, bar {number}, {what}",
    "选中 {count} 个音": "{count} notes selected",
    "全音符": "whole note",
    "二分音符": "half note",
    "四分音符": "quarter note",
    "八分音符": "eighth note",
    "十六分音符": "16th note",
    "三十二分音符": "32nd note",
    "附点": "Dot",
    "延音线：和后面同样高的音连成一个长音": "Tie: join with the next note of the same pitch",
    "歌词": "Lyrics",
    "空格或回车到下一个音，减号表示同一个单词的下一个音节，Esc 取消":
        "Space or Enter: next note. Hyphen: next syllable of the same word. Esc: cancel",
    "删除": "Delete",
    "加小节": "Add bar",
    "删掉选中的小节，所有声部一起删": "Delete the selected bar in every part",
    "（快捷键 {shortcut}）": " (shortcut: {shortcut})",
    "复制了 {count} 个音，选好位置按 Ctrl+V 粘贴": "Copied {count} notes. Select a place and press Ctrl+V to paste",
    "正在排五线谱……": "Drawing the score…",
    "五线谱没有排出来。可以先用“音轨”界面，播放和演唱不受影响":
        "The score could not be drawn. Please use “Tracks” for now; playing and singing still work",
    "拍号": "Time",
    "调号": "Key",
    "{major} 大调 / {minor} 小调": "{major} major / {minor} minor",
    "（{count} 个升号）": " ({count} sharps)",
    "（{count} 个降号）": " ({count} flats)",
    "这一段有反复记号，暂时不能换拍号": "This section has repeat signs, so its time signature cannot be changed yet",
    "有三连音会跨过新的小节线，暂时不能换成这个拍号":
        "A tuplet would cross a new barline, so this time signature is not possible yet",
    "歌词间距": "Lyric spacing",
    "紧凑": "Tight",
    "适中": "Normal",
    "宽": "Wide",
    "很宽": "Very wide",
    "一直到谱子结尾": "To the end of the score",
    "一直到谱子结尾，后面的也都换掉": "To the end of the score, replacing later ones too",
    "上一小节": "Previous bar",
    "下一小节": "Next bar",
    "写音": "Write",
    "先选长短，再在五线谱上点，点哪里就写在哪里": "Choose a length, then click on the staff to write notes there",
    "怎么写谱": "How to edit",
    "写音、改音和写歌词的方法": "How to write notes, change them and enter lyrics",
    "在五线谱上点一下就写一个音。上面可以换长短，按 Esc 或再点“写音”结束": "Click on the staff to write a note. Pick the length above. Press Esc or click “Write” again to finish",
    "请点在五线谱上": "Please click on a staff",
    "休止符：按 A 到 G 写音，或者点“写音”用鼠标写": "rest: press A to G to write a note, or click “Write” to use the mouse",
    "点音符改音，点歌词改歌词": "Click a note to change it, click lyrics to edit them",
    "点音符改音，点歌词改歌词；要写新的音，点“写音”": "Click a note to change it, click lyrics to edit them. To add notes, click “Write”",
    "换调号": "Change key signature",
    "换拍号": "Change time signature",
    "谱子里现在是：": "In the score now:",
    "第 {number} 小节起：{what}": "From bar {number}: {what}",
    "换成": "Change to",
    "也可以自己写，例如 7/4": "You can also type one, such as 7/4",
    "从第": "From bar",
    "小节开始": "on",
    "只到第": "Up to bar",
    "小节": "only",
    "到第 {number} 小节之前（那里开始是 {what}）": "Until bar {number} (where {what} begins)",
    "拍号要写成 4/4 这样": "Write the time signature like 4/4",
    "没有这个小节，请看一下小节号": "There is no such bar. Please check the bar number",
    "结束的小节要在开始的小节后面": "The last bar must come after the first one",
    "换": "Change",
    "从第 {number} 小节开始换成了 {what}，不对的话按 Ctrl+Z 撤回": "Changed to {what} from bar {number}. Press Ctrl+Z to undo",
    "改音": "Change notes",
    "改歌词": "Edit lyrics",
    "小节、拍号和调号": "Bars, time and key signatures",
    "播放": "Play",
    "先在工具栏选长短，点“写音”（或者按 N），再到五线谱上点。点哪里就写在哪里，空小节也可以。写完按 Esc。": "Choose a length in the toolbar, click “Write” (or press N), then click on the staff. Notes go where you click, also in empty bars. Press Esc when done.",
    "也可以点一下休止符，再按 C D E F G A B 键，会一个接一个往后写。": "Or click a rest and press the keys C D E F G A B to write one note after another.",
    "点一个音，按上下方向键改高低（加 Ctrl 是一个八度），或者用鼠标上下拖。按 Delete 变成休止符。": "Click a note and press the up and down arrows (with Ctrl: an octave), or drag it. Delete turns it into a rest.",
    "要换长短，先点那个音，再点工具栏里的音符，或者按数字键 3 到 7。": "To change the length, click the note, then a note value in the toolbar, or press 3 to 7.",
    "直接点歌词就能改。没有歌词的音，双击它，或者选中后按 Ctrl+L。": "Click any lyric to edit it. For a note without lyrics, double-click it, or select it and press Ctrl+L.",
    "写完按空格到下一个音。一个单词分几个音唱，中间按减号，例如 fu-ture。": "Press Space for the next note. To split a word over several notes, press the hyphen, as in fu-ture.",
    "都在最上面的“音符”菜单里。拍号和调号可以选从第几小节换到第几小节。": "All in the “Notes” menu at the top. For time and key signatures you can choose the first and last bar.",
    "空格是播放和暂停，Home 从头播放。从选中的音开始放。选中一段再点循环，就只重复这一段。": "Space plays and pauses, Home plays from the start. Playback begins at the selected note. Select a passage and click loop to repeat just that.",
    "打开谱子…": "Open score…",
    "文件": "File",
    "编辑": "Edit",
    "音符": "Notes",
    "视图": "View",
    "帮助": "Help",
    "导出音频…": "Export audio…",
    "退出": "Exit",
    "剪切": "Cut",
    "复制": "Copy",
    "粘贴": "Paste",
    "删除选中的音": "Delete selected notes",
    "写歌词": "Write lyrics",
    "延音线": "Tie",
    "换拍号…": "Change time signature…",
    "换调号…": "Change key signature…",
    "在后面加一个小节": "Add a bar after this one",
    "删掉这个小节": "Delete this bar",
    "放大": "Zoom in",
    "缩小": "Zoom out",
    "播放或暂停": "Play or pause",
    "空格": "Space",
    "从头播放": "Play from start",
    "循环选中的一段": "Loop the selection",
    "知道了": "Got it",
    "从头播放（快捷键 Home）": "Play from the start (Home)",
    "播放或暂停（快捷键 空格）": "Play or pause (Space)",
    "循环：先选中一段（点第一个音，按住 Shift 点最后一个音），再点这里": "Loop: select a passage (click the first note, Shift-click the last), then click here",
    "第 {number} 小节": "Bar {number}",
    "不再循环": "Loop off",
    "循环播放选中的一段": "Looping the selected passage",
    "循环播放整首；先选中一段音，就只循环那一段": "Looping the whole score. Select a passage first to loop only that",
    "大小 {percent}": "Size {percent}",
    "保存": "Save",
    "保存工程": "Save project",
    "工程另存为…": "Save project as…",
    "合唱工程": "Choir project",
    "工程已保存成“{name}”，下次打开它就能接着改": "Project saved as “{name}”. Open it next time to carry on",
    "导出 MusicXML": "Export MusicXML",
    "导出 MusicXML（给 MuseScore）…": "Export MusicXML (for MuseScore)…",
    "这个工程文件打不开，可能已经损坏。": "This project file cannot be opened. It may be damaged.",
    "Ctrl+S 存成工程文件（.choir），谱子、音量、力度和人数都在里面，下次打开接着改。": "Ctrl+S saves a project file (.choir) with the score, volumes, dynamics and singer counts, so you can carry on next time.",
    "要在 MuseScore 里打开，用“文件”菜单里的“导出 MusicXML”。": "To open the score in MuseScore, use “Export MusicXML” in the File menu.",
    # 改谱子
    "请先点选一个音符": "Please select a note first",
    "请先点选一个音符或休止符": "Please select a note or rest first",
    "装饰音暂时不能改": "Grace notes cannot be edited yet",
    "超出范围了": "That is out of range",
    "三连音这类音符暂时不能改长短": "The length of tuplet notes cannot be changed yet",
    "三连音暂时不能复制": "Tuplets cannot be copied yet",
    "会盖住三连音的一部分，暂时不能这样改": "This would cover part of a tuplet, which is not possible yet",
    "这个长短写不出来": "This length cannot be written",
    "这里写不下": "There is no room here",
    "这里的写法太复杂，暂时不能改": "The notation here is too complex to edit for now",
    "后面没有小节了，请先加一个小节": "There are no more bars. Please add one first",
    "下一小节里没有这个声部，写不过去": "The next bar does not have this voice, so the note cannot continue there",
    "后面的音不一样高，连不起来": "The next note has a different pitch, so they cannot be tied",
    "休止符上不能写歌词": "Rests cannot have lyrics",
    "只剩一个小节了": "This is the only bar left",
    "这个小节有反复记号，请先在 MuseScore 里去掉再删": "This bar has a repeat sign. Please remove it in MuseScore first",
    "正在忙，等一下或者先点“停止”再改": "Busy right now. Wait a moment, or press Stop before editing",
    "正在后台重唱改过的句子，可以继续改、继续听": "Singing the changed phrases in the background. You can keep editing and listening",
    "改过的句子唱好了": "The changed phrases are ready",
    "改过的句子没有唱好：{reason}": "The changed phrases could not be sung: {reason}",
    "改过的句子还没重唱完，请稍等，或者点“开始演唱”": "The changed phrases are not ready yet. Please wait, or press Sing",
    "改": "edited",
    "为了保护原来的谱子，请换一个文件名。": "Please choose another file name, so that the original score is kept.",
    "谱子已存成“{name}”，可以用 MuseScore 打开": "Saved as “{name}”. MuseScore can open it",
    "改过的内容还没有保存。要先存成工程文件吗？": "The score has unsaved changes. Save them first?",
}
