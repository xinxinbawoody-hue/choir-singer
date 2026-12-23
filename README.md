# 合唱谱演唱

打开 MuseScore 的合唱谱，软件会把每个声部连歌词一起唱出来，钢琴伴奏也一起弹，再混成一段合唱。支持中文和英文，有女声和男声。

## 使用（Windows）

1. 在 [Releases](../../releases) 下载 `ChoirSinger-Windows.zip`，**解压**后双击 `ChoirSinger.exe`。
   软件没有购买数字签名，Windows 可能会拦一下，点“更多信息 → 仍要运行”即可。
2. 把 MuseScore 文件（`.mscz`）或导出的 MusicXML 拖进窗口，也可以点“选择文件”。`examples` 文件夹里有两份示例。
3. 给每个声部选声音，点“开始演唱”。第一次会下载声音，约 1 GB，之后就不用了。

4. 唱完后按 ▶（或空格键）直接听。界面右上角可以切换中文和英文。

点“导出音频”保存成 WAV 文件：可以选要总混音还是哪几个声部，也可以改文件夹和文件名。

唱一首歌要花几分钟到几十分钟，看电脑快慢和声部多少。唱过的句子会记住（最多占 1 GB 硬盘），改几个音再唱、换成更多人唱，都只补没唱过的部分。

### 播放和调整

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

这些声音都由作者免费提供。请先看完条款再使用。其中有的仅限非商业用途，所以用绮萱或 TIGER 做的作品**不能商用**。完整条款以作者的页面为准。

英文读音来自 [CMU 发音词典](https://github.com/cmusphinx/cmudict)，版权声明见 `choir_singer/data/cmudict-LICENSE.txt`。

## 许可证

Copyright (C) 2026 Woody (xinxinbawoody-hue)

本项目的代码按 [PolyForm Noncommercial 1.0.0](LICENSE) 公开，**禁止商用**：

- 可以：自己用、学习、研究、修改，也可以免费分享给别人。学校、公益组织和政府机构也可以用。
- 不可以：为了赚钱使用、出售或放进收费的产品和服务。用它做商业作品也算商用。
- 分享时要带上许可证，并保留 `LICENSE` 第一行的版权声明。软件按现状提供，不作任何担保。
- 想商用，请先联系作者。

这份许可证**只管本项目自己的代码**。声库、声码器和钢琴音源不在本项目里，仍按上表各自作者的条款使用，其中 TIGER 和 OpenVPI 声码器也仅限非商业用途。CMU 发音词典和软件用到的其他组件保留各自的许可证，它们原本允许的用法不受影响。其中 libsndfile（LGPL-2.1）在打包好的软件里是单独的文件，你可以换成自己修改过的版本，也可以为此做反向工程。

以前按 GPL-3.0 公开过的版本，仍然可以按 GPL-3.0 使用。

## 代码怎么看

| 文件 | 做什么 |
| --- | --- |
| `choir_singer/score.py` | 读谱：什么时候、唱什么音、唱什么字、多响 |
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
| `choir_singer/settings.py` | 记住语言和钢琴音源 |

从代码运行（Python 3.10 以上）：

```
pip install -r requirements.txt
python main.py
```

运行测试：`python -m unittest discover -s tests`

每次把代码推到 GitHub，都会自动测试并打包 Windows 软件；推送 `v1.0` 这样的标签，会自动发布到 Releases。
