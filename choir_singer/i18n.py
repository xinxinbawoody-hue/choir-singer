"""界面语言。代码里直接写中文，英文译文放在下面的表里。"""
import locale
import re
import sys

from . import settings
from .system import keys

LANGUAGES = {"zh": "中文", "en": "English"}
current = "zh"


class Text:
    """一句可以随时换语言的话：显示的时候才翻译。"""

    def __init__(self, key, **values):
        self.key, self.values = key, values

    def __str__(self):
        words = self.key if current == "zh" else ENGLISH.get(self.key, self.key)
        shown = {k: str(v) if isinstance(v, Text) else v for k, v in self.values.items()}
        if current == "en" and "、" in str(shown.get("names")):             # 一串名字
            shown["names"] = shown["names"].replace("、", ", ")
        words = keys(words).format(**shown)
        return _single(words) if current == "en" and self.values.get("count") == 1 else words


def _single(words):
    """英文里数目是 1 的时候不用复数：1 notes are → 1 note is。"""
    words = re.sub(r"\b1 (note|sharp|flat|page|place|pedal line)s\b( are\b)?", lambda m: f"1 {m[1]}" + (" is" if m[2] else ""), words)
    return words.replace("1 people", "1 person").replace("1 more are", "1 more is")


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
    if sys.platform == "darwin":             # 从访达打开的软件，没有 LANG 这些设置
        import subprocess
        try:
            languages = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True, timeout=5).stdout
            return "zh" if re.search(r"[A-Za-z]+", languages)[0] == "zh" else "en"
        except (OSError, subprocess.TimeoutExpired, TypeError):
            return "en"
    return "zh" if (locale.getlocale()[0] or "").startswith("zh") else "en"


ENGLISH = {
    "合唱谱演唱": "Choir Singer",
    "窗口": "Window",
    "把谱子拖到这里": "Drop your score here",
    "支持 MuseScore 文件（.mscz）、导出的 MusicXML、MIDI 和保存过的工程（.choir）": "MuseScore files (.mscz), exported MusicXML, MIDI and saved projects (.choir)",
    "选择文件": "Choose file",
    "{count} 个声部，{time}": "Parts: {count}, {time}",
    "这个打不开。请拖入 .choir、.mscz 或 MusicXML；用别的软件写的谱子，请先在那里导出成 MusicXML。":
        "This cannot be opened. Drop a .choir, .mscz or MusicXML file. For scores from other programs, export MusicXML there first.",
    "效果": "Quality",
    "清晰（像一个人）": "Clear (like one singer)",
    "精细（慢一倍以上）": "Fine (more than twice as slow)",
    "标准": "Standard",
    "厚实（像大合唱）": "Full (like a large choir)",
    "{count} 人": "{count} people",
    "排练记号": "Rehearsal mark",
    "排练记号 A、B、C1…": "Rehearsal mark A, B, C1…",
    "排练记号（A、B、C1）…": "Rehearsal mark (A, B, C1)…",
    "第": "Bar",
    "小节开头写": "starts with",
    "第 {number} 小节的排练记号：": "Rehearsal mark in bar {number}:",
    "就是谱子上带方框的 A、B、C1，排练时说“从 B 开始”。也可以写“副歌”这样的字。":
        "The boxed A, B, C1 in the score, so you can say “from B” in rehearsal. Words such as “Chorus” work too.",
    "第 {number} 小节写上了排练记号 {text}，点它可以改": "Bar {number} now has the rehearsal mark {text}. Click it to change it",
    "第 {number} 小节的排练记号去掉了": "Rehearsal mark removed from bar {number}",
    "去掉这个记号": "Remove mark",
    "谱子上带方框的 A、B、C1：点它就能改字或者去掉；要加新的，先点那个小节里的音，再用“谱子 → 排练记号”，或者按 Ctrl+M。":
        "The boxed A, B, C1 in the score: click one to change or remove it. To add one, click a note in the bar and choose Score → Rehearsal mark, or press Ctrl+M.",
    "{count} 条提醒": "Notes: {count}",
    "{count} 个词的读音是猜的": "Guessed words: {count}",
    "有声部分开又合起来": "Some parts divide and join",
    "▾ 收起底栏": "▾ Hide bottom bar",
    "▴ 显示底栏": "▴ Show bottom bar",
    "底栏": "Bottom bar",
    "底栏（演唱和播放）": "Bottom bar (sing and play)",
    "底栏里的效果和音准": "Quality and tuning in the bottom bar",
    "最底下的说明文字": "Hint line at the very bottom",
    "打开或收起最下面的演唱和播放那几行": "Show or hide the bottom rows for singing and playing",
    "现在点一个音，文字就写在它上面。不写了按 Esc": "Now click a note; the text is written above it. Press Esc to cancel",
    "文字，写在选中的音上面，例如 dolce、More intense": "Text above the selected note, such as dolce or More intense",
    "写文字（表情、速度）…": "Add text (expression, tempo)…",
    "谱子上的文字": "Text on the score",
    "例如 dolce、More intense、渐弱。写 rit.、accel.、a tempo、cresc.、dim.、Swing 或者 Andante 这样的速度，唱的时候会照着做；别的字只显示在谱子上。":
        "For example dolce or More intense. The singers follow rit., accel., a tempo, cresc., dim., Swing and tempo words such as Andante; other text is only shown.",
    "去掉这些字": "Remove this text",
    "停止演唱": "Stop singing",
    "“视图”菜单里可以藏起整个底栏（或按 F9）、效果那一行，或者最底下的说明文字，谱子就能看见更多。藏起来以后，演唱在“播放”菜单里，空格照样是播放和暂停。":
        "The View menu can hide the whole bottom bar (or press F9), the quality row or the hint line, to show more of the score. While it is hidden, Sing is in the Play menu, and Space still plays and pauses.",
    "共 {count} 人": "{count} in all",
    "分开又合起来的声部（人数怎么分）…": "Parts that divide and join (head-count)…",
    "分开又合起来的声部": "Parts that divide and join",
    "哪几行是同一批人在唱？": "Which staves are sung by the same people?",
    "“从它分出来”：总人数不变，分开时平分，例如 Tenor 1 和 Tenor 1 div.。“空着时去唱它”：平时各唱各的，自己这行没有印的时候去帮着唱，例如最后只剩一行男高音。只改音量，不用重新唱。":
        "“Divides from”: the number of people stays the same and they share out, as with Tenor 1 and Tenor 1 div. “Joins when empty”: separate people who help out while their own staff is not printed, for example when only one tenor staff is left. Only the loudness changes, so nothing is sung again.",
    "自己一批": "On its own",
    "从“{name}”分出来": "Divides from “{name}”",
    "空着时去唱“{name}”": "Joins “{name}” when empty",
    "同一批人，分开时平分：{names}。": "Same people, shared out when divided: {names}. ",
    "只印一行时一起唱：{names}。": "Together when only one staff is printed: {names}. ",
    "不对的话，在“谱子 → 分开又合起来的声部”里改": "To change this, choose Score → Parts that divide and join",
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
    "踏板": "Pedal",
    "真人感": "Human",
    "外观": "Appearance",
    "跟随系统": "Same as the system",
    "浅色": "Light",
    "深色": "Dark",
    "钢琴高级选项": "Piano options",
    "钢琴高级选项…": "Piano options…",
    "起伏": "Rise and fall",
    "平稳": "Even",
    "起伏大": "Expressive",
    "段落对比": "Loud and soft sections",
    "照谱面": "As written",
    "对比强": "More contrast",
    "左右手": "Hands",
    "左手突出": "Left hand",
    "右手突出": "Right hand",
    "松紧": "Timing",
    "整齐": "Strict",
    "松弛": "Loose",
    "踩多久": "Held for",
    "干净": "Clean",
    "连贯": "Connected",
    "混响": "Reverb",
    "干": "Dry",
    "空旷": "Large hall",
    "混响是演唱以后听到的，拖动时马上变；别的松开鼠标以后重弹一遍，播放不会停。MIDI 里没有混响。":
        "Reverb is heard once the piano has been played, and changes as you drag. The others play the piano again when you let go, without stopping playback. MIDI files have no reverb.",
    "恢复默认": "Reset",
    "只听钢琴": "Piano only",
    "听全部": "Hear everything",
    "钢琴换好了": "The piano is up to date",
    "正在更新钢琴，可以接着听……": "Updating the piano, you can keep listening…",
    "钢琴弹得更像真人": "Play the piano more like a person",
    "钢琴踩踏板": "Piano pedal",
    "踏板打开了": "The pedal is on",
    "踏板关掉了": "The pedal is off",
    "踏板打开了，照谱子上写的踩": "The pedal is on and follows the score",
    "踏板照谱子上写的踩": "The pedal follows the score",
    "自动踏板": "Auto pedal",
    "自动踏板打开了，谱子上用虚线标出来。想自己改，点一下虚线，再拖两头的圆点": "Automatic pedal is on, shown as a dashed line. To edit it, click the dashed line and drag the dots at its ends",
    "谱上写的": "From the score",
    "自动的": "Automatic",
    "踏板用自动的，不用谱上写的": "Use automatic pedal instead of the score's",
    "加踏板线": "Add pedal line",
    "钢琴踏板。先选中一段音再点“加踏板线”；点谱上的踏板线，拖两头改长短，按 Delete 删掉": "Piano pedal. Select notes, then click Add pedal line. Click a pedal line in the score to drag its ends, or press Delete to remove it",
    "钢琴像真人那样弹，有起伏；谱子没有改": "The piano is played more like a person, with some rise and fall. The score is unchanged",
    "钢琴照着谱子弹，不另外加起伏": "The piano follows the score exactly, with nothing added",
    "重做": "Redo",
    "字母歌词按": "Read Latin letters as",
    "英文": "English",
    "汉语拼音": "Pinyin",
    "拉丁文": "Latin (church)",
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
    "会存成 {count} 个文件：\n{names}": "Files to save: {count} ({names})",
    "这些文件已经有了，要覆盖吗？": "These files already exist. Replace them?",
    "唱好了。按 ▶ 听，或者点“导出”保存成音频": "Done. Press ▶ to listen, or “Export” to save the audio",
    "正在导出……": "Exporting…",
    "正在弹：{part}": "Playing: {part}",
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
    "确定": "OK",
    "点谱子左边的名字，或者“谱子 → 声部”：可以改名、加一个声部、删掉一个、按箭头换先后。": "Click a name at the left of the score, or use “Score → Parts”: rename parts, add one, remove one, or change the order with the arrows.",
    "声部（改名、加、删、换顺序）…": "Parts (rename, add, remove, reorder)…",
    "要移一个音程，用“音符 → 移高或移低一个音程”。按 J 换写法，例如 C♯ 变成 D♭，音高不变。按 R 把选中的一段在后面再写一遍，选着整个小节也行。": "To move notes by an interval, use “Notes → Move by an interval”. J respells a note, for example C♯ as D♭, at the same pitch. R writes the selection once more right after it; this works for whole bars too.",
    "五连音、六连音这些：点“记号”，在“连音”那一行选平分成几个。": "For quintuplets, sextuplets and so on, click “Marks” and pick the number in the “Tuplets” row.",
    "连音：把选中的音平分成几个。附点音符能分成 2、4、5、7 个，别的能分成 3、5、6、7 个": "Tuplets: divide the selected note. Dotted notes divide into 2, 4, 5 or 7, others into 3, 5, 6 or 7",
    "附点音符能分成二、四、五、七连音，没有附点的音能分成三、五、六、七连音": "Dotted notes divide into 2, 4, 5 or 7; notes without a dot divide into 3, 5, 6 or 7",
    "这个音太短，不能再分了": "This note is too short to divide",
    "在后面再写一遍": "Repeat right after", "移高或移低一个音程…": "Move by an interval…", "换一种写法（♯ 和 ♭）": "Respell (♯ and ♭)",
    "选中的音移高或移低": "Move the selected notes", "移高": "Up", "移低": "Down", "只用调里的音（按音阶走，不加临时记号）": "Stay in the key (scale steps, no accidentals)",
    "这个音没有别的写法": "This note has no other spelling",
    "后面这个小节里没有这个声部，写不下": "The next bar doesn’t have this voice, so there is no room",
    "换谱号": "Change clef", "换谱号…": "Change clef…", "音高不变，只是换一种谱号来写。一直管到这一行下一个换谱号的地方。": "The pitches stay the same, only the clef changes. It lasts until the next clef on this staff.",
    "，第 {number} 行": ", staff {number}", "从第几小节": "From bar", "这里已经是这个谱号了": "This clef is already there",
    "高音谱号": "Treble clef", "高音谱号，低八度（男高音）": "Treble clef, octave lower (tenor)", "低音谱号": "Bass clef", "中音谱号": "Alto clef", "次中音谱号": "Tenor clef",
    "高音谱号，高八度": "Treble clef, octave higher", "低音谱号，低八度": "Bass clef, octave lower",
    "请先点选要换谱号的那一行里的一个音或者小节": "First click a note or bar on the staff whose clef you want to change",
    "谱号换好了，不对的话按 Ctrl+Z 撤回": "Clef changed. Press Ctrl+Z to undo",
    "插入几个小节…": "Insert bars…", "插入小节": "Insert bars", "加几个": "How many", "加在": "Where", "插入": "Insert", "谱子最后": "At the end",
    "第 {number} 小节前面": "Before bar {number}", "第 {number} 小节后面": "After bar {number}",
    "加了 {count} 个空小节，不对的话按 Ctrl+Z 撤回": "Added {count} empty bars. Press Ctrl+Z to undo",
    "最前面是弱起小节，它前面不能再加小节": "The score starts with a pickup, so no bar can go before it",
    "小节线": "Barline", "小节线（双线、终止线、虚线）…": "Barline (double, final, dashed)…", "第 {number} 小节右边画": "Right of bar {number}",
    "普通": "Normal", "双线（一段结束）": "Double (end of a section)", "终止线（全曲结束）": "Final (end of the piece)", "虚线": "Dashed", "点线": "Dotted", "不画": "Hidden",
    "这里是反复记号，请先用“谱子”菜单里的“反复、结尾和 D.C.…”去掉它": "There is a repeat sign here. Remove it first with “Repeats, endings and D.C.…” in the “Score” menu",
    "点一个音，按 Ctrl+K，写上 C、F#m7、Bbmaj7、G/B 这样的和弦，它就写在谱子上面。点写好的和弦可以改，空着就是去掉。": "Click a note, press Ctrl+K and type a chord such as C, F#m7, Bbmaj7 or G/B. It is written above the staff. Click a chord to change it; leave it empty to remove it.",
    "“音符 → 听着谱子自动写和弦”会把整份谱子的和弦都标出来，有不对的点一下就能改。": "“Notes → Work out the chords” labels the chords of the whole score. Click any that are wrong to change them.",
    "和弦记号": "Chord symbols", "和弦记号（C、Am7）…": "Chord symbol (C, Am7)…", "听着谱子自动写和弦": "Work out the chords", "去掉所有和弦": "Remove all chord symbols",
    "和弦": "Chord", "空着就是去掉。": " Leave it empty to remove it.", "谱子上写成：{text}": "On the score: {text}",
    "例如 C、Am、F#m7、Bbmaj7、Dsus4、G/B、C7b9。升号写 #，降号写 b。只写在谱子上，不会响。": "For example C, Am, F#m7, Bbmaj7, Dsus4, G/B, C7b9. Type # for sharp and b for flat. Chords are only written, not played.",
    "看不懂这个和弦。要写成 C、F#m7、Bbmaj7、G/B 这样": "This is not a chord I know. Write it like C, F#m7, Bbmaj7 or G/B",
    "请先点选一个音符或休止符，和弦写在它上面": "First click a note or rest; the chord goes above it",
    "和弦写好了，点一下可以改。不想要就按 Ctrl+Z 撤回": "Chords written. Click one to change it, or press Ctrl+Z to undo",
    "谱子上没有和弦记号": "There are no chord symbols", "谱子里还没有音，听不出和弦": "There are no notes yet to work out chords from",
    "第 {number} 小节从新的一页开始。同样再点一次就取消": "Bar {number} now starts a new page. Do the same again to undo it",
    "第 {number} 小节前面的换页取消了": "Removed the page break before bar {number}",
    "在这个小节后面换页（再点一次取消）": "Page break after this bar (again to remove)", "Ctrl+回车": "Ctrl+Enter",
    "导出图片": "Export pictures", "导出图片（PNG）…": "Export pictures (PNG)…", "图片": "Picture", "图片没有存成。": "The pictures were not saved.",
    "图片存好了：{name}，一共 {count} 页": "Pictures saved: {name}, {count} pages", "正在导出图片……": "Exporting pictures…",
    "“文件 → 导出图片”是一页一张图片，可以直接发到聊天里。": "“File → Export pictures” makes one picture per page, ready to send in a chat.",
    "钢琴缩谱": "Piano reduction", "加一行钢琴缩谱（排练时弹）": "Add a piano reduction (for rehearsals)", "谱子里没有人声，没有可以缩的": "There are no voices to reduce",
    "钢琴缩谱加在最下面了，现在是静音的，想听就点掉它的 M。要单独印，用“抽出声部，做成分谱”": "The piano reduction is at the bottom. It is muted; click its M to hear it. To print it alone, use “Extract parts”",
    "。有 {count} 个小节节奏太复杂，只写了一部分音": ". In {count} bars the rhythm is too complex, so some notes were left out",
    "“谱子 → 加一行钢琴缩谱”把合唱的所有声部并成两行钢琴谱，加在最下面，给排练弹琴的人看。改了合唱以后再点一次，就重新写一遍。": "“Score → Add a piano reduction” puts all choir parts on two piano staves at the bottom, for the rehearsal pianist. After changing the choir, choose it again to rewrite it.",
    "查找和替换歌词…": "Find and replace lyrics…",
    "查找歌词": "Find lyrics",
    "找": "Find",
    "上一处": "Previous",
    "下一处": "Next",
    "换这一处": "Replace",
    "全部换": "Replace all",
    "没有找到": "Not found",
    "第 {now} 处，一共 {count} 处：{name}，第 {number} 小节": "{now} of {count}: {name}, bar {number}",
    "换了 {count} 处，不对的话按 Ctrl+Z 撤回": "Replaced {count}. Press Ctrl+Z to undo",
    "原来是 {old} 个音唱的，新的歌词分成了 {new} 个。英文单词中间用减号分开，例如 fu-ture": "The old words take {old} notes, the new ones {new}. Split words with hyphens, for example fu-ture",
    "找一句歌词：按 Ctrl+F。一个词分成几个音唱也找得到，字数一样的话可以把每一处都换掉。": "To find words, press Ctrl+F. A word split over several notes is found too. If the new words take as many notes, you can replace them everywhere.",
    "声部 {k}": "Voice {k}",
    "同一行谱上写两个声部：第 1 个符干朝上，第 2 个朝下，各写各的长短": "Write two voices on one staff: voice 1 has stems up, voice 2 stems down, each with its own rhythm",
    "现在写的是同一行谱的第二个声部，符干朝下，原来的音不动。再按 V 回到第一个": "Now writing the second voice on this staff, stems down. The other notes stay as they are. Press V to go back to the first",
    "现在写的是第一个声部": "Now writing the first voice",
    "三连音这样的音还不能换声部": "Notes in a tuplet can't be moved to the other voice yet",
    "换到同一行谱的另一个声部": "Move to the other voice on this staff",
    "一行谱上写两个声部、各有各的节奏：“写音”开着的时候按 V（或者点旁边的“声部 1”），写下去的就是第二个声部，符干朝下。没在写音时，选中几个音再按 V，就把它们换到另一个声部，和弦里只选下面那个音就能把它分出来。":
        "Two voices on one staff, each with its own rhythm: while writing notes, press V (or click “Voice 1” next to the button) and what you write goes into the second voice, stems down. When not writing, select notes and press V to move them to the other voice. Select only the lower note of a chord to split it off.",
    "这个 MIDI 文件里没有音符，或者已经损坏。": "This MIDI file has no notes in it, or it is damaged.",
    "“打开谱子”也能打开 MIDI 文件：声部、小节、长短和歌词会自动写成谱子。照着节拍器弹的最准，打开以后再检查一下长短。":
        "You can also open a MIDI file: parts, bars, note lengths and lyrics are turned into a score. It works best if it was played to a metronome; check the note lengths afterwards.",
    "横着一页一页翻（像翻书）": "Pages side by side (like a book)",
    "看见整页": "Whole page",
    "翻页": "Turning pages",
    "“视图 → 横着一页一页翻”（F8）：纸从左往右摆，一次看见整页，窗口够宽就并排放两页。播放到下一页会自己翻过去；自己翻用 PageUp、PageDown 或滚轮。再选一次就回到从上往下。":
        "View → Pages side by side (F8) lays the pages from left to right and shows whole pages, two at a time when the window is wide enough. They turn by themselves during playback; turn them yourself with Page Up, Page Down or the wheel. Choose it again to go back to one page below the other.",
    "合唱排练": "Rehearsal", "合唱排练（选自己的声部）…": "Rehearsal (choose your part)…", "排练": "Rehearse", "我是": "I sing", "还没选": "Not chosen yet",
    "别的声部多响": "Other parts", "放多快": "Speed", "播放以前给起音": "Give the starting notes", "结束排练": "End rehearsal",
    "播放以前会先给每个声部的第一个音": "Every part's first note will be given before playback", "不再给起音": "Starting notes are off",
    "自己的声部突出来了，别的声部轻一些": "Your part stands out and the others are quieter", "所有声部恢复原样": "All parts are back to normal",
    "合唱排练：选自己的声部，它会突出来，别的变淡变轻；还可以放慢、循环、给起音": "Rehearsal: choose your part and it stands out while the others fade; also slow down, loop and get the starting note",
    "要循环几小节：先在谱子上点第一个音，按住 Shift 点最后一个音，再勾上“循环”。这里的设置只影响看和听，不改谱子。":
        "To loop a few bars, click the first note in the score, Shift-click the last one, then tick the loop box. Nothing here changes the score, only what you see and hear.",
    "点工具栏右边的“排练”，选“我是男低音”：自己的声部在谱子上垫一条浅蓝色，别的声部变淡，播放时也变轻。别的声部多响可以拖着调。":
        "Click Rehearse at the right of the toolbar and choose your part, for example Bass. It gets a light blue band in the score; the other parts fade and are quieter during playback. A slider sets how loud they are.",
    "同一个小窗口里可以放慢（音高不变）、循环选中的几小节、播放以前给起音（从低到高，选了自己的声部就只给自己的）、打节拍、横着翻页。这些都不改谱子，也不进导出的音频。":
        "The same window slows playback down without changing the pitch, loops the selected bars, gives the starting notes (low to high, or only yours once you chose a part), turns on the metronome and lays the pages side by side. None of this changes the score or the exported audio.",
    "比上面的{name}还高（{own} 和 {other}），两个声部交叉了": "higher than the {name} above it ({own} against {other}): the parts cross",
    "导出练习包（每个声部的 MP3 和 PDF）…": "Export practice pack (MP3 and PDF for every part)…", "练习包": "Practice pack", "总混音 MP3": "Full mix MP3", "总混音": "Full_mix",
    "每个声部一个 MP3（自己的声部响，别的轻）和一个 PDF（自己的声部突出，别的变淡），放在同一个文件夹里，可以直接发给大家。":
        "An MP3 for every part (that part loud, the others soft) and a PDF (that part stands out, the others faded), all in one folder, ready to send to the choir.",
    "还没唱好的声部只有 PDF，没有 MP3：{names}。想要 MP3，先点“开始演唱”。": "Parts that have not been sung yet get a PDF but no MP3: {names}. Click Sing first if you want the MP3s.",
    "把练习包放在哪个文件夹里": "Where to put the practice pack", "“{name}”文件夹已经有了，里面同名的文件会换成新的，继续吗？": "The folder “{name}” already exists. Files with the same names will be replaced. Continue?",
    "选文件夹并导出": "Choose folder and export", "正在导出练习包……": "Exporting the practice pack…",
    "“导出 → 练习包”：每个声部一个 MP3 和一个 PDF，自己的声部突出，一次全部存好，可以直接发给合唱团。":
        "Export → Practice pack saves an MP3 and a PDF for every part in one go, each with that part standing out, ready to send to the choir.",
    "导出练习视频（MP4）…": "Export practice video (MP4)…", "停止做视频": "Stop making the video", "练习视频": "Practice video", "导出视频": "Export video", "完整的合唱": "The full choir",
    "正在做视频……": "Making the video…", "正在下载 FFmpeg……": "Downloading FFmpeg…", "ffmpeg 没有存成视频": "ffmpeg could not write the video",
    "练唱：{name}（自己的声部突出）": "Practice: {name} (this part stands out)", "下载的文件不完整，请再试一次。": "The downloaded file is incomplete. Please try again.",
    "谱子跟着歌声走，光标指着唱到的地方，存成 MP4，可以发到群里或者传到网上。": "The score moves along with the singing and a line shows the current place. Saved as an MP4 you can send or upload.",
    "还有声部没唱好，视频里那些地方是简单音色。想要真唱，先点“开始演唱”。": "Some parts have not been sung yet and will use a simple sound. Click Sing first to get real singing.",
    "第一次要下载压缩视频用的 FFmpeg，约 {size} MB。它是免费的开源软件（GPL），从 Python 的官方软件库 pypi.org 下载，只放在本软件的文件夹里。":
        "The first time, FFmpeg has to be downloaded to compress the video, about {size} MB. It is free open-source software (GPL), comes from pypi.org, the official Python package site, and stays in this program's own folder.",
    "这台电脑上没有 FFmpeg，请先自己安装。": "FFmpeg is not on this computer. Please install it first.",
    "“导出 → 练习视频”：谱子跟着歌声往下走，存成 MP4，可以是完整的合唱，也可以突出一个声部。": "Export → Practice video saves an MP4 in which the score follows the singing, for the full choir or with one part standing out.",
    "歌词下面写怎么读（拼音、音标）": "Pronunciation under the lyrics (pinyin, IPA)", "歌词下面写上了拼音和音标，软件就是照着它唱的": "Pinyin and IPA are shown under the lyrics, exactly as the program sings them",
    "不再写拼音和音标": "Pronunciation is hidden",
    "想知道一个字怎么读：“视图 → 歌词下面写怎么读”，汉字下面写拼音，英文和拉丁文写国际音标，导出的 PDF 里也有。":
        "To see how the words are pronounced, choose View → Pronunciation under the lyrics: pinyin for Chinese, IPA for English and Latin. It is printed in the PDF too.",
    "简谱": "Numbers",
    "导出简谱（PDF 或图片）…": "Export numbered notation (PDF or pictures)…",
    "导出简谱": "Export numbered notation",
    "简谱没有存成。如果同名的文件正开着，请先关掉它再试。": "The numbered notation was not saved. If a file with the same name is open, close it and try again.",
    "简谱存好了：{name}，一共 {count} 页": "Numbered notation saved: {name}, {count} pages",
    "这份谱子没有人声，没有简谱可以看": "This score has no voices, so there is no numbered notation to show",
    "男声实际低八度": "Men sound an octave lower",
    "点一个音，就从那里开始放；改谱子请回到五线谱，这里会跟着变": "Click a note to play from there. Edit in the staff view, and this page follows",
    "左上角选“简谱”，人声就排成简谱（钢琴不写）。小调从 6 开始；男声照合唱谱的习惯写高八度。点一个音就从那里开始放，按住 Ctrl 滚轮放大。改谱子在五线谱上改，简谱会跟着变。“导出 → 导出简谱”存成 PDF 或图片。":
        "Choose Numbers at the top left to see the voices in numbered notation (jianpu), without the piano. Minor keys start from 6, and men's parts are written an octave higher, as usual in choir scores. Click a note to play from there, and hold Ctrl with the wheel to zoom. Edit in the staff view and this page follows. Export → Export numbered notation saves a PDF or pictures.",
    "跟唱打分": "Sing along", "跟唱打分（用麦克风）…": "Sing along and get a score (microphone)…",
    "这份谱子没有人声": "This score has no voices",
    "我唱": "I sing", "麦克风": "Microphone", "电脑默认的": "System default", "我的声部也小声放出来": "Also play my part softly",
    "请戴耳机，不然麦克风会把伴奏也听进去。唱高或唱低一个八度都可以。声音只用来听音高，不会录下来，也不会上传。":
        "Wear headphones, or the microphone hears the accompaniment too. Singing an octave higher or lower is fine. The sound is only used to find the pitch. It is not recorded or uploaded.",
    "开始跟唱": "Start", "从头开始": "From the beginning", "停下来看分数": "Stop and score", "正在听……": "Listening…",
    "麦克风没有声音。请看看它插好没有，电脑的隐私设置里有没有允许使用麦克风。":
        "No sound from the microphone. Check that it is plugged in and that the computer's privacy settings allow using it.",
    "准": "In tune", "偏高": "Sharp", "偏低": "Flat", "唱成了别的音": "Wrong note", "没唱到": "Not sung",
    "要唱 {name}": "Sing {name}", "你唱 {name}": "You: {name}",
    "还没有听到能打分的音。跟着放出来的声音唱久一点再停。": "No notes to score yet. Sing along a little longer before you stop.",
    "{score} 分（一共 {count} 个音）": "{score} points ({count} notes)",
    "整体偏高 {cents} 音分（100 音分是一个半音）": "Sharp overall by {cents} cents (100 cents are a semitone)",
    "整体偏低 {cents} 音分（100 音分是一个半音）": "Flat overall by {cents} cents (100 cents are a semitone)",
    "先练这几个地方（点一下就翻过去）：": "Practise these first (click to go there):",
    "“播放 → 跟唱打分”：戴上耳机，选自己的声部，跟着别的声部唱。谱子上绿点是准，▲ 是偏高，▼ 是偏低，叉是唱成了别的音，空心的圈是没唱到。停下来就有分数，还会列出最该练的几小节。声音只用来听音高，不录下来，也不上传。":
        "Play → Sing along: put on headphones, choose your part and sing with the others. On the score a green dot is in tune, ▲ is sharp, ▼ is flat, a cross is a wrong note and an empty circle was not sung. Stop to get a score and the bars to practise first. The sound is only used to find the pitch. It is not recorded or uploaded.",
    "自动配和声": "Harmonize", "自动配和声（从旋律写成四部）…": "Harmonize a melody (four parts)…",
    "旋律在": "Melody in", "别的声部": "Other parts", "写出来": "Write",
    "和旋律一起唱歌词（四部合唱）": "Sing the words with the melody (chorale)", "唱长音铺在下面（呜——）": "Hold long notes underneath (ooh)",
    "把用到的和弦也写在谱子上": "Also write the chords on the score",
    "写出女低、男高、男低，旋律不动。空着的声部直接写进去，已经写了东西的声部不会改。谱子上有和弦记号就照着和弦写，想要什么和弦，先写上再来配。这是一份草稿，写完再自己改；不满意按 Ctrl+Z 撤回。":
        "Writes alto, tenor and bass and leaves the melody alone. Empty parts are filled in, and parts that already have notes are not changed. If the score has chord symbols they are followed, so write the chords you want first. The result is a draft to edit. Ctrl+Z undoes it.",
    "这个声部还没有音，先写好旋律再配和声": "This part has no notes yet. Write the melody first",
    "先在一个声部里写好旋律，再来配和声": "Write a melody in one part first, then harmonize it",
    "女低、男高、男低写好了，是一份草稿，可以接着改；按 Ctrl+Z 撤回": "Alto, tenor and bass are written. This is a draft to work on. Ctrl+Z undoes it",
    "。旋律有点低，下面的声部挤在一起：把旋律移高几个音再配，会好听一些": ". The melody is rather low, so the parts below are crowded. Move it up a few notes and try again for a better result",
    "“谱子 → 自动配和声”：先在一个声部里写好旋律，选一下，就会写出女低、男高、男低。可以和旋律一起唱歌词，也可以唱长音铺在下面。":
        "Score → Harmonize a melody: write a melody in one part, choose it, and alto, tenor and bass are written for you. They can sing the words with the melody or hold long notes underneath.",
    "谱子上有和弦记号（Ctrl+K）就照着和弦写；没有的话，和弦是从旋律猜的，可能和你想的不一样：把和弦记号改好，撤回，再配一次就照新的写。它写的是一份规矩的草稿，出彩的地方还要自己改。":
        "Chord symbols on the score (Ctrl+K) are followed. Without them the chords are guessed from the melody and may differ from what you have in mind: write the chords you want and harmonize again. The result is a correct but plain draft. The special moments are up to you.",
    "每个声部再加一份简谱 PDF": "Also a PDF in numbered notation for each part",
    "把和弦拆给几个声部": "Split chords across parts",
    "拆好了：最高的音在最上面一行。不对的话按 Ctrl+Z 撤回": "Split: the highest notes are on the top staff. Press Ctrl+Z to undo",
    "请先选中一段和弦": "Select some chords first",
    "一次只能拆一行谱上的和弦，请只选一行": "Only one staff can be split at a time. Select one staff",
    "选中的这一段里没有和弦": "There are no chords in the selection",
    "和弦有 {most} 个音，可是只有 {count} 行人声可以放": "The chords have {most} notes, but there are only {count} vocal staves for them",
    "高八度 8va": "Octave up 8va",
    "低八度 8vb": "Octave down 8vb",
    "八度记号：声音不变，谱子上写低（或写高）一个八度，不用加那么多线。点它可以拖长短，按 Delete 删掉":
        "Octave lines: the sound stays, the notes are written an octave lower (or higher) with fewer ledger lines. Click the line to change its length, or press Delete",
    "用 MIDI 键盘写音": "Enter notes with a MIDI keyboard",
    "不再听 MIDI 键盘": "MIDI keyboard off",
    "这台电脑上用不了 MIDI 键盘": "MIDI keyboards cannot be used on this computer",
    "接上了 {names}：选中一个休止符，弹哪个键就写哪个音，几个键一起按就是和弦": "Connected to {names}. Select a rest and play: each key writes a note, keys held together make a chord",
    "{names} 正被别的软件用着，关掉那个软件再试": "{names} is in use by another program. Close that program and try again",
    "没有找到 MIDI 键盘。插上以后会自动接上": "No MIDI keyboard found. It will connect when you plug it in",
    "MIDI 键盘断开了": "The MIDI keyboard was disconnected",
    "摇摆 Swing": "Swing",
    "轻一点 Light swing": "Light swing",
    "回到平均 Straight": "Straight",
    "第 {number} 小节：{what}": "Bar {number}: {what}",
    "粘贴成两倍长": "Paste at double length",
    "粘贴成一半长": "Paste at half length",
    "先复制一段音，再点要贴的地方": "Copy some notes first, then click where to paste",
    "原来的音也留着（变成两个音的和弦）": "Keep the original notes too (two-note chords)",
    "粘贴英文歌词时自动分音节": "Split English words into syllables when pasting",
    "粘贴英文歌词时，会按音节分开": "Pasted English words are split into syllables",
    "粘贴英文歌词时，一个单词写在一个音上": "Each pasted English word goes on one note",
    "英文单词按音节分开写上了，一个音唱一节。不对的话按 Ctrl+Z 撤回，在“音符”菜单里可以关掉分音节":
        "English words were split into syllables, one for each note. Press Ctrl+Z to undo. Splitting can be turned off in the Notes menu",
    "滑音": "Slide",
    "滑音要从一个音滑到后面一个不一样高的音": "A slide goes from a note to the next note at a different pitch",
    "加一个声部": "Add a part", "加上": "Add", "女中": "Mezzo-soprano",
    "第一行谱左边写名字，后面几行写右边的简称，空着就不写。删掉的声部按 Ctrl+Z 能找回来。": "The first system shows the names, the following ones the short names on the right. Leave them empty for none. Ctrl+Z brings a removed part back.",
    "声部改好了，不对的话按 Ctrl+Z 撤回": "Parts changed. Press Ctrl+Z to undo",
    "至少要留一个声部": "Keep at least one part",
    "弱起和不完全小节…": "Pickup and incomplete bars…",
    "弱起和不完全小节": "Pickup and incomplete bars",
    "没有弱起": "No pickup",
    "完整的一小节": "A full bar",
    "开头的弱起": "Pickup at the start",
    "最后一小节": "Last bar",
    "半拍": "Half a beat",
    "1 拍": "1 beat",
    "{count} 拍": "{count} beats",
    "弱起": "Pickup",
    "拍；没有弱起就写 0。最后一小节会相应少几拍": "beats, 0 for none. The last bar gets shorter to match",
    "弱起要比一小节短，例如 1 或者 0.5 拍": "A pickup is shorter than a bar, for example 1 or 0.5 beats",
    "最后一小节里的音比这个长，放不下。请先删掉几个音，或者在后面加一个小节": "The notes in the last bar don’t fit. Delete some of them first, or add a bar after it",
    "弱起小节里的音比这个长，放不下。请先删掉几个音": "The notes in the pickup don’t fit. Delete some of them first",
    "最后一小节里的音放不进 {beats}，所以留着完整的一小节": "The notes in the last bar don’t fit in {beats}, so it stays a full bar",
    "弱起和最后一小节加起来正好是一小节": "The pickup and the last bar add up to one full bar",
    "第一小节前面空着的拍子会直接去掉；一开头就有音的话，在它前面加一个弱起小节。弱起不算进小节号。": "Empty beats at the start of the first bar are removed. If it starts with notes, a pickup is added before it. The pickup is not counted in the bar numbers.",
    "小节的长短改好了，不对的话按 Ctrl+Z 撤回": "Bar lengths changed. Press Ctrl+Z to undo",
    "{part}，选中第 {first} 到 {last} 小节": "{part}, bars {first} to {last} selected",
    "{part}，选中第 {first} 小节": "{part}, bar {first} selected",
    "{first} 到 {last}": "{first} to {last}",
    "复制了 {count} 个小节，点一下要贴的小节，按 Ctrl+V 粘贴；按 Ctrl+Shift+V 只粘贴歌词": "Copied {count} bars. Click the bar to paste into and press Ctrl+V, or Ctrl+Shift+V for the lyrics only",
    "贴好了，不对的话按 Ctrl+Z 撤回": "Pasted. Press Ctrl+Z to undo",
    "选整个小节：点五线谱上没有音的空白处。按住 Shift 再点别的小节，中间的都选中，也可以跨好几行谱。复制、剪切、粘贴和 Delete 都能用，强弱记号一起走。": "To select a whole bar, click an empty spot on its staff. Shift-click another bar to select everything in between, also across staves. Copy, cut, paste and Delete all work, and dynamics go along.",
    "声部的名字不能空着": "The part needs a name",
    "声部改名为“{name}”，不对的话按 Ctrl+Z 撤回": "Part renamed to “{name}”. Press Ctrl+Z to undo",
    "默认": "Default",
    "中文": "Chinese",
    "英文": "English",
    "谱子上的字体": "Score fonts",
    "谱子上的字体…": "Score fonts…",
    "正在找电脑里的字体……": "Looking for installed fonts…",
    "正在换字体……": "Changing the fonts…",
    "出错了，请把下面的内容发给开发者：": "Something went wrong. Please send this to the developer:",
    "已保存到“{folder}”文件夹": "Saved in the folder “{folder}”",
    "这些歌词不认识，读音是猜的：{words}。唱错了就在歌词后面写上读音，例如 read=red、地=de":
        "Unknown words, pronunciation guessed: {words}. If one is wrong, add the sound after it, as in read=red or 地=de",
    "已停止": "Stopped",
    "没有完成": "Not finished",
    "“{name}”没有打开": "“{name}” was not opened",
    "已经交给 PDF 转谱软件。转好以后，在它的窗口里点一下就能用本软件打开":
        "Handed to the PDF to Score program. When it is done, one click in its window opens the score here",
    "PDF 不能直接打开。请先把它转成 MusicXML，再拖进来": "A PDF cannot be opened directly. Convert it to MusicXML first, then drop it here",
    "找不到这个文件，可能已经移走或者删掉了。": "This file cannot be found. It may have been moved or deleted.",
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
    "下载地址打不开了（{code}）。可能是软件太旧，请看看有没有新版本。": "The download address no longer works ({code}). Please look for a newer version of the app.",
    "存不下来，可能是硬盘满了。腾出一些空间，再点“开始演唱”会接着下载。\n（{reason}）":
        "Could not save the download. The disk may be full. Free some space, then click Sing to continue.\n({reason})",
    "网络断了，或者连不上下载的网站。下好的部分已经留着，网好了再点“开始演唱”会接着下载。\n（{reason}）":
        "The connection was lost, or the download site cannot be reached. What was downloaded is kept: click Sing to continue once you are back online.\n({reason})",
    "硬盘空间不够：装“{name}”要空出 {need} GB，现在只剩 {free} GB。": "Not enough disk space: “{name}” needs {need} GB free, but only {free} GB is left.",
    "下载的文件坏了，已经删掉。请再点一次“开始演唱”重新下载。": "The downloaded file was damaged and has been deleted. Click Sing to download it again.",
    "请在 MuseScore 里选“文件 → 导出 → MusicXML”，再打开导出的文件。":
        "In MuseScore, choose File → Export → MusicXML, then open the exported file.",
    "没有找到 MuseScore。{hint}": "MuseScore was not found. {hint}",
    "自动导出没有成功。{hint}": "The automatic export did not work. {hint}",
    "这个文件打不开。请在打谱软件里导出成 MusicXML，再打开导出的文件。":
        "This file cannot be opened. Export it as MusicXML from your notation program and open that file.",
    "谱子里写了 D.S.，但是没有找到 Segno 记号，所以没有跳回去唱。":
        "The score says D.S., but there is no Segno sign, so it is not sung again from there.",
    "这种 MusicXML 格式不支持，请用 MuseScore 重新导出。":
        "This kind of MusicXML is not supported. Please export it again from MuseScore.",
    "谱子里没有声部。": "The score has no parts.",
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
    "延音线：和后面同样高的音连成一个长音。选中几个音，就把它们连起来": "Tie: join with the next note of the same pitch. With several notes selected, it ties those",
    "歌词": "Lyrics",
    "删除": "Delete",
    "加小节": "Add bar",
    "删掉选中的小节，所有声部一起删": "Delete the selected bar in every part",
    "（快捷键 {shortcut}）": " (shortcut: {shortcut})",
    "复制了 {count} 个音，选好位置按 Ctrl+V 粘贴；按 Ctrl+Shift+V 只粘贴歌词":
        "Copied {count} notes. Select a place and press Ctrl+V to paste, or Ctrl+Shift+V to paste only the lyrics",
    "只粘贴歌词": "Paste lyrics only",
    "写谱子停手一会儿，后台就自己开始唱，唱好一句换上一句；演唱的时候也能播放、能改谱子，还没唱好的地方是简单音色，改过的地方最后会补唱。不想要就在“播放”菜单里关掉。":
        "When you pause while writing, singing starts in the background and each phrase is swapped in when ready. You can play and go on editing while it sings; the rest has a simple sound, and what you changed is sung last. Turn this off in the Play menu.",
    "钢琴的“踏板”打开后画出来的蓝色虚线也能改：点它，拖两头的圆点或者按 Delete，整条踏板就写进谱子，由你接着改。":
        "The blue dashed lines of the automatic pedal can be changed too: click one, drag its dots or press Delete, and the whole pedal is written in the score for you to edit.",
    "按住歌词上下拖，那一行的歌词就一起挪；先按住 Shift 选中几个音，就只挪它们的。字后面加标点：点开就直接打。":
        "Drag a word up or down to move all lyrics of that line; select a few notes with Shift first to move only theirs. To add punctuation, click a word and just type it.",
    "几个声部歌词一样：选中写好的那一段按 Ctrl+C，再选中别的行（可以一次选好几行），按 Ctrl+Shift+V 只粘贴歌词。":
        "Same words in several parts: select the notes that have them, press Ctrl+C, select the other staves (several at once is fine) and press Ctrl+Shift+V to paste only the lyrics.",
    "休止符也一样改长短。按 Shift+S 或者工具栏里带小圆点的音符，加上跳音（断音）。":
        "Rests change length the same way. Shift+S, or the note with a dot under it on the toolbar, adds staccato.",
    "按住 Shift 点到另一行谱，中间几行同一段的音都会选中。按 Ctrl+C 复制、Ctrl+V 粘贴，延音线和连音线一起过去。":
        "Shift-click a note on another staff to select that passage on every staff in between. Ctrl+C copies and Ctrl+V pastes, with ties and slurs.",
    "先选中有歌词的一段音（按住 Shift 点头尾），按 Ctrl+C，再点另一行的第一个音":
        "First select notes with lyrics (hold Shift and click the first and the last), press Ctrl+C, then click the first note on the other staff",
    "给 {count} 个音写上了歌词；还有 {left} 个字，那里没有对应的音，没有写": "Wrote lyrics on {count} notes; {left} more had no note at the same time and were left out",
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
    "间距和字号（字间距、行距）…": "Spacing and Lyric Size…",
    "歌词太挤、几段歌词靠得太近、字太小：“视图”菜单里的“间距和字号”，拖着调，谱子跟着变。":
        "Lyrics too tight, verses too close or letters too small: drag the sliders in View → Spacing and Lyric Size; the score follows.",
    "间距和字号": "Spacing and lyric size",
    "歌词字间距": "Space between words",
    "歌词大小": "Lyric size",
    "多段歌词的行距": "Space between verses",
    "音符疏密": "Note spacing",
    "五线谱之间": "Between staves",
    "一行谱和一行谱之间": "Between systems",
    "拖动以后谱子马上重新排，导出的 PDF 也一样。所有谱子都用这一套。": "The score is laid out again as you drag, and the exported PDF looks the same. Used for all scores.",
    "作词、作曲、编曲这些字": "“Words by”, “Music by”, “Arranged by”",
    "不写": "None",
    "字体": "Fonts",
    "标题的字体": "Title font",
    "作者的字体": "Font of the credits",
    "作者": "Credits",
    "和谱子一样": "same as the score",
    "每一小节都写上小节号": "Number every bar",
    "页边距": "Page margins",
    "标题上下的距离": "Space around the title",
    "力度记号": "Dynamics",
    "唱好了。唱的时候改过的地方，马上在后台补唱": "Done. What you changed meanwhile will now be sung in the background",
    "一直到谱子结尾": "To the end of the score",
    "一直到谱子结尾，后面的也都换掉": "To the end of the score, replacing later ones too",
    "上一小节": "Previous bar",
    "下一小节": "Next bar",
    "写音": "Write",
    "先选长短，再在五线谱上点，点哪里就写在哪里": "Choose a length, then click on the staff to write notes there",
    "怎么写谱": "How to edit",
    "在五线谱上点一下就写一个音，点在原有的音上面或下面就加成和弦。上面换的长短只管下一个音，按 Esc 结束":
        "Click on the staff to write a note; click above or below an existing note to make a chord. The length you pick is for the next note. Esc: finish",
    "请点在五线谱上": "Please click on a staff",
    "休止符：按 A 到 G 写音，按上面的音符改长短": "rest: press A to G to write a note, or click a length above to change it",
    "跳音（断音）：给选中的音加上小圆点，唱得短促分开；再按一次去掉": "Staccato: a dot on the selected notes, sung short and detached; press again to remove it",
    "选中的音的歌词挪好了，按 Ctrl+Z 撤回": "Moved the lyrics of the selected notes. Ctrl+Z undoes it",
    "这一行的歌词一起挪了，按 Ctrl+Z 撤回。只想挪几个字：先按住 Shift 选中那几个音，再拖它们的歌词":
        "Moved all lyrics of this line. Ctrl+Z undoes it. To move only a few words, select their notes with Shift first, then drag one of the words",
    "自动踏板写进谱子里了，每一段都可以改。按 Ctrl+Z 就变回自动的": "The automatic pedal is now written in the score, so every line can be changed. Ctrl+Z makes it automatic again",
    "这是自动踏板。拖两头的圆点或者按 Delete 改这一段，整条踏板就会写进谱子，由你来改":
        "This is the automatic pedal. Drag the dots or press Delete to change this line; the whole pedal is then written in the score for you to edit",
    "写谱子时在后台演唱": "Sing in the background while writing",
    "写谱子停手的时候，后台会接着唱": "Whenever you pause while writing, the singing goes on in the background",
    "写谱子时不在后台唱了，要听就点“开始演唱”": "No more singing in the background. Click “Sing” when you want to hear it",
    "正在后台演唱，可以继续写、继续听": "Singing in the background. You can go on writing and listening",
    "后台唱好了": "Finished singing in the background",
    "下面没有这么多行谱，放不下。请从更上面的一行开始粘贴": "There are not enough staves below. Paste from a higher staff",
    "那里的五线谱上没有第二个声部，放不下": "There is no second voice on that staff to paste into",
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
    "暂停": "Pause",
    "先在工具栏选长短，点“写音”（或者按 N），再到五线谱上点。点哪里就写在哪里，空小节也可以。写完按 Esc。": "Choose a length in the toolbar, click “Write” (or press N), then click on the staff. Notes go where you click, also in empty bars. Press Esc when done.",
    "同一拍要写两个音（和弦）：“写音”开着的时候，在原有的音上面或下面再点一下；或者选中那个音，按 Shift 加音名键，例如 Shift+E。":
        "Two notes on one beat (a chord): with “Write” on, click above or below the existing note, or select the note and press Shift with a letter, e.g. Shift+E.",
    "也可以点一下休止符，再按 C D E F G A B 键，会一个接一个往后写。": "Or click a rest and press the keys C D E F G A B to write one note after another.",
    "点一个音，按上下方向键改高低（加 Ctrl 是一个八度），或者用鼠标上下拖。按 Delete 变成休止符；选中一段再按，零碎的休止符会合成一个。": "Click a note and press the up and down arrows (with Ctrl: an octave), or drag it. Delete turns it into a rest; with a range selected, small rests are joined into one.",
    "要换长短，先点那个音，再点工具栏里的音符，或者按数字键 3 到 7。按 X 让符干朝上或者朝下。":
        "To change the length, click the note, then a note value in the toolbar, or press 3 to 7. X flips the stem up or down.",
    "翻转符干": "Flip stem",
    "翻转符干（朝上或朝下）": "Flip stem (up or down)",
    "直接点歌词就能改。没有歌词的音，双击它，或者选中后按 Ctrl+L。": "Click any lyric to edit it. For a note without lyrics, double-click it, or select it and press Ctrl+L.",
    "写完按空格或右箭头到下一个音，左箭头回到上一个。一个单词分几个音唱，中间按减号，例如 fu-ture。": "Press Space or the right arrow for the next note, the left arrow for the previous one. To split a word over several notes, press the hyphen, as in fu-ture.",
    "一整段歌词可以先复制，再粘贴到第一个音上：一个音一个字地往后放。一个字要唱几个音，后面多写几个减号，例如 啊--。":
        "Copy a whole passage of lyrics and paste it on the first note: it is spread over the notes, one syllable each. Split words with hyphens (fu-ture). "
        "To hold a syllable over more notes, add more hyphens, as in ah--.",
    "粘贴一段歌词，一个音一个字": "Paste lyrics, one syllable per note",
    "先复制一段歌词，再回来粘贴": "Copy some lyrics first, then paste them here",
    "后面没有音符可以写歌词了": "There are no more notes for lyrics",
    "歌词比音符多，还剩 {count} 个字没有地方放": "There are more syllables than notes: {count} left over",
    "给 {count} 个音写上了歌词，不对的话按 Ctrl+Z 撤回": "Wrote lyrics on {count} notes. Press Ctrl+Z to undo",
    "关于、检查新版本…": "About and updates…",
    "关于这个软件": "About",
    "版本 {number}（测试版）": "Version {number} (test version)",
    "可以免费使用，禁止商用。声音来自绮萱、CHiAKi、TIGER 和 FreePats，公开发布作品时请照他们的条款注明。":
        "Free to use, not for commercial use. The voices are Qixuan, CHiAKi, TIGER and FreePats. Credit them as their terms ask when you publish.",
    "软件的网页": "Web page",
    "报告问题": "Report a problem",
    "打开出错记录，报告问题时可以附上": "Open the error log, useful to attach to a report",
    "检查新版本": "Check for updates",
    "正在看有没有新版本……": "Looking for a newer version…",
    "现在连不上网站，过一会儿再试。也可以直接看软件的网页。": "The site cannot be reached right now. Try again later, or look at the web page.",
    "有新版本 {number}。": "Version {number} is available.",
    "去下载": "Download",
    "已经是最新的了。": "This is the latest version.",
    "刚才那一步出了错，已经记下来了。谱子还在，可以接着用；“帮助 → 关于”里能打开记录":
        "Something went wrong with that step. It was logged and your score is still here. Help → About opens the log",
    "都在最上面的“谱子”菜单里。拍号和调号可以选从第几小节换到第几小节。换谱号要先点那一行谱里的音。": "All in the “Score” menu at the top. For time and key signatures you can choose the first and last bar. To change a clef, click a note on that staff first.",
    "空格是播放和暂停，Home 从头播放。从选中的音开始放。选中一段再点循环，就只重复这一段。": "Space plays and pauses, Home plays from the start. Playback begins at the selected note. Select a passage and click loop to repeat just that.",
    "打开谱子…": "Open score…",
    "文件": "File",
    "编辑": "Edit",
    "音符": "Notes",
    "谱子": "Score",
    "先听一份示例": "Try a sample score",
    "点左下角的“开始演唱”，合唱就会唱出来。要改谱子，直接点音符或歌词": "Click Sing at the bottom left to hear the choir. To edit, click a note or a lyric",
    "视图": "View",
    "帮助": "Help",
    "导出音频…": "Export audio…",
    "导出音频…（要先演唱）": "Export audio… (sing first)",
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
    "放回右边栏": "Dock on the right",
    "单独放": "Undock",
    "音量控制单独放": "Mixer in its own window",
    "回到光标": "Back to the playhead",
    "回到光标：翻到播放到的地方": "Back to the playhead: show where playback is",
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
    "节拍器：播放时打拍子，导出的音频里没有": "Metronome: clicks along during playback; never in exported audio",
    "节拍器": "Metronome",
    "点节拍器，播放时会打拍子。“播放”菜单里还可以选“播放以前先数一小节”。这些声音不会进导出的音频。":
        "Click the metronome to hear the beat while playing. The Play menu can also count in one bar first. Neither goes into exported audio.",
    "播放时会打拍子": "The metronome is on",
    "节拍器关了": "The metronome is off",
    "播放以前先数一小节": "Count in one bar before playing",
    "播放以前会先数一小节": "Playback now starts with one bar of count-in",
    "不再数预备拍": "No more count-in",
    "抽出声部，做成分谱…": "Extract parts into a new score…",
    "写好以后，“谱子 → 检查谱子”会找出唱不到的音、没地方换气的长句、漏掉的歌词和长短不对的小节。":
        "When you are done, Score → Check the score finds notes out of range, phrases with no place to breathe, missing lyrics and bars of the wrong length.",
    "“抽出声部，做成分谱”会把勾选的声部单独做成一份新谱子，可以印给一个声部的人看。":
        "“Extract parts into a new score” makes a separate score of the parts you tick, ready to print for one section.",
    "抽出声部": "Extract parts",
    "把哪些声部单独做成一份新谱子？": "Which parts should become a new score?",
    "会在新的标签里打开，可以导出 PDF 印给一个声部看。原来的谱子不变。":
        "It opens in a new tab, ready to export as a PDF for one section. The original score does not change.",
    "做成新谱子": "Make new score",
    "新谱子做好了。按 Ctrl+P 导出 PDF，按 Ctrl+S 保存": "The new score is ready. Ctrl+P exports a PDF, Ctrl+S saves it",
    "放慢练习": "Practice speed",
    "恢复原来的速度": "Back to normal speed",
    "放慢到 {percent}%，音高不变。导出的音频还是原来的速度": "Slowed to {percent}%, same pitch. Exported audio keeps the normal speed",
    "跳到第几小节…": "Go to bar…",
    "跳到小节": "Go to bar",
    "要去第几小节？": "Which bar?",
    "去": "Go",
    "没有第 {number} 小节": "There is no bar {number}",
    "检查谱子（音域、换气、歌词、小节）…": "Check the score (range, breath, lyrics, bars)…",
    "检查谱子": "Check the score",
    "{note} 太高了，一般唱到 {limit}": "{note} is high; this voice usually goes up to {limit}",
    "{note} 太低了，一般唱到 {limit}": "{note} is low; this voice usually goes down to {limit}",
    "休止以后的第一个音没有歌词": "The first note after a rest has no lyric",
    "连着唱 {seconds} 秒没有地方换气，可以加换气记号": "{seconds} seconds of singing without a place to breathe; consider a breath mark",
    "这一小节比拍号长，多了 {beats} 拍": "This bar is {beats} beats longer than its time signature",
    "这一小节比拍号短，少了 {beats} 拍": "This bar is {beats} beats shorter than its time signature",
    "找到 {count} 处可能要看一下的地方，点一下翻到那里：": "{count} places may need a look. Click one to go there:",
    "没有发现问题：音都唱得到，有地方换气，歌词和小节也对得上。": "Nothing found: the notes are singable, there is room to breathe, and lyrics and bars fit.",
    "后面还有 {count} 处没有列出来，改好这些再检查一遍。": "{count} more are not listed. Fix these and check again.",
    "再检查一遍": "Check again",
    "写了音以后，每个声部的声音、音量和人数在这里调。": "Once there are notes, set each part’s voice, volume and number of singers here.",
    "别的软件的谱子（要装有 MuseScore）": "Other scores (needs MuseScore)",
    "{count} 个音太高了，最高到 {note}，一般唱到 {limit}": "{count} notes are high, up to {note}; this voice usually goes up to {limit}",
    "{count} 个音太低了，最低到 {note}，一般唱到 {limit}": "{count} notes are low, down to {note}; this voice usually goes down to {limit}",
    "改成低八度": "Lower an octave",
    "点这里改成低八度": " Click here to lower it an octave.",
    "“{names}”用的是普通高音谱号，好多音高得唱不到。男声一般比这样写的低八度唱。":
        "“{names}” is in a plain treble clef and many notes are too high to sing. Men usually sing such parts an octave lower.",
    "改好了，谱号下面多了一个小 8。不对的话按 Ctrl+Z 撤回": "Done. The clef now has a small 8 below it. Ctrl+Z takes it back",
    "导出 MIDI（全部声部）…": "Export MIDI (all parts)…",
    "导出 MIDI（只有钢琴）…": "Export MIDI (piano only)…",
    "导出 MIDI": "Export MIDI",
    "钢琴": "piano",
    "MIDI 存好了：{name}": "MIDI saved: {name}",
    "导出 MusicXML（给 MuseScore）…": "Export MusicXML (for MuseScore)…",
    "没有存成。": "It was not saved.",
    "找不到“{name}”。它或者它的文件夹可能被移走、改名或删掉了。": "“{name}” was not found. It or its folder may have been moved, renamed or deleted.",
    "“{name}”用不了：可能正被别的软件开着，或者这个文件夹不让写。请关掉那个软件，或者换个文件夹再试。":
        "“{name}” cannot be used: another program may have it open, or this folder does not allow writing. Close that program or choose another folder.",
    "磁盘满了。请删掉一些东西，或者换个地方再试。": "The disk is full. Delete something or choose another place.",
    "这份谱子里有写错的内容，读不了。请用 MuseScore 打开它，重新导出成 MusicXML 再试。\n（{reason}）":
        "This score contains invalid data and cannot be read. Open it in MuseScore, export it as MusicXML again and retry.\n({reason})",
    "这个工程文件打不开，可能已经损坏。": "This project file cannot be opened. It may be damaged.",
    "Ctrl+S 存成工程文件（.choir），谱子、音量、力度和人数都在里面，下次打开接着改。": "Ctrl+S saves a project file (.choir) with the score, volumes, dynamics and singer counts, so you can carry on next time.",
    "要在 MuseScore 里打开，用“文件”菜单里的“导出 MusicXML”；要给 DAW 或者钢琴软件用，选“导出 MIDI”。":
        "To open the score in MuseScore, use “Export MusicXML” in the File menu. For a DAW or piano software, choose “Export MIDI”.",
    # 改谱子
    "请先点选一个音符": "Please select a note first",
    "请先点选一个音符或休止符": "Please select a note or rest first",
    "超出范围了": "That is out of range",
    "这组连音太复杂，暂时不能复制": "This tuplet is too complex to copy",
    "三连音要写在同一个小节里，这里放不下": "A tuplet must stay within one bar; there is no room for it here",
    "会盖住三连音的一部分，暂时不能这样改": "This would cover part of a tuplet, which is not possible yet",
    "这个长短写不出来": "This length cannot be written",
    "这里写不下": "There is no room here",
    "这里的写法太复杂，暂时不能改": "The notation here is too complex to edit for now",
    "后面没有小节了，请先加一个小节": "There are no more bars. Please add one first",
    "下一小节里没有这个声部，写不过去": "The next bar does not have this voice, so the note cannot continue there",
    "页面设置": "Page setup",
    "页面设置（纸张大小、谱子大小）…": "Page setup (paper and staff size)…",
    "纸张": "Paper",
    "自定义": "Custom",
    "宽度": "Width",
    "高度": "Height",
    "毫米": "mm",
    "方向": "Orientation",
    "竖着": "Portrait",
    "横着": "Landscape",
    "谱子大小": "Staff size",
    "改了以后，后面的谱子会马上重新排。导出的 PDF 和看到的一样。": "The score behind this window follows at once. The PDF looks the same as what you see.",
    "导出 PDF": "Export PDF",
    "导出 PDF…": "Export PDF…",
    "正在导出 PDF……": "Exporting the PDF…",
    "五线谱没有排出来": "The score could not be engraved",
    "PDF 没有存成。如果同名的 PDF 正开着，请先关掉它再试。": "The PDF could not be saved. If a PDF with this name is open, close it and try again.",
    "PDF 存好了：{name}，一共 {count} 页": "PDF saved: {name}, {count} pages",
    "一行谱比纸还高，下面会被切掉。请到“谱子 → 页面设置”把谱子改小，或者换大一点的纸":
        "One system is taller than the page and will be cut off. In Score → Page setup, make the staff smaller or choose larger paper",
    "纸张和 PDF": "Paper and PDF",
    "“谱子”菜单里的“页面设置”可以选纸张（A4、A3、Letter 等，也可以自己填）、横着还是竖着、谱子印多大。":
        "Score → Page setup: choose the paper (A4, A3, Letter and so on, or your own size), portrait or landscape, and the staff size.",
    "“导出 PDF”（Ctrl+P）存成可以打印的文件，每一页和窗口里看到的一样。": "Export PDF (Ctrl+P) saves a file you can print. Every page looks as it does in the window.",
    "选音": "Selecting",
    "点一个音，按住 Shift 再点另一个，中间的就都选中了；也可以按住 Shift 再按左右方向键。按住 Ctrl 点，是一个一个加上或者去掉。":
        "Click a note, then Shift-click another: everything in between is selected. Shift with the left and right arrows works too. Ctrl-click adds or removes one note at a time.",
    "选好以后按 S 画连音线（弧线），按 T 把同样高的音连成一个长音，或者点“记号”加别的。只选一个音，就连到下一个音。":
        "Then press S for a slur, T to tie notes of the same pitch into one long note, or click Marks for more. With one note selected, it is joined to the next one.",
    "选中的音里，相邻的都不一样高，连不起来": "None of the selected neighbours have the same pitch, so they cannot be tied",
    "后面没有音，连音线画不过去": "There is no next note to slur to",
    "后面的音不一样高，连不起来": "The next note has a different pitch, so they cannot be tied",
    "休止符上不能写歌词": "Rests cannot have lyrics",
    "只剩一个小节了": "This is the only bar left",
    "这个小节有反复记号，请先用“谱子”菜单里的“反复、结尾和 D.C.…”去掉它，再删小节": "This bar has a repeat sign. Remove it first with “Repeats, endings and D.C.…” in the Score menu",
    "正在忙，等一下或者先点“停止”再改": "Busy right now. Wait a moment, or press Stop before editing",
    "正在后台重唱改过的句子，可以继续改、继续听": "Singing the changed phrases in the background. You can keep editing and listening",
    "改过的句子没有唱好：{reason}": "The changed phrases could not be sung: {reason}",
    "改过的句子还没重唱完，请稍等，或者点“开始演唱”": "The changed phrases are not ready yet. Please wait, or press Sing",
    "改": "edited",
    "为了保护原来的谱子，请换一个文件名。": "Please choose another file name, so that the original score is kept.",
    "谱子已存成“{name}”，可以用 MuseScore 打开": "Saved as “{name}”. MuseScore can open it",
    "删掉这个记号": "Delete this mark",
    "删除选中的音或记号": "Delete selected notes or mark",
    "力度": "Velocity",
    "力度、渐强渐弱和踏板": "Dynamics, hairpins and pedal",
    "力度要填 1 到 127 的数字": "Velocity must be a number from 1 to 127",
    "加上了延长线。这个字要唱到后面没有歌词的音，才看得见线":
        "Extender added. It only shows when the word is held over later notes without lyrics",
    "只改一个音：选中它，在工具栏的“力度”里填 1 到 127，按回车。清空就恢复原样。":
        "For a single note: select it, type 1 to 127 into Velocity in the toolbar and press Enter. Clear the box to undo that.",
    "和窗口一样宽": "Fit to window width",
    "字后面的延长线：在字的末尾加上下划线 _ 就有，删掉 _ 就没有；也可以直接点那条线，按 Delete。":
        "Extender line after a word: type _ at the end of the word to add it, remove the _ to take it away. Or click the line and press Delete.",
    "唱错了读音，就在歌词后面写等号和读音：汉字写拼音，例如 地=de；英文写一个读音一样的词，例如 read=red。谱子上不会显示等号后面的部分。":
        "If a word is sung with the wrong sound, add an equals sign and the right one: a word that sounds the same, as in read=red, "
        "or pinyin for a Chinese character, as in 地=de. The score does not show the part after the equals sign.",
    "强弱，写在选中的第一个音那里": "Dynamics, at the first selected note",
    "拖两头的圆点改长短，按 Delete 去掉": "Drag the dots at both ends to change the length, press Delete to remove",
    "歌词延长线（加上或去掉）": "Lyric extender (add or remove)",
    "渐弱  ＞": "Diminuendo  ＞",
    "渐强  ＜": "Crescendo  ＜",
    "点谱上的 p、f 会变成蓝色，旁边的小窗口里可以换成别的；小窗口能拖开，点 ✕ 关掉。点渐强渐弱或踏板线，两头会出现圆点，拖圆点改长短，按 Delete 删掉。":
        "Click a p or f in the score: it turns blue and a small window lets you change it; drag that window aside or close it with ✕. Click a hairpin or pedal line and drag the dots at its ends to change the length. Delete removes it.",
    "空格或右箭头到下一个音，左箭头回到上一个，减号表示同一个单词的下一个音节，末尾加下划线 _ 画延长线，下箭头写第二段，Esc 取消":
        "Space or right arrow: next note. Left arrow: previous one. Hyphen: next syllable of the same word. _ at the end: extender line. Down arrow: second verse. Esc: cancel",
    "正在写第 {number} 段歌词，反复到第 {number} 遍时唱。空格到下一个音，上箭头回到上一段，Esc 取消":
        "Writing verse {number}, sung on pass {number}. Space: next note. Up arrow: previous verse. Esc: cancel",
    "线，画在选中的一段音下面": "Lines, over the selected notes",
    "自动": "Auto",
    "记号": "Marks",
    "踏板线": "Pedal line",
    "这个记号已经不在了": "This mark is no longer there",
    "这个音没有歌词": "This note has no lyric",
    "这条线太短了": "This line would be too short",
    "选中了力度记号：在面板里换，或者按 Delete 去掉": "Dynamic selected: pick another one, or press Delete to remove it",
    "选中了歌词延长线，按 Delete 去掉": "Extender selected, press Delete to remove it",
    "选中的音弹多重、唱多响：1 到 127，空着就跟着谱上的 p、f 走":
        "How hard the selected notes are played or sung: 1 to 127. Leave empty to follow p and f in the score",
    "选中音，点“记号”，再选 p、f、渐强渐弱或者踏板线。要画在一段音下面，先点第一个音，按住 Shift 点最后一个音。":
        "Select a note, click Marks, then choose p, f, a hairpin or a pedal line. To cover several notes, click the first one and Shift-click the last one.",
    "一直管到下一个写着速度的地方。":
        "It lasts until the next written tempo.",
    "三连音（分成三个，或合回一个）":
        "Triplet (split in three, or join again)",
    "上次软件关掉时，“{name}”有改动没保存。\n要找回来吗？（备份时间 {when}）\n\n选“否”会删掉这份备份。":
        "“{name}” had unsaved changes when the app last closed.\nRestore them? (Backed up {when})\n\nChoosing No deletes this backup.",
    "从第 {number} 小节起是每分钟 {bpm} 拍了，不对的话按 Ctrl+Z 撤回":
        "The tempo is {bpm} from bar {number}. Press Ctrl+Z to undo",
    "分好了。后面几格是休止符，用方向键 → 选中，再按音名键写音":
        "Split. The other two are rests: select them with → and type a note name",
    "力度记号、踏板线、断音、装饰音…":
        "Dynamics, pedal, staccato, ornaments…",
    "去掉这里的速度":
        "Remove this tempo",
    "只能把全音符、二分音符、四分音符这样没有附点的音分成三连音":
        "Only notes without a dot (whole, half, quarter…) can become a triplet",
    "唱法和连音，加在选中的音上；已经有了就去掉":
        "Articulation and slurs for the selected notes; choose again to remove",
    "小节、拍号、调号和速度":
        "Bars, time, key and tempo",
    "小节开始，每分钟":
        ", play",
    "拍（四分音符算一拍）":
        "quarter notes per minute",
    "换速度":
        "Change tempo",
    "换速度…":
        "Change tempo…",
    "反复的段落有第二段歌词：写歌词时按下箭头，就写第二段，再按写第三段，上箭头回到上一段。":
        "Second verse for repeated bars: while writing lyrics press the down arrow for the second verse, again for the third, and the up arrow to go back.",
    "音准": "Tuning",
    "自然": "Natural",
    "更准": "Closer to pitch",
    "这组连音太复杂，暂时不能改长短": "This tuplet is too complex to change note lengths in yet",
    "放不下了：这个音不能超出这一组三连音": "No room: the note cannot go beyond this tuplet",
    "反复": "Repeats",
    "“谱子”菜单里的“反复、结尾和 D.C.…”：先选中一段音，再点要加的记号。播放和演唱都会照着反复、跳转。":
        "Repeats, endings and D.C.… in the Score menu: select some notes, then click the sign to add. Playing and singing follow them.",
    "反复、结尾和 D.C.…": "Repeats, endings and D.C.…",
    "反复和跳转": "Repeats and jumps",
    "反复选中的小节  |: :|": "Repeat bars  |: :|",
    "第一结尾": "1st ending",
    "第二结尾": "2nd ending",
    "先选中一段音，再点。已经有了就去掉": "Select some notes, then click. Click again to remove",
    "D.C.（回到开头）": "D.C. (from the start)",
    "D.S.（回到 Segno）": "D.S. (from Segno)",
    "跳转。跳回去以后，唱到 Fine 就结束，唱到 To Coda 就跳到 Coda": "Jumps. After jumping back, it ends at Fine, or goes on at Coda from To Coda",
    "去掉这几个小节里所有的反复和跳转": "Remove all repeats and jumps in these bars",
    "同时打开几份谱子": "Several scores at once",
    "“文件 → 打开谱子”、最右边的“＋”，或者把一份或几份谱子拖进窗口，都可以再打开。每份一个标签，点标签换过去，点 × 关掉，Ctrl+Tab 换到下一份。":
        "Use File → Open, the + at the far right, or drop one or more scores onto the window. Each gets a tab: click it to switch, × to close, Ctrl+Tab for the next one.",
    "标签上的 • 是有改动没保存。一份谱子在演唱时，可以去看、去改另一份；一份里复制的音可以贴到另一份。":
        "A • on a tab means unsaved changes. While one score is being sung you can look at and edit another. Notes copied in one score can be pasted into another.",
    "让软件自己加踏板线：“音符”菜单里的“自动加踏板”，或者先选中钢琴的一段再点“记号”里的那个。它按和声换踏板，加完可以像自己画的一样改，不满意就撤回。":
        "Let the app add pedal lines: “Add pedal automatically” in the Notes menu, or select part of the piano first and use the one in Marks. It changes the pedal with the harmony. Edit the lines like your own, or undo.",
    "没保存的改动会自动备份。软件意外关掉的话，下次打开会问你要不要找回来。":
        "Unsaved changes are backed up automatically. If the app closes unexpectedly, it offers to restore them next time.",
    "没有写速度，按每分钟 90 拍唱":
        "No tempo written; sung at 90 per minute",
    "第 {number} 小节的速度记号去掉了":
        "Removed the tempo at bar {number}",
    "第 {number} 小节起：每分钟 {bpm} 拍":
        "From bar {number}: {bpm} per minute",
    "给选中的音加 p、f、渐强渐弱、踏板线、连音线、断音、三连音、装饰音……":
        "Add p, f, hairpins, pedal lines, slurs, staccato, triplets, ornaments… to the selected notes",
    "这组连音太复杂，暂时不能合起来":
        "This tuplet is too complex to join",
    "连音线":
        "Slur",
    "连音线、断音、重音、换气、延长记号、三连音和装饰音都在“记号”里。再点一次就去掉；倚音要点它再按 Delete。":
        "Slurs, staccato, accents, breaths, fermatas, triplets and ornaments are under Marks. Choose again to remove; for a grace note, click it and press Delete.",
    "速度要在 20 到 400 之间":
        "The tempo must be between 20 and 400",
    "三连音":
        "Triplet",
    "断音":
        "Staccato",
    "重音":
        "Accent",
    "换气":
        "Breath",
    "延长记号":
        "Fermata",
    "渐慢 rit.":
        "rit.",
    "渐快 accel.":
        "accel.",
    "回原速 a tempo":
        "a tempo",
    "速度变化，从选中的第一个音开始；再点一次就去掉":
        "Tempo changes, from the first selected note; choose again to remove",
    "乐器不唱，用钢琴的声音弹：{names}。要唱就写上歌词":
        "Instruments played with the piano sound, not sung: {names}. Write lyrics to have them sung",
    "“{name}”是打击乐，软件不会弹，只显示在谱子上。":
        "“{name}” is percussion: it is shown in the score but not played.",
    "乐器用 MuseScore 自带的声音弹：{names}":
        "Instruments played with MuseScore's own sounds: {names}",
    "MuseScore 的乐器声音":
        "MuseScore's instruments",
    "琶音（和弦）":
        "Roll chord",
    "琶音要加在和弦上：几个音叠在一起才能分开弹":
        "Only a chord can be rolled: select notes stacked on one stem",
    "短倚音":
        "Grace note",
    "长倚音":
        "Long grace note",
    "颤音":
        "Trill",
    "上波音":
        "Upper mordent",
    "下波音":
        "Lower mordent",
    "回音":
        "Turn",
    "装饰音。倚音加在选中的音前面，点它可以改音高，按 Delete 删掉":
        "Ornaments. Grace notes go before the selected note; click one to change its pitch, Delete removes it",
    "加好了，现在选中的就是倚音：按 ↑ ↓ 改音高，按 → 回到主音":
        "Added. The grace note is selected: ↑ ↓ changes its pitch, → goes to the main note",
    "倚音只能改音高或者删掉，别的请改它后面的主音":
        "A grace note can only change pitch or be deleted; for anything else, use the main note after it",
    "这个倚音后面没有主音":
        "This grace note has no main note after it",
    "音量控制":
        "Mixer",
    "打开或收起右边的音量、静音、独奏、人数和声音":
        "Show or hide volume, mute, solo, number of singers and voices on the right",
    "点“音量控制”（或按 F10），右边会出现每个声部的音量、静音 M、独奏 S、人数和声音。再点一次收起来。":
        "Click Mixer (or press F10) to see the volume, mute M, solo S, number of singers and voice of each part on the right. Click again to hide it.",
    "从头写一份谱子": "Start a new score",
    "“文件”菜单里的“新建谱子”（Ctrl+N）：选好声部、调号、拍号、速度和小节数，得到一份空白的谱子。写到最后会自动加小节。":
        "File → New score (Ctrl+N): pick the parts, key, time signature, tempo and number of bars to get a blank score. Bars are added when you write past the end.",
    "谱子里还没有音，先写几个再唱": "The score has no notes yet. Write some first",
    "还没有写音": "No notes yet",
    "新建谱子": "New score",
    "新建谱子…": "New score…",
    "新谱子": "New score",
    "新谱子建好了。选好长短，按 A 到 G 就能写音；写完按 Ctrl+S 保存":
        "New score ready. Pick a length and press A to G to write notes; press Ctrl+S to save",
    "新建": "Create",
    "声部": "Parts",
    "速度": "Tempo",
    "小节数": "Bars",
    "每分钟多少拍（四分音符算一拍）": "quarter notes per minute",
    "不够的话，写着写着可以再加": "You can add more later",
    "小节数要在 1 到 {most} 之间": "The number of bars must be from 1 to {most}",
    "女高、女低、男高、男低和钢琴": "Soprano, alto, tenor, bass and piano",
    "女高、女低、男高、男低": "Soprano, alto, tenor and bass",
    "女声三部和钢琴": "Three female parts and piano",
    "女声两部和钢琴": "Two female parts and piano",
    "男声四部": "Four male parts",
    "女声独唱和钢琴": "Female solo and piano",
    "男声独唱和钢琴": "Male solo and piano",
    "女高": "Soprano", "女低": "Alto", "男高": "Tenor", "男低": "Bass", "男中": "Baritone",
    "女高 1": "Soprano 1", "女高 2": "Soprano 2", "男高 1": "Tenor 1", "男高 2": "Tenor 2",
    "整首移调（移高或移低）…": "Transpose the whole score…",
    "整首移调": "Transpose",
    "移调": "Transpose",
    "现在是：{what}": "Now: {what}",
    "移完是：{what}": "After: {what}",
    "升高 {count} 个半音（{interval}）": "Up {count} st. ({interval})",
    "降低 {count} 个半音（{interval}）": "Down {count} st. ({interval})",
    "小二度": "minor second",
    "大二度": "major second",
    "小三度": "minor third",
    "大三度": "major third",
    "纯四度": "perfect fourth",
    "增四度": "tritone",
    "纯五度": "perfect fifth",
    "小六度": "minor sixth",
    "大六度": "major sixth",
    "小七度": "minor seventh",
    "大七度": "major seventh",
    "八度": "octave",
    "移完以后，每个声部从最低到最高的音：": "Lowest and highest note of each part afterwards:",
    "整首{how}了，现在是 {what}。不对的话按 Ctrl+Z 撤回": "{how}: the score is now in {what}. Press Ctrl+Z to undo",
    "练唱": "practice",
    "练唱音轨：每个声部一份，自己的声部响，别的轻": "Practice tracks: one per part, that part loud, the others soft",
    "标题": "Title",
    "副标题": "Subtitle",
    "作词": "Lyrics by",
    "作曲": "Composer",
    "编曲": "Arranger",
    "标题和作者": "Title and credits",
    "标题和作者…": "Title and credits…",
    "不要的就空着。作者可以写好几行。": "Leave out what you don't need. Credits can have several lines.",
    "好": "OK",
    "回车": "Enter",
    "后面没有小节了，不用换行": "There is no bar after this one, so no line break is needed",
    "第 {number} 小节从新的一行开始。再按一次回车就取消": "Bar {number} now starts a new line. Press Enter again to undo",
    "第 {number} 小节前面的换行取消了": "Removed the line break before bar {number}",
    "在这个小节后面换行（再点一次取消）": "Line break after this bar (again to remove)",
    "标题、作者和换行": "Title, credits and line breaks",
    "点第一页最上面的标题或作者就能改。还没有的话，用“谱子”菜单里的“标题和作者…”。":
        "Click the title or credits at the top of the first page to change them. If there are none yet, use Title and credits… in the Score menu.",
    "想让某个小节后面换到下一行：点那个小节里的音，再按回车。行尾会出现 ↵。同样再按一次就取消。换到下一页是 Ctrl+回车。":
        "To start a new line after a bar, click a note in that bar and press Enter. A ↵ appears at the end of the line. Do the same again to remove it. Ctrl+Enter starts a new page instead.",
    "打开谱子": "Open score",
    "“{name}”改过的内容还没有保存。要先存成工程文件吗？": "“{name}” has unsaved changes. Save it as a project first?",
    "自动加踏板": "Add pedal automatically",
    "去掉所有踏板线": "Remove all pedal lines",
    "这份谱子里没有钢琴": "There is no piano in this score",
    "这里已经有踏板线了。要全部换成自动的吗？\n\n选“是”会换掉原来的，选“否”只补上没有踏板的地方。": "There are pedal lines here already. Replace them all?\n\nYes replaces them. No only fills the places without pedal.",
    "没有要加的踏板线：已经都有了，或者这里不适合踩踏板": "No pedal lines to add: they are all there, or the music here is better without pedal",
    "加了 {count} 条踏板线，不满意可以拖它的两头，或者按 Ctrl+Z 撤回": "Added {count} pedal lines. Drag their ends to adjust them, or press Ctrl+Z to undo",
    "谱子上没有踏板线": "The score has no pedal lines",
    "踏板线都去掉了，不对的话按 Ctrl+Z 撤回": "Pedal lines removed. Press Ctrl+Z to undo",
    "这里没有钢琴的音": "There are no piano notes here",
    "再打开一份谱子，现在的不会关掉": "Open another score. This one stays open",
    "松开鼠标就打开": "Drop to open",
    "松开鼠标就打开，现在的谱子不会关掉": "Drop to open. The current score stays open",
    "正在忙，等一下再换": "Busy. Wait a moment before switching",
    "这份谱子正在演唱，关掉就会停下来。要关掉吗？": "This score is being sung. Closing it stops the singing. Close it?",
    "上次软件关掉时，这几份谱子有改动没保存：\n\n{names}\n\n要全部找回来吗？选“否”会删掉这些备份。": "These scores had unsaved changes when the app last closed:\n\n{names}\n\nRecover them all? No deletes these backups.",
    "“{name}”正在唱，一次只能唱一份。等它唱完，或者先去那边停下来": "“{name}” is being sung, and only one score can be sung at a time. Wait for it, or stop it there first",
    "“{name}”唱好了": "“{name}” is ready to play",
    "“{name}”没有唱完": "“{name}” was not finished",
    "打开着的谱子": "Open scores",
    "关闭这份谱子": "Close this score",
}
