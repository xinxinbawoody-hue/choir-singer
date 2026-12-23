**这是第一个公开的测试版。** 打开 MuseScore 的合唱谱，软件会把每个声部连歌词一起唱出来，钢琴伴奏也一起弹。支持中文和英文，可以直接在五线谱上改谱子，边改边听。

## 怎么使用
1. 在下面的 Assets 里点 **`ChoirSinger-Windows.zip`** 下载。需要 64 位 Windows 10 或 11，不用安装 Python。
2. 右键压缩包 →“全部解压缩”。一定要先解压，不能在压缩包里直接打开。
3. 双击解压出来的 **`start.bat`**，等几秒到十几秒，窗口会自己打开。
4. 如果提示“无法验证发布者”，点“运行”，因为 `start.bat` 没有数字签名。如果杀毒软件说有病毒或威胁，请不要继续，并告诉作者。
5. 把 `.musicxml` 或 `.mscz` 谱子拖进窗口，点“开始演唱”。`examples` 文件夹里有两份示例。

## 请先知道
- 第一次演唱要下载声音，约 1 GB。唱一首歌要几分钟到几十分钟，看电脑快慢。
- 打开 `.mscz` 需要电脑上装有 MuseScore，没有的话请先导出成 MusicXML。
- 这是测试版，请保留原来的谱子。遇到问题可以在 [Issues](https://github.com/xinxinbawoody-hue/choir-singer/issues) 告诉作者。
- 目前只有 Windows 版。

## 声音和许可
- 软件可以免费使用、修改和分享，**禁止商用**，见 [PolyForm Noncommercial 1.0.0](https://github.com/xinxinbawoody-hue/choir-singer/blob/next/LICENSE)。
- 声音由软件从各自作者的页面下载，要遵守作者的条款。TIGER（男声）和绮萱用的声码器仅限非商业用途。
- 公开发布用绮萱唱的作品，要注明由 AI 合成，并写出“绮萱”和“DiffSinger”；用 TIGER 要注明“TIGER”（作者 tigermeat）；用 CHiAKi 注明“Vocal: CHiAKi (DiffSinger)”；默认的钢琴注明来自 FreePats。

---

**First public test version, for 64-bit Windows 10/11.** Choir Singer sings a MuseScore choir score with its lyrics (English and Chinese) and plays the piano part. Download `ChoirSinger-Windows.zip`, extract all of it, and double-click `start.bat`. The first time you sing, about 1 GB of voices is downloaded. Free for noncommercial use only.
