"""窗口顶端的菜单和“怎么写谱”的说明。不常用的功能都收在这里，工具栏只留最常用的。"""
import math
import tkinter as tk
import tkinter.font as tkfont

import customtkinter as ctk

from . import about, compare, guess, guide, i18n, settings, showing, spacing
from .i18n import t
from .popup import Dialog, Popup, close
from .headers import has_pedal
from .system import MAC, turned
from .tabs import titles
from .theme import CARD, EDGE, FONT, INK, LOOKS, PAGE, QUIET, QUIET_PRESSED, SOFT, fold, on_recolor, shade

HELP = (
    ("写音", (
        "先在工具栏选长短，点“写音”（或者按 N），再到五线谱上点。点哪里就写在哪里，空小节也可以。写完按 Esc。",
        "同一拍要写两个音（和弦）：“写音”开着的时候，在原有的音上面或下面再点一下；或者选中那个音，按 Shift 加音名键，例如 Shift+E。",
        "一行谱上写两个声部、各有各的节奏：“写音”开着的时候按 V（或者点旁边的“声部 1”），写下去的就是第二个声部，符干朝下。没在写音时，选中几个音再按 V，就把它们换到另一个声部，和弦里只选下面那个音就能把它分出来。",
        "也可以点一下休止符，再按 C D E F G A B 键，会一个接一个往后写。")),
    ("从头写一份谱子", (
        "“文件”菜单里的“新建谱子”（Ctrl+N）：选好声部、调号、拍号、速度和小节数，得到一份空白的谱子。写到最后会自动加小节。",
        "“打开谱子”也能打开 MIDI 文件：声部、小节、长短和歌词会自动写成谱子。照着节拍器弹的最准，打开以后再检查一下长短。",
        "几个声部写在同一行的谱子（SA 一行、TB 一行）直接就能唱：高的音给 S，低的给 A，只有一个音时两边都唱，写着休止符的那一边不唱。谱子里另外有 Soprano、Alto 几行的，换到 SA 那一行时还是同样的人接着唱，人数和声音不用另外调。认的是声部的名字，例如 SA、S/A、TB、Tenor 1/2。")),
    ("选音", (
        "点一个音，按住 Shift 再点另一个，中间的就都选中了；也可以按住 Shift 再按左右方向键。按住 Ctrl 点，是一个一个加上或者去掉。",
        "按住 Shift 点到另一行谱，中间几行同一段的音都会选中。按 Ctrl+C 复制、Ctrl+V 粘贴，延音线和连音线一起过去。",
        "选整个小节：点五线谱上没有音的空白处。按住 Shift 再点别的小节，中间的都选中，也可以跨好几行谱。复制、剪切、粘贴和 Delete 都能用，强弱记号一起走。",
        "选好以后按 S 画连音线（弧线），按 T 把同样高的音连成一个长音，或者点“记号”加别的。只选一个音，就连到下一个音。")),
    ("改音", (
        "点一个音，按上下方向键改高低（加 Ctrl 是一个八度），或者用鼠标上下拖。按 Delete 变成休止符；选中一段再按，零碎的休止符会合成一个。",
        "要换长短，先点那个音，再点工具栏里的音符，或者按数字键 3 到 7。一个一个往后写的时候，按 0 是休止符，按 T 把刚写的音接着延长。按 X 让符干朝上或者朝下。",
        "休止符也一样改长短。按 Shift+S 或者工具栏里带小圆点的音符，加上跳音（断音）。",
        "要移一个音程，用“音符 → 移高或移低”。按 J 换写法，例如 C♯ 变成 D♭，音高不变。按 R 把选中的一段在后面再写一遍，选着整个小节也行。",
        "五连音、六连音这些：点“记号”，在“连音”那一行选平分成几个。",
        "连音线、断音、重音、换气、延长记号、三连音和装饰音都在“记号”里。再点一次就去掉；倚音要点它再按 Delete。",
        "连音线和延音线也能用鼠标挪：点一下线，拖中间整条动，拖两头的点只动一头，拖弧顶的点改弯度。按 X 翻到另一边，双击放回自动的位置，按 Delete 删掉。",
        "写好以后，“工具 → 检查谱子”会找出唱不到的音、没地方换气的长句、漏掉的歌词和长短不对的小节。")),
    ("改歌词", (
        "双击歌词就能改，点一下是选中。没有歌词的音，双击它，或者选中后按 Ctrl+L。",
        "按住歌词上下拖，那一行的歌词就一起挪；先按住 Shift 选中几个音，就只挪它们的。字后面加标点：双击以后直接打。",
        "几个声部歌词一样：选中写好的那一段按 Ctrl+C，再选中别的行（可以一次选好几行），按 Ctrl+Shift+V 只粘贴歌词。",
        "没写歌词的音，软件会猜：别的声部在唱 doo 就跟着唱 doo，节奏一样的声部写着词就借过来。猜的字是斜的小字，只是唱，不改谱子。写上歌词就用你写的；全部不要，点“歌词 → 自动猜空着的歌词”；想留下来改，点“把猜的歌词写进谱子”。",
        "写完按空格或右箭头到下一个音，左箭头回到上一个。一个单词分几个音唱，中间按减号，例如 fu-ture。",
        "一整段歌词可以先在别处复制，再点第一个音，按 Ctrl+V：一个音一个字地往后放。一个字要唱几个音，后面多写几个减号，例如 啊--。",
        "反复的段落有第二段歌词：写歌词时按下箭头，就写第二段，再按写第三段，上箭头回到上一段。",
        "找一句歌词：按 Ctrl+F。一个词分成几个音唱也找得到，字数一样的话可以把每一处都换掉。",
        "字后面的延长线：在字的末尾加上下划线 _ 就有，删掉 _ 就没有；也可以直接点那条线，按 Delete。",
        "想知道一个字怎么读：“视图 → 谱子上多显示 → 歌词怎么读”，汉字下面写拼音，英文和拉丁文写国际音标，导出的 PDF 里也有。",
        "唱错了读音，在那个音上点右键，选“改读音…”；也可以直接在歌词后面写等号和读音：汉字写拼音，例如 地=de；英文写一个读音一样的词，例如 read=red。谱子上不会显示等号后面的部分。")),
    ("力度、渐强渐弱和踏板", (
        "选中音，点“记号”，再选 p、f、渐强渐弱或者踏板线。要画在一段音下面，先点第一个音，按住 Shift 点最后一个音。",
        "点谱上的 p、f 会变成蓝色，旁边的小窗口里可以换成别的；小窗口能拖开，点 ✕ 关掉。渐强渐弱和踏板线左右拖就能改长短，按 Delete 删掉。",
        "让软件自己加踏板线：“工具 → 踏板 → 自动加踏板”，或者先选中钢琴的一段再点“记号”里的那个。它按和声换踏板，加完可以像自己画的一样改，不满意就撤回。",
        "改踏板最快的办法：选中一段音按 P，这一段就踩一个踏板；踏板线左右拖改长短，挨着的那条跟着走，也可以点它再按 Shift+←→。“踏板”打开后画出来的蓝色虚线一样能改，改了整条踏板就写进谱子。",
        "想把自动踏板直接变成真正的踏板线，右键点蓝色虚线，选“把自动踏板写进谱子”；“工具 → 踏板”里也有。",
        "只改一个音：选中它，在工具栏的“力度”里填 1 到 127，按回车。清空就恢复原样。")),
    ("小节、拍号、调号和速度", ("都在最上面的“谱子”菜单里。拍号和调号可以选从第几小节换到第几小节。换谱号要先点那一行谱里的音。",)),
    ("和弦记号", (
        "点一个音，按 Ctrl+K，写上 C、F#m7、Bbmaj7、G/B 这样的和弦，它就写在谱子上面。双击写好的和弦可以改，空着就是去掉。",
        "“工具 → 和弦 → 听着谱子自动写和弦”会把整份谱子的和弦都标出来，有不对的双击就能改。",)),
    ("声部", (
        "SA、TB 另外写在一行的谱子，每一行里整条都空着的谱表会自己收起来，“视图 → 收起空着的谱表”可以开关。要整首都收起一个声部，在它的音上点右键；要再打开，点“视图 → 只看几个声部”。",
        "双击谱子左边的名字就能改名。“谱子 → 声部”里还可以加一个声部、删掉一个、按箭头换先后。",)),
    ("排练记号", ("谱子上带方框的 A、B、C1：双击改字，点一下再按 Delete 去掉；要加新的，先点那个小节里的音，再用“谱子 → 排练记号”，或者按 Ctrl+M。",)),
    ("反复", ("“谱子”菜单里的“反复、结尾和 D.C.…”：先选中一段音，再点要加的记号。播放和演唱都会照着反复、跳转。",)),
    ("标题、作者和换行", (
        "谱子上的字（标题、作者、左边的声部名字、dolce 这样的文字、和弦、排练记号）都是双击就在原地改，回车确定，Esc 不改。点一下只是选中，点右键有别的选择，例如标题的字体。",
        "还没有标题的话，用“谱子”菜单里的“标题和作者…”。",
        "想让某个小节后面换到下一行：点那个小节里的音，再按回车。行尾会出现 ↵。同样再按一次就取消。换到下一页是 Ctrl+回车。",
        "歌词太挤、几段歌词靠得太近、字太小：“谱子 → 间距和字号”，拖着调，谱子跟着变。")),
    ("同时打开几份谱子", (
        "“文件 → 打开谱子”、最右边的“＋”，或者把一份或几份谱子拖进窗口，都可以再打开。每份一个标签，点标签换过去，点 × 关掉，Ctrl+Tab 换到下一份。",
        "标签上的 • 是有改动没保存。一份谱子在演唱时，可以去看、去改另一份；一份里复制的音可以贴到另一份。")),
    ("纸张和 PDF", (
        "“谱子”菜单里的“页面设置”可以选纸张（A4、A3、Letter 等，也可以自己填）、横着还是竖着、谱子印多大。",
        "“导出 → 五线谱 PDF”（Ctrl+P）存成可以打印的文件，每一页和窗口里看到的一样。",
        "“导出 → 五线谱图片”是一页一张图片，可以直接发到聊天里。",
        "“工具 → 加一行钢琴缩谱”把合唱的所有声部并成两行钢琴谱，加在最下面，给排练弹琴的人看。改了合唱以后再点一次，就重新写一遍。",
        "“抽出声部，做成分谱”会把勾选的声部单独做成一份新谱子，可以印给一个声部的人看。")),
    ("保存", (
        "Ctrl+S 存成工程文件（.choir），谱子、音量、力度和人数都在里面，下次打开接着改。",
        "没保存的改动会自动备份。软件意外关掉的话，下次打开会问你要不要找回来。",
        "要在 MuseScore、Sibelius、Dorico 这些打谱软件里打开，选“导出 → MusicXML”；要给 DAW 或者钢琴软件用，选“导出 → MIDI”。")),
    ("底栏", ("“视图”菜单里可以藏起整个底栏（或按 F9），“窗口布局”里可以只藏效果那一行或者最底下的说明文字，谱子就能看见更多。藏起来以后，演唱在“播放”菜单里，空格照样是播放和暂停。",)),
    ("自动配和声", (
        "“工具 → 自动配和声”：先在一个声部里写好旋律，哪个声部都行，就会写出另外三个。可以和旋律一起唱歌词，也可以唱长音铺在下面。",
        "谱子上有和弦记号（Ctrl+K）就照着和弦写；没有的话，和弦是从旋律猜的，可能和你想的不一样：把和弦记号改好，撤回，再配一次就照新的写。它写的是一份规矩的草稿，出彩的地方还要自己改。",
        "“工具 → 自动写钢琴伴奏”照着和弦在空着的钢琴谱上写，有四种弹法。写了东西的小节不会动。",)),
    ("跟唱练习", (
        "点工具栏右边的“跟唱练习”，选“我是男低音”：自己的声部在谱子上垫一条浅蓝色，别的声部变淡。播放时可以突出自己的声部，只听自己的，或者不放自己的，自己来唱。",
        "“导出 → 练习包”：每个声部一个 MP3 和一个 PDF，自己的声部突出，一次全部存好，可以直接发给合唱团。",
        "“导出 → 练习网页”：一个文件发给团员，不用装软件，用浏览器打开就能选自己的声部，放慢，循环几小节，调每个声部的音量。",
        "“导出 → 练习视频”：谱子跟着歌声往下走，存成 MP4，可以是完整的合唱，也可以突出一个声部。",
        "同一个小窗口里可以放慢（音高不变）、循环选中的几小节、开始前给起音（从低到高，选了自己的声部就只给自己的）、打节拍、横着翻页。这些都不改谱子，也不进导出的音频。",
        "想知道自己唱得准不准，也在这个窗口里：戴上耳机，选自己的声部，点“开始跟唱”，跟着别的声部唱。要唱的音一格一格走过来，自己唱的画成一条线。谱子上绿点是准，▲ 是偏高，▼ 是偏低，叉是唱成了别的音，空心的圈是没唱到。停下来就有分数，还会列出最该练的几小节。声音只用来听音高，不录下来，也不上传。",)),
    ("翻页", (
        "“视图 → 横着一页一页翻”（F8）：纸从左往右摆，一次看见整页，窗口够宽就并排放两页。播放到下一页会自己翻过去；自己翻用 PageUp、PageDown 或滚轮。再选一次就回到从上往下。",
        "左上角选“简谱”，人声就排成简谱（钢琴不写）。小调从 6 开始；男声照合唱谱的习惯写高八度。点一个音就从那里开始放，按住 Ctrl 滚轮放大。改谱子在五线谱上改，简谱会跟着变。“导出 → 简谱 PDF”或“简谱图片”可以存下来。",)),
    ("音量", ("点“音量控制”（或按 F10），右边会出现每个声部的音量、静音 M、独奏 S、人数和声音。再点一次收起来。",)),
    ("播放", ("空格是播放和暂停，Home 从头播放。从选中的音开始放。选中一段再点循环，就只重复这一段。",
            "写谱子停手一会儿，后台就自己开始唱，唱好一句换上一句；演唱的时候也能播放、能改谱子，还没唱好的地方是简单音色，改过的地方最后会补唱。不想要就在“播放”菜单里关掉。",
            "点节拍器，播放时会打拍子。“播放 → 开始前提示”里还可以选先数一小节。这些声音不会进导出的音频。")),
)


def exports(app):
    """所有能导出的东西，分好类：[(类别, [(名字, 说一句, 快捷键, 做什么；现在不行是 None, 图标, 是不是最常用的)])]。右下角的“导出”和“找功能”用的是同一份。"""
    ready, idle, numbered = any(row.recipe for row in app.rows), not app.working, app.view == "numbers"
    score = [
        (t("五线谱 PDF"), t("打印、发给别人"), "Ctrl+P", app.export_pdf if idle else None, "page", not numbered),
        (t("五线谱图片"), t("PNG，一页一张"), "", app.export_png if idle else None, "picture", False),
        (t("打印"), t("五线谱"), "", app.print_score if idle else None, "print", False)]
    numbers = [
        (t("简谱 PDF"), t("打印、发给别人"), "", app.export_numbers if idle else None, "numbers", numbered),
        (t("简谱图片"), t("PNG，一页一张"), "", (lambda: app.export_numbers(True)) if idle else None, "picture", False)]
    practice = t("给团员练唱"), [
        (t("练习网页"), t("用浏览器打开就能练"), "", app.export_web if idle else None, "web", True),
        (t("练习包"), t("每个声部的 MP3 和 PDF"), "", app.export_pack if idle else None, "pack", False),
        (t("练习视频"), t("MP4，谱子跟着声音走"), "", app.export_video if idle else None, "video", False)]
    sound = t("音频文件"), [
        (t("音频"), t("MP3 或 WAV") if ready else t("要先演唱"), "Ctrl+E", app.export_audio if ready and idle else None, "sound", True)]
    others = t("给别的软件"), [
        ("MusicXML", t("MuseScore 等打谱软件"), "", app.save_score, "file", False),
        (t("MIDI（全部声部）"), t("DAW、钢琴软件"), "", app.export_midi, "keys", False),
        *([(t("MIDI（只有钢琴）"), t("只有伴奏"), "", lambda: app.export_midi(True), "keys", False)] if any(line.piano for line in app.score.lines) else [])]
    pages = [(t("简谱"), numbers), (t("五线谱"), score)] if numbered else [(t("五线谱"), score), (t("简谱"), numbers)]       # 正在看简谱：简谱在最前面
    return [(name, [(*x[:3], None if app.blocked else x[3], *x[4:]) for x in items]) for name, items in pages + [practice, sound, others]]


def _only(usable, items):
    """usable 不对的时候，这些都点不了，子菜单里面的也是。"""
    return items if usable else [(x[0], x[1], _only(False, x[2]) if isinstance(x[2], list) else None, *x[3:]) if isinstance(x, tuple) else x for x in items]


def _contents(app):
    """按现在的界面和语言列出菜单：[(标题, 各项)]，每项是 (文字, 快捷键, 做什么[, 停上去才出来的说明])。做什么是一列，就是子菜单。

    第一层只放常用的，名字要短；说明写在第四样里。"""
    idle, free, staff = not app.working, not app.blocked, app.staff if app.score else None       # free：演唱的时候也可以做
    editing = free and app.score and app.view == "staff"
    only = _only
    tick = lambda on, words: ("✓" if on else "") + words
    files = [(t("新建谱子…"), "Ctrl+N", app.new_score if idle else None), (t("打开谱子…"), "Ctrl+O", app.open_page)]
    names = titles(app.works)
    opened = [None, t("打开着的谱子"), *((tick(work is app.work, name), "", lambda work=work: app.switch_to(work)) for work, name in zip(app.works, names))
              ] if len(app.works) > 1 else []
    if not app.score:
        found = [(t("文件"), files + opened + [None, (t("退出"), "", app.leave)])]
    else:
        marks_of = lambda *looks: [(tick(on, t(words)), "", action, *tip) for on, words, action, *tip in looks]
        pedals = [row for row in app.rows if has_pedal(row.line)]
        several = len(app.document.parts) > 1
        found = [
            (t("文件"), files + [(t("关闭这份谱子"), "Ctrl+W", app.close_work)] + only(free, [
                (t("重新读谱"), "", app.reload if idle else None), None,
                (t("保存工程"), "Ctrl+S", app.save_project), (t("工程另存为…"), "", lambda: app.save_project(choose=True)), None,
                (t("导出…"), "", app.show_exports), (t("打印…"), "", app.print_score if idle else None)]) + opened + [
                None, (t("退出"), "", app.leave)]),
            (t("编辑"), only(editing, [
                (t("撤回"), "Ctrl+Z", lambda: app.undo(-1)), (t("重做"), "Ctrl+Y", lambda: app.undo(1)), None,
                (t("剪切"), "Ctrl+X", staff.cut), (t("复制"), "Ctrl+C", staff.copy), (t("粘贴"), "Ctrl+V", staff.paste),
                (t("选择性粘贴"), "", [(t("只粘贴歌词"), "Ctrl+Shift+V", staff.paste_lyrics), (t("粘贴成两倍长"), "", lambda: staff.paste_scaled(2)),
                                  (t("粘贴成一半长"), "", lambda: staff.paste_scaled(.5))]),
                (t("在后面再写一遍"), "R", staff.repeat), (t("删除"), "Delete", staff.delete), None,
                (t("全选"), "Ctrl+A", staff.select_all), (t("复制成图片"), "", staff.copy_picture, t("把选中的小节变成图片，到聊天里直接粘贴"))]) + [
                    (t("跳到第几小节…"), "Ctrl+G", app.go_to_bar)]),
            (t("音符"), only(editing, [
                (t("写音"), "N", staff.toggle_writing), *marks_of((bool(app.midi_keys.system), "用 MIDI 键盘写音", app.toggle_midi)), None,
                (t("连音线"), "S", staff.slur), (t("延音线"), "T", staff.tie), *_notes(staff), None,
                *_marks(staff, staff.open_marks),
                (t("把力度抄给其他声部"), "", staff.share_dynamics)])),
            (t("歌词"), only(editing, [
                (t("写歌词"), "Ctrl+L", staff.write_words), (t("粘贴歌词"), "Ctrl+V", staff.paste_words, t("先在别处复制好文字，再点第一个音：一个音一个字")), (t("改读音…"), "", staff.edit_sound),
                (t("写上 ooh、ah、mm…"), "", staff.hum), (t("歌词延长线"), "", staff.toggle_extend), None,
                (t("查找和替换歌词…"), "Ctrl+F", app.find_words)]) + [(t("复制整首歌词"), "", staff.copy_all_words), None] + only(editing, [
                    *marks_of((settings.get("syllables") is not False, "粘贴英文时分音节", staff.toggle_syllables),
                              (guess.on, "自动猜空着的歌词", app.toggle_guess, t("没写歌词的音接着唱 doo，或者借别的声部的词"))),
                    (t("把猜的歌词写进谱子"), "", staff.keep_guesses if staff.guesses() else None)])),
            (t("谱子"), only(editing, [
                (t("标题和作者…"), "", staff.edit_heading), (t("声部…"), "", app.rename_part, t("改名、加、删、换顺序")), None,
                (t("拍号…"), "", lambda: staff.change_sign("time")), (t("调号…"), "", lambda: staff.change_sign("key")),
                (t("速度…"), "", lambda: staff.change_sign("tempo")), (t("谱号…"), "", staff.change_clef),
                (t("整首移调…"), "", lambda: staff.change_sign("transpose")), None,
                (t("小节和换行"), "", _bars(staff) + [None, (t("小节线…"), "", staff.change_line, t("双线、终止线、虚线")), (t("弱起和不完全小节…"), "", staff.edit_pickup)]),
                (t("反复、结尾和 D.C.…"), "", staff.open_repeats),
                (t("排练记号…"), "" if MAC else "Ctrl+M", lambda: staff.change_sign("rehearsal"), t("带方框的 A、B、C1")), None]) + [
                    (t("自动排版"), "", app.arrange_pages if free else None, t("挑合适的大小和疏密，让每一页都匀称")),
                    (t("页面设置…"), "", app.set_page if free else None, t("纸张大小、谱子大小"))] + only(editing, [
                        (t("谱子上的字体…"), "", app.choose_fonts), (t("间距和字号…"), "", lambda: spacing.show(app), t("字间距、行距、音符疏密"))])),
            (t("工具"), only(free, [
                (t("自动配和声…"), "", app.harmonize if idle else None, t("从一条旋律写成四部")),
                (t("自动写钢琴伴奏…"), "", app.accompany if idle else None, t("照着和弦写在空着的钢琴谱上")),
                (t("和弦"), "", only(editing, [(t("听着谱子自动写和弦"), "", staff.guess_chords), (t("把和弦拆给几个声部"), "", staff.explode), (t("去掉所有和弦"), "", staff.clear_chords)])),
                (t("踏板"), "", only(editing, [(t("选中的音踩一个踏板"), "P", staff.pedal_here), (t("自动加踏板"), "", app.auto_pedal),
                                                 (t("把自动踏板写进谱子"), "", app.keep_pedal if app.auto_drawn() else None, t("蓝色虚线变成真正的踏板线")), (t("去掉所有踏板线"), "", app.clear_pedal)])), None,
                (t("检查谱子…"), "", app.check, t("音域、换气、歌词、小节长短")), (t("自动写换气记号"), "", app.auto_breaths if editing else None, t("写在太长的句子里")),
                (t("和另一个版本比较…"), "", lambda: compare.choose(app)), None,
                (t("抽出声部，做成分谱…"), "", app.extract if idle and several else None),
                (t("加一行钢琴缩谱"), "", app.reduce if idle else None, t("合唱并成两行钢琴，排练时弹")),
                (t("人数怎么分…"), "", app.choose_teams if idle and several else None, t("一个声部分开又合起来的时候"))])),
            (t("视图"), [
                *marks_of(*((app.view == view, words, lambda view=view: app.show_view(view)) for view, words in (("staff", "五线谱"), ("numbers", "简谱"), ("tracks", "音轨")))), None,
                (t("放大"), "+", lambda: app.zoom(1.5)), (t("缩小"), "-", lambda: app.zoom(1 / 1.5)),
                (t("看见整页") if app.staff.sideways else t("和窗口一样宽"), "", {"staff": staff.fit_width, "numbers": app.numbers.lay}.get(app.view)),
                (tick(app.staff.sideways, t("横着一页一页翻")), "F8", lambda: app.set_sideways(not app.staff.sideways) if app.view != "tracks" else None), None,
                (tick(bool(showing.unseen(app)), t("只看几个声部…")), "", app.choose_parts if editing and several else None),
                (tick(bool(showing.condensed(app)), t("收起空着的谱表")), "", app.toggle_empty if editing and several else None),
                (t("谱子上多显示"), "", only(editing, marks_of(
                    (app.hinting, "歌词怎么读", app.toggle_hints, t("歌词下面写拼音、音标")), (app.naming, "唱名（do re mi）", app.toggle_names, t("写在音符下面")),
                    (app.courtesy, "提醒升降号", app.toggle_courtesy, t("上一小节变过的音加括号"))))), None,
                (tick(app.view == "staff" and app.side_open, t("音量控制")), "F10", app.toggle_side), (tick(app.shown["bottom"], t("底栏")), "F9", lambda: app.toggle_shown("bottom")),
                (t("窗口布局"), "", marks_of(
                    (app.side_out, "音量控制拆成小窗口", lambda: app.move_side(not app.side_out)), (app.shown["bottom"] and app.shown["effects"], "底栏里的效果和音准", lambda: app.toggle_shown("effects")),
                    (app.shown["bottom"] and app.shown["words"], "最底下的说明文字", lambda: app.toggle_shown("words")))),
                (t("外观"), "", marks_of(*((app.look == look, name, lambda look=look: app.choose_look(look)) for look, name in LOOKS)))]),
            (t("播放"), [(t("停止导出"), "", app.stop_export) if app.blocked and not app.silent else (t("停止演唱") if app.working else t("开始演唱"), "", app.start), None] + only(not app.silent, [
                (t("播放或暂停"), t("空格"), app.toggle), (t("从头播放"), "Home", app.play_from_start),
                (t("移动光标"), "", [(t("上一小节"), "", lambda: app.skip_bar(-1)), (t("下一小节"), "", lambda: app.skip_bar(1)), (t("回到光标"), "", app.find_playhead)]), None,
                (tick(bool(app.work.mine), t("跟唱练习…")), "", app.open_rehearsal if free else None),
                *marks_of((app.looping, "循环选中的一段", app.toggle_loop), (app.clicking, "节拍器", app.toggle_clicks))]) + only(idle, [
                    (t("放慢练习"), "", [(tick(round(app.player.speed * 100) == k, f"{k}%"), "", lambda k=k: app.set_speed(k)) for k in (100, 90, 80, 70, 60, 50)]),
                    (t("开始前提示"), "", marks_of((app.pitching, "开始前给起音", app.toggle_pitching, t("每个声部先听到自己的第一个音")), (app.counting, "开始前先数一小节", app.toggle_counting, t("先听一小节拍子再开始")))), None,
                    *([(t("钢琴"), "", marks_of(*((on, words, lambda row=row, change=change: change(row)) for row in pedals
                                                for on, words, change in ((row.line.lively, "钢琴弹得更像真人", app._lively), (row.line.pedalled, "钢琴踩踏板", app._pedal))),
                                              *((not row.line.over, "踏板照谱上写的", lambda row=row: app._own_pedal(row, not row.line.over)) for row in pedals if row.line.own))
                        + [(t("钢琴高级选项…"), "", app.piano_options)])] if pedals else []),
                    *marks_of((app.eager, "写谱子时在后台演唱", app.toggle_eager))]))]
    return found + [(t("帮助"), [(t("找功能…"), "Ctrl+Shift+F", app.find_feature), (t("新手引导"), "", lambda: guide.start(app), t("跟着示范曲走一遍，一分钟")), (t("怎么写谱"), "F1", app.show_help), None, (t("关于、检查新版本…"), "", lambda: about.show(app))])]


def _notes(staff):
    """改音符用的几样，菜单和右键里一样。"""
    return [(t("移高或移低…"), "", staff.transpose, t("选中的音移一个音程")),
            (t("改音符"), "", [(t("三连音"), "", staff.triplet, t("分成三个，或者合回一个")), (t("符尾连起来或断开"), "", staff.join_beams), (t("翻转符干或连线"), "X", staff.flip, t("朝上或朝下")),
                            (t("换一种写法"), "J", staff.respell, t("♯ 和 ♭ 互换，音高不变")), (t("换到另一个声部"), "V", staff.switch_layer, t("同一行谱上写着两个声部的时候"))])]


def _marks(staff, more):
    return [(t("记号…"), "", more, t("力度、踏板线、断音、装饰音")), (t("文字…"), "Ctrl+T", staff.edit_words, t("表情、速度、说明")),
            (t("和弦记号…"), "Ctrl+K", staff.edit_chord, t("写在谱子上面的 C、Am7"))]


def _bars(staff):
    return [(t("在后面加一个小节"), "", staff.add_measure), (t("插入几个小节…"), "", staff.insert_measures), (t("删掉这个小节"), "", staff.delete_measure), None,
            (t("在后面换行"), t("回车"), staff.toggle_break, t("再点一次取消")), (t("在后面换页"), t("Ctrl+回车"), staff.toggle_page, t("再点一次取消"))]


def beside(app):
    """在谱子上点右键出来的菜单：选中的东西最常用到的几样，别的在上面的菜单里。"""
    staff, editing, one = app.staff, not app.blocked, app.staff._one()
    usable = lambda items: _only(editing, items)
    if staff.picked:
        auto = [(t("把自动踏板写进谱子"), "", app.keep_pedal, t("整条都变成真正的踏板线，能改，存出去也有"))] if staff.picked[0].text == "automatic" else []
        return usable(auto + [(t("删除这个记号"), "Delete", staff.delete)])
    chosen = staff.texts.chosen
    if chosen:
        more = {"heading": [(t("标题和作者…"), "", staff.edit_heading, t("字体、位置和作者前面的字"))],
                "label": [(t("声部…"), "", lambda: app.rename_part(chosen.key[0]), t("改名、加、删、换顺序"))]}.get(chosen.kind, [])
        return usable([(t("改字"), t("双击"), staff.texts.edit), *more] + [(t("删除"), "Delete", staff.delete)] * (chosen.kind != "label"))
    if staff.bow.key:
        return usable([(t("翻到另一边"), "X", staff.flip), (t("放回自动的位置"), t("双击"), staff.bow.reset), (t("删除这条线"), "Delete", staff.delete)])
    if not one:
        return usable([(t("全选"), "Ctrl+A", staff.select_all)])
    playing = [(t("从这里播放"), "", app.play_from_here if app.mixer.tracks and not app.silent else None),
               (("✓" if app.looping else "") + t("循环选中的一段"), "", app.toggle_loop)]
    part = app.document.place[one][0]
    hide = [(t("整首都收起“{name}”", name=app.document.title(part)), "", lambda: app.hide_part(part))] if len(showing.unseen(app)) + 1 < len(app.document.parts) else []
    if not showing.condensed(app) and staff.line_empty(one):        # 只想收起空着的这几行，不是整首都不要这个声部
        hide.insert(0, (t("只收起空着的谱表"), "", app.toggle_empty))
    playing += usable([(t("收起声部"), "", hide + [(t("只看几个声部…"), "", app.choose_parts)])]) if hide else []
    clip = usable([(t("剪切"), "Ctrl+X", staff.cut), (t("复制"), "Ctrl+C", staff.copy), (t("粘贴"), "Ctrl+V", staff.paste if app.clip else None), (t("删除"), "Delete", staff.delete),
                   (t("更多"), "", [(t("只粘贴歌词"), "Ctrl+Shift+V", staff.paste_lyrics if app.clip else None), (t("在后面再写一遍"), "R", staff.repeat),
                                  (t("复制成图片"), "", staff.copy_picture, t("把选中的小节变成图片，到聊天里直接粘贴"))]), None])
    if staff.block:
        return clip + usable([
            (t("移高或移低…"), "", staff.transpose, t("选中的音移一个音程")), (t("把力度抄给其他声部"), "", staff.share_dynamics), (t("写上 ooh、ah、mm…"), "", staff.hum), None, *_bars(staff), None]) + playing
    return clip + usable([
        (t("写歌词"), "Ctrl+L", staff.write_words), (t("粘贴歌词"), "Ctrl+V", staff.paste_words, t("先在别处复制好文字，再点第一个音：一个音一个字")), (t("改读音…"), "", staff.edit_sound), None,
        *_marks(staff, staff.show_marks), None,
        (t("连音线"), "S", staff.slur), (t("延音线"), "T", staff.tie), *_notes(staff), None]) + playing


def build(app, parent):
    """窗口左上角的一排菜单。点开一个以后，移到旁边就换成旁边的。"""
    bar = tk.Frame(parent, background=shade(PAGE))
    s = ctk.ScalingTracker.get_widget_scaling(parent)
    labels, words = [], [t(x) for x in (("文件", "编辑", "音符", "歌词", "谱子", "工具", "视图", "播放", "帮助") if app.score else ("文件", "帮助"))]

    def drop(k):
        label = labels[k]
        opened = Popup(app, label)
        opened.rows(dict(_contents(app))[words[k]])
        opened.on_close = lambda: label.winfo_exists() and label.configure(background=shade(PAGE))
        label.configure(background=shade(QUIET_PRESSED))
        opened.show(label.winfo_rootx(), label.winfo_rooty() + label.winfo_height() + 2)

    def press(k):
        owner = app.popup.owner if app.popup else None
        close(app)
        if owner is not labels[k]:
            drop(k)

    def enter(k):
        if app.popup and app.popup.owner in labels:
            if app.popup.owner is not labels[k]:
                drop(k)
        else:
            labels[k].configure(background=shade(QUIET))

    def leave(k):
        if not (app.popup and app.popup.owner is labels[k]):
            labels[k].configure(background=shade(PAGE))
    for k, title in enumerate(words):
        label = tk.Label(bar, text=title, font=(FONT, -round(14 * s)), background=shade(PAGE), foreground=shade(INK),
                         padx=round(12 * s), pady=round(6 * s))
        label.pack(side="left")
        label.bind("<Button-1>", lambda e, k=k: press(k))
        label.bind("<Enter>", lambda e, k=k: enter(k))
        label.bind("<Leave>", lambda e, k=k: leave(k))
        labels.append(label)

    def recolor():
        if bar.winfo_exists():
            for widget in (bar, *labels):
                widget.configure(background=shade(PAGE))
            for label in labels:
                label.configure(foreground=shade(INK))
    on_recolor(bar, recolor)
    return bar


class HelpPage(tk.Frame):
    """“怎么写谱”的内容：两栏卡片，全部画在一张画布上。里面没有小窗口，滚动的时候不会有残影。"""

    def __init__(self, parent, scale, tall):
        super().__init__(parent, background=shade(PAGE), borderwidth=0)
        self.scale = s = scale
        self.font, self.bold = tkfont.Font(self, (FONT, -round(13 * s))), tkfont.Font(self, (FONT, -round(14 * s), "bold"))
        self.wide, self.gap, self.pad = round(446 * s), round(12 * s), round(16 * s)
        c = self.canvas = tk.Canvas(self, width=2 * self.wide + self.gap, height=round(tall * s), background=shade(PAGE), highlightthickness=0, borderwidth=0)
        bar = ctk.CTkScrollbar(self, width=12, command=c.yview, button_color=EDGE, button_hover_color=SOFT, fg_color=PAGE)
        c.configure(yscrollcommand=bar.set, yscrollincrement=1)
        c.pack(side="left")
        bar.pack(side="left", fill="y", padx=(4, 0))
        c.bind("<MouseWheel>", lambda e: self.roll(-turned(e) * 80))
        c.bind("<Button-4>", lambda e: self.roll(-80))
        c.bind("<Button-5>", lambda e: self.roll(80))
        for key, by in ("Up", -60), ("Down", 60), ("Prior", -.9 * tall), ("Next", .9 * tall), ("Home", -10 ** 6), ("End", 10 ** 6):
            c.bind(f"<{key}>", lambda e, by=by: self.roll(by))
        self.fill()
        on_recolor(self, self.fill)

    def roll(self, by):
        self.canvas.yview_scroll(round(by * self.scale), "units")

    def fill(self):
        c, s, pad = self.canvas, self.scale, self.pad
        self.configure(background=shade(PAGE))
        c.configure(background=shade(PAGE))
        c.delete("all")
        down = [0, 0]                        # 每一栏排到哪里了
        for title, lines in HELP:
            k = int(down[0] > down[1])
            left, top = k * (self.wide + self.gap), down[k]
            y = c.bbox(c.create_text(left + pad, top + 10 * s, text=t(title), font=self.bold, fill=shade(INK), anchor="nw"))[3] + 4 * s
            for words in lines:
                room = self.wide - 2 * pad
                words = fold(t(words), room, self.font) if i18n.current == "zh" else t(words)
                y = c.bbox(c.create_text(left + pad, y, text=words, font=self.font, fill=shade(SOFT), anchor="nw", width=room))[3] + 4 * s
            y += 6 * s
            c.tag_lower(c.create_polygon(_rounded(left, top, left + self.wide, y, 10 * s), fill=shade(CARD), width=0))
            down[k] = y + 10 * s
        c.configure(scrollregion=(0, 0, 2 * self.wide + self.gap, max(down) - 10 * s))


def _rounded(left, top, right, bottom, r):
    """圆角长方形的边。"""
    corners = (right - r, top + r, -90), (right - r, bottom - r, 0), (left + r, bottom - r, 90), (left + r, top + r, 180)
    return [v for x, y, start in corners for k in range(7) for a in [math.radians(start + 15 * k)] for v in (x + r * math.cos(a), y + r * math.sin(a))]


def show_help(app):
    """“怎么写谱”的窗口。可以一直开着，边看边写。"""
    opened = next((w for w in app.winfo_children() if getattr(w, "is_help", False)), None)
    if opened:                               # 已经开着，拿到前面来
        opened.lift()
        opened.focus_set()
        return opened
    box = Dialog(app)
    box.is_help = True
    box.title(t("怎么写谱"))
    box.transient(app)
    box.resizable(False, False)
    page = ctk.CTkFrame(box, fg_color="transparent")
    page.pack(padx=20, pady=16)
    scale = ctk.ScalingTracker.get_widget_scaling(app)
    tall = box.winfo_screenheight() / scale - 240
    HelpPage(page, scale, min(max(tall, 300), 760)).grid(row=0, column=0)
    app._button(page, t("知道了"), box.destroy, main=True, width=120).grid(row=1, column=0, sticky="e", pady=(12, 0))
    box.bind("<Escape>", lambda e: box.destroy())
    box.after(150, box.focus_set)
    return box
