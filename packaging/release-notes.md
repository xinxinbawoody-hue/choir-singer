*English version below.*

**第二个测试版，新增 Mac 版。** 打开 MuseScore 的合唱谱，软件会把每个声部连歌词一起唱出来，钢琴伴奏也一起弹。支持中文和英文，可以直接在五线谱上改谱子，边改边听。

## 这一版有什么新的
- 有 Mac 版了（苹果芯片）。
- 同一拍能写几个音（和弦），能按 Shift 或 Ctrl 选多个音，能翻转符干。
- 可以写标题和作者、手动换行、设置纸张大小，导出 PDF。
- 放大缩小、翻页、移动音符快了很多。“记号”和“音量控制”可以拖成小窗口。
- 两个声部唱同样的旋律时不再跑调；很长的一个元音不会唱着唱着没有声音。

## Windows 怎么使用
1. 在下面的 Assets 里下载 **`ChoirSinger-Windows.zip`**。需要 64 位 Windows 10 或 11，不用安装 Python。
2. 右键压缩包 →“全部解压缩”，再双击里面的 **`start.bat`**，等几秒到十几秒。
3. 如果提示“无法验证发布者”，点“运行”，因为 `start.bat` 没有数字签名。

## Mac 怎么使用
1. 需要 M1、M2、M3 等苹果芯片，macOS 14 或以上。下载 **`ChoirSinger-Mac.zip`**，双击解压，把 `ChoirSinger` 拖到“应用程序”，再双击打开。
2. 第一次会提示无法验证，点“完成”，再到“系统设置 → 隐私与安全性”里点“仍要打开”。这是因为软件没有经过苹果的付费认证。

如果系统或杀毒软件说有病毒或恶意软件，请不要继续，并告诉作者。

## 请先知道
- 第一次演唱要下载声音，约 1 GB。唱一首歌要几分钟到几十分钟，看电脑快慢。
- 打开 `.mscz` 需要电脑上装有 MuseScore，没有的话请先导出成 MusicXML。
- 这是测试版，请保留原来的谱子。遇到问题可以在 [Issues](https://github.com/xinxinbawoody-hue/choir-singer/issues) 告诉作者。

## 声音和许可
- 软件可以免费使用、修改和分享，**禁止商用**，见 [PolyForm Noncommercial 1.0.0](https://github.com/xinxinbawoody-hue/choir-singer/blob/main/LICENSE)。
- 声音由软件从各自作者的页面下载，要遵守作者的条款。TIGER（男声）和绮萱用的声码器仅限非商业用途。
- 公开发布用绮萱唱的作品，要注明由 AI 合成，并写出“绮萱”和“DiffSinger”；用 TIGER 要注明“TIGER”（作者 tigermeat）；用 CHiAKi 注明“Vocal: CHiAKi (DiffSinger)”；默认的钢琴注明来自 FreePats。

---

# English

**Second test version, now also for Mac.** Choir Singer opens a MuseScore choir score, sings every part with its lyrics (English and Chinese) and plays the piano part. You can edit the score and listen as you go.

## What's new
- A Mac version (Apple silicon).
- Chords in one part, selecting several notes with Shift or Ctrl, flipping stems.
- Title and credits, manual line breaks, page setup and PDF export.
- Much faster zooming, scrolling and note moving. Marks and the mixer can be separate small windows.
- Two parts singing the same melody are better in tune, and very long vowels no longer fall silent.

## Windows
1. Download **`ChoirSinger-Windows.zip`** below. It needs 64-bit Windows 10 or 11; Python is not required.
2. Right-click the zip, choose Extract All, then double-click **`start.bat`** and wait a few seconds.
3. If Windows says it can't verify the publisher, click Run: `start.bat` has no digital signature.

## Mac
1. It needs an M1 or later chip and macOS 14 or later. Download **`ChoirSinger-Mac.zip`**, unzip it, drag `ChoirSinger` to Applications and open it.
2. The first time, macOS says it can't verify the app. Click Done, then go to System Settings → Privacy & Security and click Open Anyway. The app is not notarized by Apple.

If your system or antivirus reports a virus or malware, stop and tell the author.

## Good to know
- The first time you sing, about 1 GB of voices is downloaded. A song takes from a few minutes to tens of minutes, depending on your computer.
- Opening `.mscz` files needs MuseScore on your computer. Without it, export the score as MusicXML first.
- This is a test version, so keep your original score. Report problems in [Issues](https://github.com/xinxinbawoody-hue/choir-singer/issues).

## Voices and licence
- Free to use, change and share, but **not for commercial use**: [PolyForm Noncommercial 1.0.0](https://github.com/xinxinbawoody-hue/choir-singer/blob/main/LICENSE).
- Voices are downloaded from their authors' pages and keep the authors' terms. TIGER (male) and the vocoder used by Qixuan are for noncommercial use only.
- When you publish a piece sung by Qixuan, say that it is AI-generated and name “绮萱” and “DiffSinger”. For TIGER, credit “TIGER” by tigermeat. For CHiAKi, write “Vocal: CHiAKi (DiffSinger)”. Credit FreePats for the default piano.
