*English version below.*

**第三个测试版，支持 Windows 和 Mac。** 打开 MuseScore 的合唱谱，软件会把每个声部连歌词一起唱出来，钢琴伴奏也一起弹。支持中文和英文，可以直接在五线谱上改谱子，边改边听。

## 这一版有什么新的
- 钢琴更好听了：力度变化和 MuseScore 里一样，也有了厅堂混响。点“真人感”，伴奏会像真人弹的那样有起伏；“踏板”会按和声换，音符密的地方早一点松开。
- 钢琴高级选项：起伏、段落对比、左右手、松紧、踏板踩多久、混响都可以自己调，播放中就能来回比较。
- 中英文混着唱时，英文词后面紧跟着中文，字不会再错开一个音。
- 可以同时打开几份谱子，每份一个标签；已经开着谱子时，也能把文件拖进来打开。一份在演唱时，可以去改另一份。
- 声部中间分开、后面又合起来的谱子，人数不会乱：Tenor 1 分成几行时总人数不变，几行平分；整个男高音只剩一行时，大家一起唱。怎么分可以自己定。
- 老式英文（seest、fadeth、perceiv'st 这类）会读了，不认识的词少了很多；谱子上漏了连字符的词也会接起来。
- 哪个声部有一小节拍数写错，后面的声部也不会错开，播放光标不再来回跳。
- 底部的控制栏和说明文字可以藏起来（点“底栏”、按 F9 或用“视图”菜单），标题下面的提示默认收成一行。
- 谱子上的文字（dolce、More intense、rit. 这类）点一下就能改，也可以加新的。
- 菜单和小窗口一次全部出现，不再一项一项叠出来。
- 可以选浅色、深色或跟随系统（“视图”菜单）。在 Mac 的高清屏上，五线谱和按钮图案都是清楚的。
- 排练记号（带方框的 A、B、C1）可以加、改字、去掉：点它就能改，加新的按 Ctrl+M。
- 窗口从最小化恢复时，不再先黑一下。
- 可以新建空白谱子，从头写歌。
- 可以导出练唱音轨：每个声部一份，自己的声部响，别的轻。
- 播放时可以打开节拍器，也可以先数一小节再开始，或者放慢到 50% 到 90% 跟着练，音高不变。
- 可以抽出一个或几个声部，做成单独的分谱，再导出 PDF。
- 检查谱子：找出唱不到的音、没地方换气的长句、漏掉的歌词和长短不对的小节。
- 可以导出 MIDI（全部声部，或者只有钢琴），拿去 DAW 或钢琴软件用。
- 整首移调：所有声部、钢琴和调号一起移高或移低。
- 自动加踏板：按和声给钢琴加上踏板线，加完可以自己改。
- 会照着 D.C.、D.S.、Fine 和 Coda 跳着唱；反复记号、结尾和这些跳转记号可以在软件里加。
- 可以写第二段、第三段歌词，反复到第几遍就唱第几段。
- 可以粘贴一整段歌词，自动一个音一个字地放好。
- 会唱拉丁文歌词（Ave Maria、Kyrie 这类合唱曲），按教会的读法。打开谱子时自动认出来，也可以自己选。
- 装了 MuseScore 的话，MIDI 和 Guitar Pro 文件也能直接打开。
- 第一次下载声音时断网了，会从断的地方接着下。
- 男高音写成普通高音谱号的谱子，会提示，点一下就改成低八度唱。
- 很长的音唱到最后声音变没的问题修好了；几百小节的长谱子，改起来快了很多。
- “音准”可以选“更准”：偏掉的音会往谱上的音靠，颤音还在。
- 三连音里的音能改长短，三连音能复制粘贴。
- 上一版选着音符时按 Ctrl+S 会画连音线而没有保存，这一版修好了。请用新版。
- 中文多音字读得更准：轻轻地、夜太长、弹琴、睡不着，繁体字也一样。唱错了可以自己定读音，在歌词后面写 地=de 或者 read=red，谱子上不会显示。
- 英文里一种写法两种读音的词会看前后的词来读，例如 live、wind、tears、close、read。o'er、heav'n 这类老式写法也认识。
- 谱子里的延长记号会真的停久一点，钢琴的琶音和震音也会弹出来。谱上写的 rit.、accel.、a tempo、cresc.、dim. 也会照着做。延长记号、琶音和前三种速度变化可以在“记号”里加。
- 谱子里有小提琴、吉他这样的乐器时，不再跟着唱歌词。电脑上装了 MuseScore 就用它的乐器声音弹，没装就用钢琴的声音。
- 音量控制里，点一下分贝或人数就能直接填数字，双击名字可以改名。上一版点了没有反应。
- 写歌词时打字快也不会丢字母；十六分音符下面的中文歌词不再叠在一起。
- 修好了一些写谱的毛病，例如加小节、删小节、换拍号以后留下半截延音线或踏板线。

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

**Third test version, for Windows and Mac.** Choir Singer opens a MuseScore choir score, sings every part with its lyrics (English and Chinese) and plays the piano part. You can edit the score and listen as you go.

## What's new
- A better piano: loudness follows the key strength as in MuseScore, and there is a hall reverb. Human gives the accompaniment the rise and fall of a real player, and Pedal changes with the harmony and lifts early in busy passages.
- Piano options: adjust rise and fall, contrast between sections, the hands, timing, how long the pedal is held and the reverb, and compare while the music plays.
- When a Chinese word directly follows an English one, the lyrics no longer slip by one note.
- Several scores can be open at once, one tab each. You can also drop a file onto the window while another score is open, and edit one score while another is being sung.
- Parts that divide and later join again keep their balance: Tenor 1 keeps its total while it is spread over several staves, and when only one tenor staff is left, all the tenors sing it. You can change the grouping.
- Archaic English (seest, fadeth, perceiv'st and the like) is now read, so far fewer words are unknown. Words that lack a hyphen in the score are joined.
- A bar with too many beats in one part no longer throws the other parts out of step, and the playback line no longer jumps back and forth.
- The bottom bar and the hint line can be hidden (Bottom bar button, F9 or the View menu), and the notice under the title is folded to one line.
- Text on the score (dolce, More intense, rit. and so on) can be changed with a click, and new text can be added.
- Menus and dialogs appear all at once instead of item by item.
- Choose light, dark or the system's look in the View menu. On a Mac with a Retina screen, the score and the buttons are sharp.
- Rehearsal marks (the boxed A, B, C1) can be added, changed and removed: click one to change it, press Ctrl+M to add one.
- The window no longer flashes black when it is restored from the taskbar.
- Start a new, blank score and write your own song.
- Practice tracks: export one mix per part, with that part loud and the others soft.
- A metronome and an optional one-bar count-in for playback, and slower playback (50–90%) at the same pitch for practice.
- Extract one or more parts into a separate score, ready to print.
- Check the score: finds notes out of range, phrases with no place to breathe, missing lyrics and bars of the wrong length.
- Export MIDI, all parts or just the piano, for a DAW or piano software.
- Transpose the whole score, with the key signature, up or down.
- Automatic pedal: adds pedal lines to the piano by following the harmony. You can edit them afterwards.
- D.C., D.S., Fine and Coda are followed. Repeats, endings and these jumps can be added in the app.
- Second and third verses of lyrics, sung the second and third time through a repeat.
- Paste a whole passage of lyrics: it is spread over the notes, one syllable each.
- Church Latin lyrics (Ave Maria, Kyrie and the like) are pronounced properly. The app recognises them, or you can choose the reading yourself.
- MIDI and Guitar Pro files open directly if MuseScore is installed.
- If the connection is lost while the voices download, the download continues where it stopped.
- Tenor parts written in a plain treble clef are pointed out, and one click lowers them an octave.
- Very long notes no longer fade out at the end, and editing scores with hundreds of bars is much faster.
- Tuning: an option that pulls notes that are slightly off towards the written pitch and keeps the vibrato.
- Notes inside a triplet can change length, and triplets can be copied and pasted.
- In the last version Ctrl+S drew a slur instead of saving while a note was selected. This is fixed, so please update.
- Chinese characters with several readings are sung more accurately, in traditional characters too. If a word still sounds wrong, set the sound yourself: write read=red or 地=de in the lyric. The score does not show it.
- English words with two pronunciations, such as live, wind, tears, close and read, are sung the way the words around them suggest. Old spellings such as o'er and heav'n are known too.
- Fermatas are held, and rolled chords and tremolos in the piano are played. Written rit., accel., a tempo, cresc. and dim. are followed. Fermatas, rolled chords and the first three can be added under Marks.
- Instruments in the score, such as violin or guitar, no longer sing the choir's words. They are played with MuseScore's sounds if it is installed, otherwise with the piano sound.
- In the mixer, click the decibels or the head-count to type a number, and double-click a name to change it. In the last version nothing happened.
- Typing lyrics quickly no longer loses letters, and Chinese lyrics under sixteenth notes no longer overlap.
- Fixed several editing problems, such as half a tie or pedal line left behind after adding or deleting a bar or changing the time signature.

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
