"""窗口顶端的菜单和“怎么写谱”的说明。不常用的功能都收在这里，工具栏只留最常用的。"""
import tkinter as tk

import customtkinter as ctk

from .i18n import t
from .staffview import SPACES
from .theme import CARD, PAGE, SOFT

HELP = (
    ("写音", (
        "先在工具栏选长短，点“写音”（或者按 N），再到五线谱上点。点哪里就写在哪里，空小节也可以。写完按 Esc。",
        "也可以点一下休止符，再按 C D E F G A B 键，会一个接一个往后写。")),
    ("改音", (
        "点一个音，按上下方向键改高低（加 Ctrl 是一个八度），或者用鼠标上下拖。按 Delete 变成休止符。",
        "要换长短，先点那个音，再点工具栏里的音符，或者按数字键 3 到 7。")),
    ("改歌词", (
        "直接点歌词就能改。没有歌词的音，双击它，或者选中后按 Ctrl+L。",
        "写完按空格到下一个音。一个单词分几个音唱，中间按减号，例如 fu-ture。")),
    ("小节、拍号和调号", ("都在最上面的“音符”菜单里。拍号和调号可以选从第几小节换到第几小节。",)),
    ("保存", (
        "Ctrl+S 存成工程文件（.choir），谱子、音量、力度和人数都在里面，下次打开接着改。",
        "要在 MuseScore 里打开，用“文件”菜单里的“导出 MusicXML”。")),
    ("播放", ("空格是播放和暂停，Home 从头播放。从选中的音开始放。选中一段再点循环，就只重复这一段。",)),
)


def build(app):
    """按现在的界面和语言做菜单。"""
    bar = tk.Menu(app, tearoff=0)

    def menu(title, items, usable=lambda: True):
        """items 是 (文字, 快捷键, 做什么)，None 是分隔线；usable 决定这些功能现在能不能用。"""
        made = tk.Menu(bar, tearoff=0)

        def refresh():
            for i, item in enumerate(items):
                if item and item[2] is not None:
                    made.entryconfigure(i, state="normal" if usable() else "disabled")
        for item in items:
            if item is None:
                made.add_separator()
            elif isinstance(item[2], tk.Menu):
                made.add_cascade(label=item[0], menu=item[2])
            else:
                made.add_command(label=item[0], accelerator=item[1], command=item[2])
        made.configure(postcommand=refresh)
        bar.add_cascade(label=title, menu=made)
        return made

    def choices(names, now, choose):
        made = tk.Menu(bar, tearoff=0)
        made.picked = tk.IntVar(app, now)    # 要留着，不然勾会消失
        for i, name in enumerate(names):
            made.add_radiobutton(label=name, value=i, variable=made.picked, command=lambda i=i: choose(i))
        return made

    idle = lambda: not app.working
    open_items = [(t("打开谱子…"), "Ctrl+O", app.choose_score)]
    if app.score:
        staff = app.staff
        menu(t("文件"), open_items + [
            (t("重新读谱"), "", lambda: app.load_score(app.path)), None,
            (t("保存工程"), "Ctrl+S", app.save_project), (t("工程另存为…"), "", lambda: app.save_project(choose=True)), None,
            (t("导出音频…"), "Ctrl+E", app.export_audio), (t("导出 MusicXML（给 MuseScore）…"), "", app.save_score), None,
            (t("退出"), "", app.leave)], idle)
        editing = lambda: app.view == "staff" and not app.working
        menu(t("编辑"), [
            (t("撤回"), "Ctrl+Z", lambda: app.undo(-1)), (t("重做"), "Ctrl+Y", lambda: app.undo(1)), None,
            (t("剪切"), "Ctrl+X", staff.cut), (t("复制"), "Ctrl+C", staff.copy), (t("粘贴"), "Ctrl+V", staff.paste), None,
            (t("删除选中的音"), "Delete", staff.delete)], editing)
        menu(t("音符"), [
            (t("写音"), "N", staff.toggle_writing), (t("写歌词"), "Ctrl+L", staff.write_words),
            (t("延音线"), "T", staff.tie), None,
            (t("换拍号…"), "", lambda: staff.change_sign("time")), (t("换调号…"), "", lambda: staff.change_sign("key")), None,
            (t("在后面加一个小节"), "", staff.add_measure), (t("删掉这个小节"), "", staff.delete_measure)], editing)
        menu(t("视图"), [
            (t("五线谱"), "", lambda: app.show_view("staff")), (t("音轨"), "", lambda: app.show_view("tracks")), None,
            (t("放大"), "+", lambda: app.zoom(1.5)), (t("缩小"), "-", lambda: app.zoom(1 / 1.5)), None,
            (t("歌词间距"), "", choices([t(name) for name in SPACES], app.space_choice, app.choose_space))])
        menu(t("播放"), [
            (t("播放或暂停"), t("空格"), app.toggle), (t("从头播放"), "Home", app.play_from_start), None,
            (t("上一小节"), "", lambda: app.skip_bar(-1)), (t("下一小节"), "", lambda: app.skip_bar(1)),
            (t("循环选中的一段"), "", app.toggle_loop)], idle)
    else:
        menu(t("文件"), open_items + [None, (t("退出"), "", app.leave)], idle)
    menu(t("帮助"), [(t("怎么写谱"), "F1", app.show_help)])
    return bar


def show_help(app):
    """“怎么写谱”的窗口。可以一直开着，边看边写。"""
    box = ctk.CTkToplevel(app, fg_color=PAGE)
    box.title(t("怎么写谱"))
    box.transient(app)
    box.resizable(False, False)
    box.geometry(f"+{app.winfo_rootx() + 120}+{app.winfo_rooty() + 40}")
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=24, pady=20)
    for title, lines in HELP:
        card = ctk.CTkFrame(page, fg_color=CARD, corner_radius=10)
        card.pack(fill="x", pady=5)
        app._label(card, t(title), 14, True).pack(anchor="w", padx=16, pady=(10, 2))
        for i, words in enumerate(lines):
            app._label(card, t(words), color=SOFT, wraplength=500, justify="left").pack(
                anchor="w", padx=16, pady=(0, 10 if i + 1 == len(lines) else 4))
    app._button(page, t("知道了"), box.destroy, main=True, width=120).pack(anchor="e", pady=(12, 0))
    box.bind("<Escape>", lambda e: box.destroy())
    box.after(150, box.focus_set)
    return box
