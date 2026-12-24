# 合唱谱演唱

打开 MuseScore 的合唱谱，软件会把每个声部连歌词一起唱出来，钢琴伴奏也一起弹，再混成一段合唱。谱子可以直接在软件的五线谱上改，边改边听。支持中文和英文，有女声和男声。

## 使用（Windows）

需要 64 位的 Windows 10 或 11，不用另外安装 Python。

1. 在 [Releases](../../releases) 下载 `ChoirSinger-Windows.zip`，右键**全部解压缩**，再双击里面的 `start.bat`。第一次打开可能要等十几秒。
   如果提示“无法验证发布者”，点“运行”：`start.bat` 没有数字签名。如果杀毒软件说有病毒或威胁，请不要继续，在 [Issues](../../issues) 告诉作者。
2. 把 MuseScore 文件（`.mscz`）或导出的 MusicXML 拖进窗口，也可以点“选择文件”。`examples` 文件夹里有两份示例。
3. 还没演唱时就可以按 ▶，先用简单的音色听一遍旋律。
4. 在“音轨”界面给每个声部选声音，点“开始演唱”。第一次会下载声音，约 1 GB，之后就不用了。
5. 唱完后按 ▶（或空格键）直接听，旁边的按钮可以从头播放、前后跳一小节、循环一段。界面右上角可以切换中文和英文。

点“导出音频”保存成 WAV 或 MP3 文件：可以选要总混音还是哪几个声部，也可以改文件夹和文件名。

唱一首歌要花几分钟到几十分钟，看电脑快慢和声部多少。唱过的句子会记住（最多占 1 GB 硬盘），改几个音再唱、换成更多人唱，都只补没唱过的部分。

声音、音量、人数、力度这些设置，每份谱子各记各的，下次打开还在。

## 使用（Mac）

需要 M1、M2、M3 等苹果芯片的 Mac，macOS 14 或以上。Intel 芯片的 Mac 用不了。

1. 在 [Releases](../../releases) 下载 `ChoirSinger-Mac.zip`，双击解压，把 `ChoirSinger` 拖到“应用程序”文件夹，再双击打开。
2. 第一次会提示无法验证，点“完成”，然后打开“系统设置 → 隐私与安全性”，往下找到“仍要打开”并点击，再次提示时点“打开”。这是因为软件没有经过苹果的付费认证。如果提示的是“包含恶意软件”，请不要继续，在 [Issues](../../issues) 告诉作者。
3. 之后和 Windows 一样用，快捷键里的 `Ctrl` 换成 `⌘`。

## 改谱子

- 点一个音符选中它，上下拖动或按 `↑` `↓` 改音高（按键是半音，加 `Ctrl` 是八度）；也可以直接按 `A` 到 `G`。
- 按 `3` 到 `7` 或点上面的音符按钮改长短，`.` 是附点，`T` 是延音线，`Delete` 删除。这些和 MuseScore 一样。
- 写新的音：选好长短，点“写音”（或按 `N`），再到五线谱上点，点哪里就写在哪里。也可以选中休止符后按 `A` 到 `G`，一个一个往后写。
- 同一拍写两个音（和弦）：“写音”开着时，在原有的音上面或下面再点一下；或者选中那个音，按 `Shift` 加音名键。声部会自动分成两条线来唱，声音和音量沿用原来的。
- “记号”是一个小窗口，会一直开着，可以拖到不挡谱子的地方（主窗口外面也行），一边选音一边加；点 ✕ 或再点一次“记号”收起来。
- 选中音以后点“记号”，还可以加连音线（`S`）、断音、重音、换气和三连音，再点一次就去掉。装饰音也在那里：短倚音、长倚音、颤音、上波音、下波音、回音，唱和弹都会照着来；倚音可以点它改音高或删掉。断音会唱短、弹短，重音更响，换气会断开一下；连音线只是写法，声音不变。
- 选中音按 `X`，符干朝上的改成朝下，朝下的改成朝上；符尾连在一起的几个音会一起翻。
- 换速度在“音符”菜单里：从第几小节起，每分钟多少拍。
- 换拍号、换调号、加小节、删小节都在“音符”菜单里。拍号和调号可以选从第几小节换到第几小节。换的只是写法，唱出来的音高和时间不变。
- 歌词挤在一起或者太散，在“视图 → 歌词间距”里换一档，软件会记住。
- 换字体：“视图 → 谱子上的字体…”，中文和英文分别选。
- 改声部名称：在音量控制那一栏双击名字，或者用“音符 → 改声部名称…”。
- 点歌词就能改；没有歌词的音，双击它来写：空格、回车或右箭头到下一个音，左箭头回到上一个，减号接着写同一个单词的下一个音节。末尾加下划线 `_` 就有延长线，去掉就没有。
- 选中音以后点“记号”，可以加 p、f、渐强渐弱和踏板线。点谱上的 p、f 可以换；点渐强渐弱或踏板线，拖两头的圆点改长短，按 `Delete` 删掉。
- 只想改一个音的力度：选中它，在工具栏的“力度”里填 1 到 127。空着就跟着谱上的 p、f 走。
- 点“音量控制”（或按 `F10`），右边会出现每个声部的音量、静音、独奏、人数和声音，再点一次收起来。抓住它顶上那一条往外拖，或者点“单独放”，就变成一个可以随便放的小窗口；点“放回右边栏”又回到右边。
- 点第一页最上面的标题或作者就能改（也在“音符 → 标题和作者…”里）：标题、副标题、作词、作曲、编曲。导出的 MusicXML 里也有。
- 换行：选中一个音按回车，后面的小节就从新的一行开始，行尾会出现 ↵；同样再按一次取消。
- 翻到别处找不到播放的位置时，点播放键旁边的“回到光标”。
- 谱子像纸一样一页一页固定不变，放大缩小不会重新排版。“视图 → 和窗口一样宽”恢复成正好放下一页。
- `Shift` + 点击或 `Shift` + 方向键选一段，`Ctrl` + 点击一个一个加上或去掉；选好按 `S` 画连音线，按 `T` 把同样高的音连起来。
- 选中一段按 `Delete`，变成尽量少的几个休止符，不会一个一个零碎的。已经零碎的休止符，选中再按一次也会合起来。
- `Ctrl` + `C`、`X`、`V` 复制、剪切、粘贴，可以贴到别的声部。
- 改完马上能听到：改过的地方先用简单音色，停手一两秒后，软件在后台重唱那一句，唱好了自动换上。播放不用停。
- `Ctrl` + `S` 存成工程文件（`.choir`），谱子、音量、力度和人数都在里面，下次打开接着改。
- 没保存的改动每 15 秒左右自动备份一次。软件意外关掉，下次打开会问要不要找回来。
- “文件 → 页面设置”可以选纸张（A4、A3、Letter 等，也可以自己填）、横着还是竖着、谱子印多大。“导出 PDF”（`Ctrl` + `P`）的每一页和窗口里看到的一样。
- 要给 MuseScore 用，选“文件 → 导出 MusicXML”。原来的谱子不会被改动。
- 也可以继续在 MuseScore 里改原来的谱子：保存以后，软件会提示“重新读谱”，只重唱改过的句子。

三连音里单个音的长短目前还不能在软件里改。

### 播放和调整

下面这些在“音轨”界面里。

- 点时间轴上的任意位置，就从那里开始放。`+`、`-` 或 `Ctrl` + 滚轮放大缩小，`Shift` + 滚轮左右移动。
- 每个声部有音量滑块（双击回到 0 分贝；点下面的分贝数可以直接输入）、静音（M）和独奏（S）。
- 每个声部可以设人数。人数只影响音量：翻一倍大约响 3 分贝，不用重新唱。同一个声部拆成两条线时，默认各分一半人，所以各声部一样响。
- 改错了按“撤回”或 `Ctrl` + `Z`，`Ctrl` + `Y` 重做。
- 每个声部下面的曲线是力度。点一下加一个点，拖动改变强弱，右键删除。改动马上能听到，不用重新唱。
- 钢琴照谱子里的踏板记号踩踏板，点“踏板”可以关掉。谱子里没写踏板时默认关，打开后按和声自动换踏板。
- 钢琴可以换成自己的音源：在钢琴那一行的菜单里点“选择 SF2 音源…”。软件会记住你的选择。

打开 `.mscz` 需要电脑上装有 MuseScore。没有装的话，请在 MuseScore 里选“文件 → 导出 → MusicXML”。

## 能做什么，不能做什么

- 会照着谱子的速度、强弱记号、渐强渐弱、换气记号、连音和反复来唱，第二遍唱第二段歌词。
- 名字里有“钢琴”或 Piano、又没有歌词的声部当作钢琴伴奏，会照着踏板、重音和跳音记号弹。
- 没写歌词的其他声部，会借用其他声部同一时刻的字。
- 单词表里没有的英文词和拉丁文，读音是猜的。
- 不支持 D.C. 和 D.S. 跳转。
- 男声的歌手是美国人，唱中文会带一点口音。

## 声音的来源和使用条款

声音不包含在本项目里，由软件从作者的发布页下载：

| 声音 | 作者 | 主要条款 |
| --- | --- | --- |
| [绮萱](https://github.com/yqzhishen/qixuan-diffsinger)（女声） | 颜绮萱、YQ之神等 | 公开发布作品时注明 AI 合成、“绮萱”和“DiffSinger” |
| [CHiAKi](https://huggingface.co/chiakic/chiaki-diffsinger) v1.8.2（女声，可选） | Suzukaze Chiaki | 可以商用，公开发布时注明“Vocal: CHiAKi (DiffSinger)”，见[使用规约](https://chiaki.ch/en/character/chiaki) |
| [TIGER](https://github.com/spicytigermeat/tiger_diffsinger)（男声） | tigermeat | 仅限非商业用途 |
| [PC-NSF-HiFiGAN](https://github.com/openvpi/vocoders)（绮萱用的声码器） | OpenVPI | CC BY-NC-SA 4.0，仅限非商业用途 |
| [YDP Grand Piano](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html)（默认的钢琴） | FreePats | CC BY 3.0，公开发布作品时注明来源 |

五线谱由 [Verovio](https://www.verovio.org/)（LGPL-3.0）排版，由 [Skia](https://skia.org/)（BSD-3-Clause，通过 [skia-python](https://github.com/kyamagu/skia-python)）直接画在窗口里。按钮上的图案由 [resvg](https://github.com/linebender/resvg)（MIT 或 Apache-2.0）画。

这些声音都由作者免费提供。请先看完条款再使用。其中有的仅限非商业用途，所以用绮萱或 TIGER 做的作品**不能商用**。完整条款以作者的页面为准。

英文读音来自 [CMU 发音词典](https://github.com/cmusphinx/cmudict)，版权声明见 `choir_singer/data/cmudict-LICENSE.txt`。

## 许可证

Copyright (C) 2026 Woody (xinxinbawoody-hue)

本项目的代码按 [PolyForm Noncommercial 1.0.0](LICENSE) 公开，**禁止商用**：

- 可以：自己用、学习、研究、修改，也可以免费分享给别人。学校、公益组织和政府机构也可以用。
- 不可以：为了赚钱使用、出售或放进收费的产品和服务。用它做商业作品也算商用。
- 分享时要带上许可证，并保留 `LICENSE` 第一行的版权声明。软件按现状提供，不作任何担保。
- 想商用，请先联系作者。

这份许可证**只管本项目自己的代码**。声库、声码器和钢琴音源不在本项目里，仍按上表各自作者的条款使用，其中 TIGER 和 OpenVPI 声码器也仅限非商业用途。CMU 发音词典和软件用到的其他组件保留各自的许可证，它们原本允许的用法不受影响。其中 Verovio（LGPL-3.0）和 libsndfile（LGPL-2.1）在打包好的软件里是单独的文件，你可以换成自己修改过的版本，也可以为此做反向工程。

以前按 GPL-3.0 公开过的版本，仍然可以按 GPL-3.0 使用。

## 代码怎么看

| 文件 | 做什么 |
| --- | --- |
| `choir_singer/score.py` | 读谱：什么时候、唱什么音、唱什么字、多响 |
| `choir_singer/document.py` | 改谱子：音高、长短、歌词、小节 |
| `choir_singer/marks.py` | 强弱记号、渐强渐弱、踏板线和单独一个音的力度 |
| `choir_singer/heading.py` | 谱头：标题、作词、作曲 |
| `choir_singer/popup.py` | 顶端菜单和弹出来的小面板 |
| `choir_singer/fonts.py` | 谱子上的字体 |
| `choir_singer/backup.py` | 自动备份 |
| `choir_singer/speedlog.py` | 记下改谱子用了多久，只存在自己电脑里 |
| `choir_singer/signatures.py` | 换调号和拍号 |
| `choir_singer/engraving.py` | 把谱子排成五线谱 |
| `choir_singer/drawing.py` | 把排好的五线谱画到窗口里 |
| `choir_singer/paper.py` | 页面设置：纸张和谱子大小 |
| `choir_singer/staffview.py` | 五线谱界面 |
| `choir_singer/signdialog.py` | 换调号和拍号的窗口 |
| `choir_singer/menus.py` | 顶端的菜单和“怎么写谱” |
| `choir_singer/draft.py` | 还没唱时的简单音色，和改过的地方的修补 |
| `choir_singer/session.py` | 记住每份谱子的设置，读写工程文件 |
| `choir_singer/lyrics.py` | 把歌词变成发音 |
| `choir_singer/voices.py` | 下载声音，读声音自带的字典 |
| `choir_singer/singer.py` | 用声音模型唱出一句 |
| `choir_singer/piano.py` | 用 SF2 音源弹钢琴 |
| `choir_singer/render.py` | 把所有声部唱完、弹完 |
| `choir_singer/cache.py` | 记住唱过的句子 |
| `choir_singer/mixer.py` | 按力度、音量、静音混音并导出 |
| `choir_singer/player.py` | 播放、暂停、跳转 |
| `choir_singer/app.py` | 窗口界面 |
| `choir_singer/headers.py` | 左边一栏：声音、音量、静音、独奏 |
| `choir_singer/exporting.py` | 导出音频的窗口 |
| `choir_singer/history.py` | 撤回和重做 |
| `choir_singer/timeline.py` | 时间轴和力度曲线 |
| `choir_singer/theme.py` | 颜色和字体 |
| `choir_singer/i18n.py` | 界面的中英文对照 |
| `choir_singer/system.py` | Mac 和 Windows 不一样的地方 |
| `choir_singer/settings.py` | 记住语言和钢琴音源 |

从代码运行（Python 3.10 以上）：

```
pip install -r requirements.txt
python main.py
```

运行测试：`python -m unittest discover -s tests`

每次把代码推到 GitHub，都会自动测试并打包 Windows 软件（`packaging/build_portable.py`）和 Mac 软件（`packaging/mac.spec`）。Windows 的文件夹里是官方签名的 Python 和本项目的代码，没有自制的 exe，因为没有签名的 exe 常被杀毒软件误删。发布到 Releases 由作者手动完成。
