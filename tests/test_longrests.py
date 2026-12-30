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


if __name__ == "__main__":
    unittest.main()
