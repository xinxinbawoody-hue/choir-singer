# 合唱谱演唱

打开 MuseScore 的合唱谱，软件会把每个声部连歌词一起唱出来，再混成一段合唱。支持中文和英文，有女声和男声。

## 使用（Windows）

1. 在 [Releases](../../releases) 下载 `ChoirSinger-Windows.zip`，**解压**后双击 `ChoirSinger.exe`。
   软件没有购买数字签名，Windows 可能会拦一下，点“更多信息 → 仍要运行”即可。
2. 把 MuseScore 文件（`.mscz`）或导出的 MusicXML 拖进窗口，也可以点“选择文件”。`examples` 文件夹里有两份示例。
3. 给每个声部选声音，点“开始演唱”。第一次会下载声音，约 1 GB，之后就不用了。

界面右上角可以切换中文和英文。

结果保存在谱子旁边的“谱子名_演唱”文件夹里：一个总混音，加上每个声部单独一个文件。

打开 `.mscz` 需要电脑上装有 MuseScore。没有装的话，请在 MuseScore 里选“文件 → 导出 → MusicXML”。

## 能做什么，不能做什么

- 会照着谱子的速度、强弱记号、渐强渐弱、换气记号、连音和反复来唱，第二遍唱第二段歌词。
- 没写歌词的声部，会借用其他声部同一时刻的字。
- 单词表里没有的英文词和拉丁文，读音是猜的。
- 不支持 D.C. 和 D.S. 跳转。
- 男声的歌手是美国人，唱中文会带一点口音。

## 声音的来源和使用条款

声音不包含在本项目里，由软件从作者的发布页下载：

| 声音 | 作者 | 主要条款 |
| --- | --- | --- |
| [绮萱](https://github.com/yqzhishen/qixuan-diffsinger)（女声） | 颜绮萱、YQ之神等 | 公开发布作品时注明 AI 合成、“绮萱”和“DiffSinger” |
| [TIGER](https://github.com/spicytigermeat/tiger_diffsinger)（男声） | tigermeat | 仅限非商业用途 |
| [PC-NSF-HiFiGAN](https://github.com/openvpi/vocoders)（绮萱用的声码器） | OpenVPI | CC BY-NC-SA 4.0，仅限非商业用途 |

所以用本软件做的作品**不能商用**。完整条款以作者的页面为准。

英文读音来自 [CMU 发音词典](https://github.com/cmusphinx/cmudict)，版权声明见 `choir_singer/data/cmudict-LICENSE.txt`。

## 代码怎么看

| 文件 | 做什么 |
| --- | --- |
| `choir_singer/score.py` | 读谱：什么时候、唱什么音、唱什么字、多响 |
| `choir_singer/lyrics.py` | 把歌词变成发音 |
| `choir_singer/voices.py` | 下载声音，读声音自带的字典 |
| `choir_singer/singer.py` | 用声音模型唱出一句 |
| `choir_singer/render.py` | 唱完所有声部并混音 |
| `choir_singer/app.py` | 窗口界面 |
| `choir_singer/i18n.py` | 界面的中英文对照 |

从代码运行（Python 3.10 以上）：

```
pip install -r requirements.txt
python main.py
```

运行测试：`python -m unittest discover -s tests`

每次把代码推到 GitHub，都会自动测试并打包 Windows 软件；推送 `v1.0` 这样的标签，会自动发布到 Releases。
