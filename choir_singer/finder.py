"""找功能：功能多了，记不住在哪个菜单里，打几个字就找得到，回车就用。中文和英文都行。"""
import re

import customtkinter as ctk

from . import menus, settings
from .i18n import ENGLISH, t
from .popup import Dialog
from .theme import ACCENT, CARD, EDGE, INK, ON_ACCENT, SOFT

SHOWN = 9                                    # 一次列出几个
# 在“记号”面板里的，菜单里看不到
PANEL = ("渐强  ＜", "渐弱  ＞", "加踏板线", "高八度 8va", "低八度 8vb", "渐慢 rit.", "渐快 accel.", "回原速 a tempo", "摇摆 Swing", "一个人唱 Solo", "大家一起唱 Tutti", "断音", "重音", "换气", "延长记号", "琶音（和弦）", "滑音", "念白 ×",
         "短倚音", "长倚音", "颤音", "上波音", "下波音", "回音")
# 还没打字的时候列这些：最近找过的在前，后面是常用又藏得比较深的
OFTEN = ("跟唱练习…", "整首移调…", "自动排版", "检查谱子…", "查找和替换歌词…", "自动加踏板", "抽出声部，做成分谱…", "标题和作者…", "新手引导")
# 别的叫法
ALSO = {"复制成图片": "截图 剪贴板 screenshot image capture picture",
        "念白 ×": "说话 朗诵 speak spoken rap x notehead",
        "一个人唱 Solo": "独唱 领唱", "大家一起唱 Tutti": "合唱 齐唱 all",
        "符尾连起来或断开": "beam join break 符杠", "提醒升降号": "courtesy cautionary accidental 还原",
        "只看几个声部…": "隐藏声部 藏起来 hide instruments parts visible","唱名（do re mi）": "solfege solfa 视唱 首调 movable",
        "收起空着的谱表": "隐藏谱面 空行 hide empty staves", "自动猜空着的歌词": "补歌词 缺歌词 guess missing lyrics borrow",
        "改读音…": "发音 念错 唱错 字母 pronunciation sound spell",
        "滑音": "glissando gliss portamento", "断音": "staccato", "重音": "accent", "延长记号": "fermata", "渐强  ＜": "crescendo hairpin", "渐弱  ＞": "diminuendo decrescendo hairpin",
        "颤音": "trill", "琶音（和弦）": "arpeggio",
        "整首移调…": "transpose 升调 降调 变调", "人数怎么分…": "divisi", "抽出声部，做成分谱…": "extract part 分谱", "移高或移低…": "transpose 八度 octave",
        "音频": "wav mp3 flac 保存音频 混音 音轨", "MIDI（全部声部）": "DAW 编曲软件", "MusicXML": "打谱软件 finale sibelius dorico", "打印…": "print pdf 打印机", "五线谱图片": "png 图片 picture", "简谱图片": "png jianpu", "简谱 PDF": "jianpu", "练习网页": "html 浏览器 web 打分", "放大": "zoom", "缩小": "zoom", "自动配和声…": "satb harmonize 女高 女低 和声", "自动写钢琴伴奏…": "piano accompaniment 伴奏 编配", "粘贴歌词": "lyrics paste 复制 文字", "加一行钢琴缩谱": "reduction",
        "反复、结尾和 D.C.…": "repeat volta coda segno 房子", "三连音": "tuplet triplet 连音", "跟唱练习…": "practice 练习 karaoke 录音 mic sing along score 音准",
        "外观": "dark 深色 黑色 theme", "弱起和不完全小节…": "pickup anacrusis", "插入几个小节…": "insert bar measure", "在后面加一个小节": "add bar measure", "声部…": "part instrument staff 乐器"}


def _plain(words):
    return re.sub(r"[\s…（）()，,、.：:“”\"/]+", "", words.casefold())


def everything(app):
    """[(在哪里, 叫什么, 快捷键, 做什么或者 None, 用来找的字)]。"""
    found, names = [], {english: chinese for chinese, english in ENGLISH.items()}
    other = lambda words: f"{words} {ENGLISH.get(words, '')} {names.get(words, '')} {ALSO.get(words, '') or ALSO.get(names.get(words), '')}"
    def look(items, places):
        """places 是在哪几层里：菜单、子菜单、小标题。"""
        group = ()
        for item in items:
            if isinstance(item, str):
                group = item,
            elif item is None:
                group = ()
            elif isinstance(item[2], list):
                look(item[2], (*places, item[0]))
            elif item[0]:
                words, where = item[0].removeprefix("✓"), (*places, *group)
                found.append((" · ".join(where), words, item[1], item[2], _plain(" ".join(map(other, (words, *where[1:], *item[3:]))))))
    for title, items in menus._contents(app):
        look(items, (title,))
    if app.score:
        for group, items in menus.exports(app):
            for words, about, key, action, *_ in items:
                found.append((f"{t('导出')} · {group}", words, key, action, _plain(other(words)) + _plain(other(group)) + _plain(other(about)) + _plain(other("导出"))))
        ready = app.view == "staff" and not app.blocked
        for words in PANEL:
            found.append((t("记号"), t(words), "", (lambda words=words: app.staff.show_marks(t(words))) if ready else None, _plain(other(words))))
    return found


def search(items, words):
    """最像的在前：名字开头就是的，名字里有的，别的叫法里有的；几个词都要对得上。"""
    wanted = [_plain(x) for x in words.split() if _plain(x)]
    if not wanted:
        return []
    ranked = []
    for i, item in enumerate(items):
        name = _plain(item[1])
        if all(x in item[4] for x in wanted):
            ranked.append((0 if name.startswith(wanted[0]) else 1 if all(x in name for x in wanted) else 2, item[3] is None, i))
    return [items[i] for _, _, i in sorted(ranked)]


def offered(items):
    """还没打字的时候列哪几个：最近找过的，再加上常用的；现在不能用的不列。"""
    recent = [x for x in settings.get("found") or [] if isinstance(x, str)] if isinstance(settings.get("found"), list) else []
    by_name = {}
    for item in items:
        if item[3] is not None:
            by_name.setdefault(item[1], item)
    return [by_name[x] for x in dict.fromkeys([*recent, *map(t, OFTEN)]) if x in by_name][:SHOWN]


def used(words):
    """记住用过哪几个，下次打开先列出来。"""
    old = settings.get("found")
    settings.put("found", [words, *(x for x in (old if isinstance(old, list) else []) if x != words)][:4])


def show(app):
    """找功能的窗口。返回这个窗口。"""
    box = Dialog(app)
    box.title(t("找功能"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + max((app.winfo_width() - round(520 * app._get_window_scaling())) // 2, 20)}+{app.winfo_rooty() + 80}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=18, pady=16)
    typed = ctk.StringVar(box)
    field = ctk.CTkEntry(page, textvariable=typed, width=480, height=38, corner_radius=8, border_width=1, font=app._font(14), fg_color=CARD, border_color=EDGE, text_color=INK)
    field.pack()
    said = app._label(page, t("打几个字，例如：移调、踏板、breath"), 12, color=SOFT)
    said.pack(anchor="w", pady=(8, 4))
    rows, items, state = [], everything(app), {"found": [], "at": 0}
    for k in range(SHOWN):
        row = ctk.CTkFrame(page, width=480, height=34, corner_radius=6, fg_color="transparent")
        row.pack_propagate(False)
        name, place = app._label(row, "", 13), app._label(row, "", 12, color=SOFT)
        name.pack(side="left", padx=(10, 6))
        place.pack(side="right", padx=10)
        for w in (row, name, place):
            w.bind("<Button-1>", lambda e, k=k: use(k))
            w.bind("<Enter>", lambda e, k=k: point(k))
        row.pack(pady=1)
        rows.append((row, name, place))

    def paint():
        for k, (row, name, place) in enumerate(rows):
            item = state["found"][k] if k < len(state["found"]) else None
            on = item is not None and k == state["at"]
            row.configure(fg_color=ACCENT if on else "transparent")
            name.configure(text=item[1] if item else "", text_color=(ON_ACCENT if on else SOFT if item[3] is None else INK) if item else INK)
            place.configure(text="   ".join(x for x in (item[2], item[0]) if x) if item else "", text_color=ON_ACCENT if on else SOFT)

    def look(*_):
        some = field.get().strip()
        state.update(found=(search(items, some) if some else offered(items))[:SHOWN], at=0)
        said.configure(text=t("没有找到，换个说法试试") if some and not state["found"] else t("打几个字，例如：移调、踏板、breath") if not some else
                       t("回车就用，上下方向键换一个。灰色的现在不能用"))
        paint()

    def point(k):
        if k < len(state["found"]) and k != state["at"]:
            state["at"] = k
            paint()

    def move(step):
        if state["found"]:
            state["at"] = (state["at"] + step) % len(state["found"])
            paint()
        return "break"

    def use(k=None):
        k = state["at"] if k is None else k
        if k >= len(state["found"]):
            return
        action = state["found"][k][3]
        if action is None:
            said.configure(text=t("这个现在不能用：可能要先打开谱子、切到五线谱，或者等演唱完"))
            return
        used(state["found"][k][1])
        box.destroy()
        app.focus_force()
        app.after(60, action)

    look()
    typed.trace_add("write", look)           # 看字变没变，不看按键：用输入法打中文时，按键和字对不上
    field.bind("<Up>", lambda e: move(-1))
    field.bind("<Down>", lambda e: move(1))
    field.bind("<Return>", lambda e: use())
    box.bind("<Escape>", lambda e: box.destroy())
    box.after(150, lambda: field.winfo_exists() and field.focus_set())
    return box
