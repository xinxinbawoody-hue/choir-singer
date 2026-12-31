"""分谱上连着休止的小节合成一条。"""
import unittest

from choir_singer import longrests, marks
from choir_singer.blank import HIGH, make
from choir_singer.document import Document
from choir_singer.engraving import Engraver
from choir_singer.paper import Paper
from choir_singer.spacing import Spacing


def score(parts=(("Soprano", HIGH),)):
    document = Document(make(parts, bars=12))
    first = lambda m: document.measure(0, m).find("note").get("id")
    for m in 0, 5:
        document.change(lambda d: d.write_note(first(m), "D", "whole", 0), document)
    return document


class LongRestsTest(unittest.TestCase):
    def test_which_bars(self):
        document = score()
        self.assertEqual(longrests.runs(document.parts[0]), [(1, 4), (6, 6)])
        document.change(lambda d: marks.set_rehearsal(d, (8, 0), "B") or [], document)      # 排练记号那里断开
        self.assertEqual(longrests.runs(document.parts[0]), [(1, 4), (6, 2), (8, 4)])

    def test_only_on_paper_and_only_for_one_part(self):
        engraver = Engraver()
        self.addCleanup(engraver.close)

        def bars(document, joined):
            look = Spacing().options + (("joined", joined),), "#000000", "#FFFFFF", (None, None), Paper().units
            kind, _, pages = engraver.wait_for(engraver.ask_print(document.xml, look))
            self.assertEqual(kind, "print")
            return sum(len(system.measures) for page, _ in pages for system in page.systems)
        one, two = score(), score((("Soprano", HIGH), ("Alto", HIGH)))
        self.assertEqual((bars(one, False), bars(one, True)), (12, 4))
        self.assertEqual((bars(two, False), bars(two, True)), (12, 12))


class CursorTest(unittest.TestCase):
    """光标走过整小节休止的地方，还有排练记号不压着速度。"""

    def test_silent_bars_begin_at_the_bar(self):
        from choir_singer.engraving import Page, System
        from choir_singer.playhead import trace
        page = Page(100, 100)
        system = System(0, 10, 0, 100)
        system.measures = [(0, 60), (60, 100)]
        page.systems, page.spots = [system], {"rest": (40, 5, 0), "note": (22, 5, 0), "alone": (80, 5, 0)}
        times = {"rest": [0], "note": [0], "alone": [2]}
        path = trace([page], times, silent={"rest", "alone"})
        self.assertEqual(path[0], (0, 0, 0, 22))         # 有音的听音的
        self.assertTrue(60 < path[1][3] < 64)
        self.assertEqual(trace([page], times)[1][3], 80)

    def test_rehearsal_mark_clears_a_long_tempo(self):
        from choir_singer.engraving import _over_tempo
        tempo = '<g id="t" class="tempo"><text x="100" y="2000" font-size="0px"><tspan font-size="400px">如歌地慢慢唱</tspan></text></g>'
        mark = '<g id="r" class="reh"><rect stroke-width="20" x="{x}" y="1800" height="500" width="470" /><text x="1" y="2170">A</text></g>'
        row = '<g id="s" class="system">' + tempo + mark
        moved = _over_tempo(row.format(x=1500))
        self.assertIn('y="1120" height="500"', moved)
        self.assertIn('y="1490">A', moved)
        self.assertEqual(_over_tempo(row.format(x=4000)), row.format(x=4000))

    def test_bar_number_beside_a_rehearsal_mark(self):
        from choir_singer.engraving import _numbered
        row = ('<g id="s" class="system"><g id="m" class="measure" data-n="{n}"><g class="staff"><path d="M500 900 L900 900" /></g>'
               '<g id="r" class="reh"><rect x="{x}" y="100" height="500" width="470" /><text>D</text></g></g></g>')
        self.assertIn('>31</tspan>', _numbered(row.format(n=31, x=520)))
        for n, x in ((31, 3000), (1, 520)):              # 不在行首，或者是第一小节
            self.assertEqual(_numbered(row.format(n=n, x=x)), row.format(n=n, x=x))


if __name__ == "__main__":
    unittest.main()
