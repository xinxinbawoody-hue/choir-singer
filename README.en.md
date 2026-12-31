# Choir Singer

[中文](README.md) | English

Open a choir score from MuseScore, and the app sings every part with its lyrics, plays the piano part and mixes them into a choir recording. You can edit the score on the staff and listen as you go. It sings English and Chinese, with female and male voices. The interface is in English or Chinese (switch at the top right).

![The window: staff notation, mixer and playback buttons](docs/window.en.png)

## Windows

You need 64-bit Windows 10 or 11. Python is not required.

1. Download `ChoirSinger-Windows.zip` from [Releases](../../releases), right-click it and choose **Extract All**, then double-click `start.bat` inside. The first start may take more than ten seconds.
   If Windows says it can't verify the publisher, click Run: `start.bat` has no digital signature. If your antivirus reports a virus or a threat, stop and tell the author in [Issues](../../issues).
2. Drop a MuseScore file (`.mscz`) or a MusicXML file onto the window. There are two samples in the `examples` folder. New here? The start page offers a five-step tour with a sample score; it is also under Help → Quick tour.
3. You can press ▶ before anything is sung, to hear the melody with a simple sound.
4. In the mixer on the right (`F10` if it is hidden), choose a voice for each part, then click Sing. The first time, about 1 GB of voices is downloaded.
5. When it is done, press ▶ (or the space bar) to listen. Export the audio as WAV or MP3: the full mix, single parts, or practice tracks (one per part, with that part loud and the others soft).

A song takes from a few minutes to tens of minutes, depending on your computer and the number of parts. Phrases that were sung are remembered (up to 1 GB on disk), so after a change only the changed phrases are sung again.

If some notes sound slightly off, set **Tuning** to **Closer to pitch** and sing again: notes are pulled towards the written pitch and keep their vibrato.

## Mac

You need a Mac with an Apple chip (M1 or later) and macOS 14 or later. Intel Macs are not supported.

1. Download `ChoirSinger-Mac.zip` from [Releases](../../releases), unzip it, drag `ChoirSinger` to Applications and open it.
2. The first time, macOS says it can't verify the app. Click Done, then go to System Settings → Privacy & Security and click Open Anyway. The app is not notarized by Apple. If macOS says that it contains malware, stop and tell the author in [Issues](../../issues).
3. Everything else is the same as on Windows, with `⌘` in place of `Ctrl`.

## Writing a score from scratch

Choose New score (`Ctrl` + `N`), then pick the parts, key, time signature, tempo and number of bars. Pick a note length and press `A` to `G` to write one note after another, `0` for a rest, `T` to hold the last note for another one. Bars are added when you reach the end.

## Editing the score

- Several scores can be open at once, one tab each. Drop files onto the window or press `Ctrl` + `O`. `Ctrl` + `Tab` goes to the next tab and `Ctrl` + `W` closes one. While a score plays you can switch to another tab: the sound goes on, and ► marks the tab that is playing. Space stops it; press it again to play the score you are looking at. You can edit one score while another is being sung, and copy notes from one to another.
- Click a note to select it. Drag it, or press `↑` `↓` to move it by a semitone (with `Ctrl` by an octave), or press `A` to `G`.
- `3` to `7` set the length, `.` adds a dot, `T` ties, `S` slurs, `X` flips the stem and `Delete` deletes, as in MuseScore.
- Slurs and ties can be moved with the mouse: click one, then drag it whole, drag an end, or drag the dot on top to bend it. X flips it to the other side, a double-click puts it back, Delete removes it.
- To write notes, press `N`, choose a length and click on the staff. Click above or below an existing note to make a chord.
- `Shift` + click selects a range and `Ctrl` + click adds or removes one note. `Shift` + click on another staff selects the passage on every staff in between. `Ctrl` + `C`, `X`, `V` copy, cut and paste, with ties and slurs. `Shift` + `S` adds staccato.
- Double-click a lyric to change it (one click selects it), or double-click a note to write one. Space goes to the next note, `-` continues the word on the next note and `_` at the end adds an extender line. The down arrow goes to the next verse.
- Paste a whole passage of lyrics on a note and it is spread over the following notes, one syllable each. English words are split into syllables by themselves (`evening` becomes `eve-ning`; a tick in the Lyrics menu turns this off), and words you hyphenated stay as they are; more hyphens hold a syllable longer (`ah--`).
- Notes without lyrics are guessed: they join in when another part sings doo, and borrow the words of a part with the same rhythm. Guessed words are small and slanted; they are only sung, the score is unchanged. Write your own to replace them, switch them off with Lyrics → Guess missing lyrics, or keep them with Write the guessed words into the score.
- Lyrics → Copy all lyrics writes the words out line by line, once for parts that sing the same. When changing the tempo you can also click a button along with the beat in your head.
- Lyrics move away from stems by themselves. Drag a word up or down to move the whole line; select a few notes first to move only theirs. To add punctuation, double-click a word and type it.
- Same words in several parts: copy the notes that have them, select the other staves and press `Ctrl` + `Shift` + `V` to paste only the lyrics.
- If a word is sung with the wrong sound, right-click its note and choose Change pronunciation…; it shows how the word is sung now and can spell out letters (L and A on two notes are spelled out by themselves). You can also add an equals sign and the right one: a word that sounds the same (`read=red`), or pinyin for a Chinese character (`地=de`). The score does not show that part.
- Marks opens a small window with dynamics, hairpins, pedal lines, slurs, articulations, triplets, ornaments and breath marks. The icons on top are the common ones; click a heading to open the rest, and rest the mouse on a button to see what it does. Hairpins and pedal lines can be dragged sideways to change their length, and the pedal next to it follows; or click one and press `Shift+←→`. Select piano notes and press `P` for one pedal over them.
- The Score menu has transposing the whole score, key and time signatures, tempo, bars, repeats and jumps (D.C., D.S., Fine, Coda), part names, rehearsal marks (`Ctrl` + `M`), page setup, and the title and composer. Automatic pedal for the piano is in the Tools menu.
- `Enter` starts a new line after the selected bar.
- `Ctrl` + `Z` undoes and `Ctrl` + `Y` redoes. `Ctrl` + `S` saves a project file (`.choir`) with the score and the mix. Unsaved changes are backed up automatically.
- To print one part, choose Tools → Extract parts into a new score. The new score opens in its own tab with tempo and rehearsal marks; export it as a PDF. With a single staff, bars of rest in a row become one multi-bar rest in the PDF or picture.
- Tools → Check the score lists notes outside a voice's usual range, phrases with no place to breathe, missing lyrics and bars of the wrong length; click one to go there. `Ctrl` + `G` jumps to a bar.
- Double-click any text on the score (title, credits, part names, words such as dolce, chords, rehearsal marks) to edit it in place; Enter confirms, Esc cancels. One click selects it and Delete removes it. To add text, click a note and choose Notes → Text (`Ctrl` + `T`), or use Marks. The singers follow rit., cresc., Andante and the like.
- For practice, turn on the metronome next to the play buttons, choose Play → Before it starts → Count in one bar first, or slow playback down to 50–90% at the same pitch. None of this changes exported audio.
- File → Print opens the score in your PDF viewer, where you choose the printer.
- `Ctrl` + `P` exports a PDF that looks like the pages in the window. Export also has MusicXML for MuseScore, Sibelius, Dorico and other notation programs (choose `.mxl` for a much smaller file), and MIDI (all parts or just the piano) with tempo, loudness, pedal and lyrics for a DAW. Your original file is never changed.

- Parts can be added, removed, renamed and reordered (Score → Parts). Clefs can change at any bar. `V` switches to the second voice on the same staff.
- Tuplets of other sizes are under Marks → Tuplets. The Notes menu transposes a selection by an interval and respells accidentals (`J`); `R` repeats the selection. The Score menu inserts bars, changes barlines and starts new pages.
- `Ctrl` + `K` writes chord symbols such as C or Am7, and the app can also guess them from the notes. `Ctrl` + `F` finds and replaces lyrics.
- Tools → Add a piano reduction puts all voices on two piano staves for rehearsal.
- Swing: click Swing in Marks. From there eighth notes are played long-short until Straight. Voices, piano and metronome swing together; beats with triplets or sixteenths stay as written.
- With a MIDI keyboard, turn on Notes → Enter notes with a MIDI keyboard, choose a length and a rest, then play. Keys held together make a chord.
- Paste at double or half length: in the Edit menu. Moving notes by an interval can also keep the original notes, for example to add parallel thirds.
- Octave lines (8va, 8vb) are in Marks: select some notes, then click. The sound stays the same with far fewer ledger lines.
- Slides: select a note and click Slide in Marks. A line is drawn to the next note and the voices glide up or down to it (on the piano it is drawn only).
- Backing parts: select a passage and choose Lyrics → Fill in ooh, ah, mm… to sing it on one breath, again in every bar, or again on every note. `mm` is hummed with closed lips.
- Tools → Add breath marks puts them after punctuation and long notes, and the voices really breathe there. `Ctrl` + `A` selects the whole score.
- Right-click the score for the most used commands on that note, bar or mark.
- Can't find a command? Press `Ctrl` + `Shift` + `F`, type a few letters and press Enter.
- Score → Page setup can leave empty staves out of PDFs and pictures.
- Write the dynamics once: select the passage, then Notes → Copy dynamics to other parts.
- The transpose window works out the key that is easiest for all voices to reach.
- Sight-singing: View → Also show → Solfège writes movable-do syllables under every voice, in PDFs too.
- When a score has many parts, View → Show only some parts puts the others away; Sing along can show only
- In scores that also have SA or TB staves, staves that are empty for a whole line are hidden; View → Hide empty staves switches this. To hide a part in the whole score, right-click one of its notes; View → Show only some parts brings it back.
  your part and the piano. The parts put away are still sung and exported.
- View → Also show → Courtesy accidentals writes a bracketed reminder where a note changed in the bar before goes back.
  Notes → Change notes → Join or break the beam groups the selected eighth notes; again to separate them.
- Where the score says Solo one singer sings; at Tutti (or All) everybody joins again. Select some notes and
  choose Marks → One singer: Solo to add it. Set the number of singers of a part to 1 to hear a single voice.
- Spoken words: select notes and choose Marks → Spoken ×. Notes with × heads are spoken, not sung, also in
  scores from other programs.
- Select some bars, right-click and choose “Copy the selected bars as a picture” to paste them into a chat
  or a document. Only the selected parts are shown.
- Tools → Compare with another version lists the bars whose notes, words or dynamics changed. Click one to go there.
- Write chords on one staff, then choose Tools → Chord → Split chords across parts; the highest notes go to the top staff.
- Tools → Harmonize a melody writes the other three parts around a melody in any voice, either with the same words or as long held notes. Chord symbols on the score are followed; without them the chords are guessed from the melody. The result is a draft to edit.
- Tools → Write a piano accompaniment fills the empty piano bars from the chords, changing by section, as a ballad, broken chords or block chords.

Changes are played at once with a simple sound. A second or two after you stop writing, the piano and the voices (once downloaded) are rendered in the background, starting where you are writing, and each finished phrase replaces the simple sound. You can turn this off in the Play menu. You can also play and go on editing while **Sing** is working; what you changed is sung last. Lyric size, the space between words, verses, notes and staves are set in Score → Spacing and text size. Right-click the title and choose Title and credits… to set its font, the font of the credits, and whether “Words”, “Music” and “Arr.” are written in Chinese, in English or not at all.

## Rehearsing

- **Sing along** in the toolbar: choose your part. It stands out on the score while the others fade. Playback can make it louder, play only your part, or leave it out so that you sing it. You can slow down, loop some bars and hear the starting notes first.
- **Am I in tune?** (in the same window): put on headphones, press Start and sing your part with the others. The notes to sing move towards you and your voice is drawn as a line. The score shows which notes were in tune, sharp or flat, and you get a score and the bars to practise first. The sound is only used to find the pitch; it is not recorded or uploaded.
- **Practice pack** (Export): one MP3 and one PDF per part, with that part standing out, plus the full score as a PDF to print.
- **Practice web page** (Export): one HTML file to send to your singers. They need no app: in a browser they choose
  their part (Tenor 1 or Tenor 2 where it divides), sing along and get a score, show only their own staff, slow down without changing the pitch, repeat bars, hear their first note and
  set the volume of every part. On a phone, open it in the browser; previews inside chat apps may have no sound. The page switches
  between Chinese and English. Scoring needs the microphone, and the browser asks first. Some phones do not let a local file
  use it; use Chrome or Edge on a computer then.
- **Practice video** (Export): an MP4 in which the score follows the singing. The first time, FFmpeg is downloaded from PyPI (about 39 MB on Windows, 23 MB on a Mac).
- **Numbers** at the top of the window shows the voices in numbered notation (jianpu) and follows playback. Export → Numbers PDF or Numbers pictures saves it. Curves can be dragged (double-click puts one back) without changing the staff notation. Minor keys start from 6, and men's parts are written an octave higher, as usual in choir scores.
- View → Also show → How words are said writes pinyin under Chinese and IPA under English and Latin.
- `F8` lays the pages side by side and turns them like a book, in staff and in numbered notation. From the second page on there are page numbers in the top corners, also in PDFs, pictures and print.

## Mixing

- Every part has volume, mute, solo and a number of singers. The number only changes the loudness, so nothing has to be sung again.
- When a part divides into several staves and joins again later, the same people sing it throughout: Tenor 1 keeps its total while it is spread over several staves, and when only one tenor staff is left, all the tenors sing it. This is recognised when a score is opened; Tools → Divide the singers lets you choose which staves share their people.
- Scores with several parts on one staff (SA on one, TB on the other) can be sung as they are: the upper note goes to S, the lower one to A, a single note is sung by both, and a part with a rest stays silent. If the score also has Soprano and Alto staves, the same singers go on when the music moves to the SA staff, with the same head-count and voice. The app goes by the part's name, such as SA, S/A, TB or Tenor 1/2.
- To see more of the score, click “Hide bottom bar” in the lower right corner (or press `F9`); click it again to bring the bar back. View → Window layout can also hide just the quality row or the hint line. Meanwhile Space still plays, and Sing is in the Play menu.
- Light or dark: choose Light, Dark or Same as the system in the View menu. At first it follows your computer.
- The curve under each part is its loudness: click to add a point, drag it, right-click to delete it.
- The piano follows the pedal marks in the score. **Pedal** turns it on or off; without marks it changes with the harmony and lifts early in busy passages. This automatic pedal is drawn under the piano as a coloured dashed line; it is not written into the score or the PDF. Drag a dashed line sideways, or click it and press `Delete`, and the pedal is written in the score for you to edit. If the score has its own pedal marks, you can still choose Automatic under **…**. To write pedal yourself, select piano notes and use Marks → Add pedal line. **Human** adds the rise and fall of a real player without changing the score. The **…** beside it opens Piano options: rise and fall, contrast between sections, which hand stands out, timing, how long the pedal is held, and reverb. You can switch back and forth while the music plays. You can load your own SF2 piano sound.

## Good to know

- Opening `.mscz` files needs MuseScore on your computer. Without it, choose File → Export → MusicXML in MuseScore first. With MuseScore installed, Guitar Pro, Overture and capella files open as well. MIDI files (`.mid`) open without it.
- Repeats, endings, D.C., D.S., Fine and Coda are followed, and each time through a repeat uses its own verse.
- A part named Piano that has no lyrics is played as the accompaniment. Any other part without lyrics borrows the words sung by the other parts at the same time.
- Instruments without lyrics (violin, guitar, drums…) are not sung. With MuseScore on the computer they are played with its own instrument sounds; without it, with the piano sound, and drums are only shown.
- Fermatas, rit., accel., a tempo, cresc. and dim. are followed, and rolled chords and tremolos in the piano are played.
- Words in Latin letters can be read as English, as pinyin, church Latin, German or Italian (“Read Latin letters as” at the bottom of the window). The app guesses the first time you open a score.
- The pronunciation of English words missing from the dictionary, and of other languages, is a guess. The male singer is American and has a slight accent in Chinese.

## Voices and their terms

The voices are not part of this project. The app downloads them from their authors' pages:

| Voice | Author | Main terms |
| --- | --- | --- |
| [Qixuan 绮萱](https://github.com/yqzhishen/qixuan-diffsinger) (female) | 颜绮萱, YQ之神 and others | When you publish a piece, say that it is AI-generated and name “绮萱” and “DiffSinger” |
| [CHiAKi](https://huggingface.co/chiakic/chiaki-diffsinger) v1.8.2 (female, optional) | Suzukaze Chiaki | Commercial use allowed; credit “Vocal: CHiAKi (DiffSinger)”, see the [terms](https://chiaki.ch/en/character/chiaki) |
| [TIGER](https://github.com/spicytigermeat/tiger_diffsinger) (male) | tigermeat | Noncommercial use only |
| [PC-NSF-HiFiGAN](https://github.com/openvpi/vocoders) (vocoder used by Qixuan) | OpenVPI | CC BY-NC-SA 4.0, noncommercial use only |
| [YDP Grand Piano](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html) (default piano) | FreePats | CC BY 3.0, credit the source |

Read the full terms on the authors' pages before you use them. Pieces made with Qixuan or TIGER **cannot be used commercially**.

Practice videos are made with [FFmpeg](https://ffmpeg.org/) (GPL). It is not part of this app: after telling you, the app downloads it from the [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) package on PyPI and keeps it in its settings folder.

## Licence

Copyright (C) 2026 Woody (xinxinbawoody-hue)

The code is published under [PolyForm Noncommercial 1.0.0](LICENSE). You may use, study, change and share it for free, but **not for commercial purposes**. Keep the licence and the copyright line when you share it. The voices, vocoder, piano sound and other components keep their own licences. Versions published earlier under GPL-3.0 can still be used under GPL-3.0.

The [Chinese README](README.md) has more detail, including a list of the source files.
