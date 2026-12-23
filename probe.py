import pathlib, sys
sys.path.insert(0, "tests")
import tinysoundfont
from test_singing import tiny_soundfont
from choir_singer import piano
for folder in ("ascii dir", "钢琴谱"):
    p = pathlib.Path(folder) / "D274 V4.sf2"; p.parent.mkdir(exist_ok=True); p.write_bytes(tiny_soundfont())
    try: tinysoundfont.Synth().sfload(str(p.resolve())); r = "OK"
    except Exception as e: r = repr(e)[:80]
    o = piano._openable(str(p.resolve()))
    print("PROBE", folder.isascii(), "direct:", r, "| new:", o if isinstance(o, str) else type(o))
