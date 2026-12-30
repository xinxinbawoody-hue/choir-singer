"""随机地写音、写休止符、改长短，看每个小节是不是正好写满，延音线两头是不是都在。"""
import random
import unittest
from fractions import Fraction

from choir_singer import blank
from choir_singer.document import VALUES, Document, EditError, pitch_of
from choir_singer.signatures import set_time


class WritingTest(unittest.TestCase):
    def setUp(self):
        self.r = random.Random(7)

    def new(self, meter, bars=3):
        self.bar = Fraction(4 * meter[0], meter[1])
        return Document(blank.make(blank.KINDS["男声四部"], bars=bars, meter=meter))

    def events(self, d):
        """第一个声部的每个音：(从第几拍起, 几拍长, 音)。"""
        found, m = [], 0
        while (measure := d.measure(0, m)) is not None:
            unit = d.divisions(0, m)
            found += [(m * self.bar + Fraction(e.start, unit), Fraction(e.length, unit), e) for e in d.events(measure, "1")]
            m += 1
        self.assertEqual(sum(length for _, length, _ in found), m * self.bar)
        return found

    def ties(self, event, kind):
        return {pitch_of(n) for n in event.notes if any(t.get("type") == kind for t in n.findall("tie"))}

    def length(self):
        value, dots = self.r.choice(["whole", "half", "quarter", "eighth", "16th"]), self.r.choice([0, 0, 1])
        return value, dots, VALUES[value] * (2 - Fraction(1, 2 ** dots))

    def test_one_after_another(self):
        """一个一个往后写，长音过几条小节线都一样长。"""
        for meter in (4, 4), (6, 8), (3, 4), (5, 8):
            for _ in range(4):
                d, now, wanted, last = self.new(meter), Fraction(0), [], None
                at = d.measure(0, 0).find("note").get("id")
                for _ in range(12):
                    if last:
                        tail, at = d.after(last)
                        if at is None:
                            d.change(d.add_measure, tail)
                            at = d.around(tail, 1)
                    value, dots, length = self.length()
                    if self.r.random() < .3:
                        last, = d.change(d.write_rest, at, value, dots)
                        now = min(now + length, (now // self.bar + 1) * self.bar)
                    else:
                        last, = d.change(d.write_note, at, self.r.choice("CDEFGAB"), value, dots)
                        wanted.append((now, length))
                        now += length
                found = []
                for start, length, event in self.events(d):
                    if not event.rest and self.ties(event, "stop"):
                        found[-1] = found[-1][0], found[-1][1] + length
                    elif not event.rest:
                        found.append((start, length))
                self.assertEqual(found, wanted)

    def test_anywhere(self):
        """在中间随便改，不会留下半截延音线。"""
        for meter in (4, 4), (6, 8), (5, 8):
            d = self.new(meter)
            for _ in range(80):
                _, _, event = self.r.choice(self.events(d))
                name, (value, dots, _) = event.notes[0].get("id"), self.length()
                do = self.r.choice([lambda: d.write_note(name, self.r.choice("CDE"), value, dots), lambda: d.write_rest(name, value, dots),
                                    lambda: d.set_length(name, value, dots), lambda: d.hold(name, value, dots), lambda: d.tie([name]),
                                    lambda: d.add_above(name, "G"), lambda: d.delete([name]), lambda: d.triplet(name)])
                try:
                    d.change(do)
                except EditError:
                    continue
                events = [event for *_, event in self.events(d)]
                for event, following in zip(events, events[1:]):
                    self.assertEqual(self.ties(event, "start"), self.ties(following, "stop"))

    def test_new_time_signature_in_the_middle(self):
        """只换中间几小节的拍号：后面补了休止符，过小节线的长音两头都不再连着。"""
        d = self.new((4, 4), 8)
        at, tied = d.measure(0, 0).find("note").get("id"), lambda: {t.get("type") for n in d.notes.values() for t in n.findall("tie")}
        for letter in "CDEFG":
            made, = d.change(d.write_note, at, letter, "whole", 1)
            at = d.after(made)[1]
        self.assertEqual(tied(), {"start", "stop"})
        d.change(lambda: set_time(d, d.measure(0, 1).find("note").get("id"), 3, 4, 4))
        for name, note in d.notes.items():
            for kind, step, other in ("start", 1, "stop"), ("stop", -1, "start"):
                if any(t.get("type") == kind for t in note.findall("tie")):
                    self.assertIn(pitch_of(note), self.ties(d.event(d.around(name, step))[3], other))


if __name__ == "__main__":
    unittest.main()
