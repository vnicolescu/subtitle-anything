"""Run with: python3 -m unittest discover -s tests"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import subflow  # noqa: E402

FAKE = f"{sys.executable} {ROOT / 'tests' / 'fake_model.py'}"

AUTO_VTT = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000 align:start position:0%
 
we<00:00:01.300><c> bake</c><00:00:01.600><c> moon</c><00:00:01.900><c> bread</c>

00:00:03.000 --> 00:00:03.010 align:start position:0%
we bake moon bread
 

00:00:03.010 --> 00:00:05.000 align:start position:0%
we bake moon bread
every<00:00:03.400><c> night</c>
"""

TYPED_VTT = """WEBVTT

00:00:01.000 --> 00:00:03.000
We bake moon bread

00:00:03.000 --> 00:00:05.000
every night.
"""


def words(text, start=0.0, step=0.4):
    return [{"word": w, "start": round(start + i * step, 2), "end": round(start + (i + 1) * step - 0.05, 2)}
            for i, w in enumerate(text.split())]


class Transcripts(unittest.TestCase):
    def test_auto_captions_give_each_word_once_with_its_time(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "c.vtt").write_text(AUTO_VTT, encoding="utf-8")
            got = subflow.vtt_words(Path(d) / "c.vtt")
        self.assertEqual([w["word"] for w in got], ["we", "bake", "moon", "bread", "every", "night"])
        self.assertEqual(got[2]["start"], 1.6)

    def test_typed_captions_spread_words_over_the_cue(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "c.vtt").write_text(TYPED_VTT, encoding="utf-8")
            got = subflow.vtt_words(Path(d) / "c.vtt")
        self.assertEqual(len(got), 6)
        self.assertAlmostEqual(got[1]["start"], 1.5)

    def test_passages_end_at_a_sentence_or_a_pause(self):
        ws = words("We bake at night. The oven is old") + words("and warm.", start=20)
        got = subflow.cut_passages(ws)
        self.assertEqual([p["source"] for p in got], ["We bake at night.", "The oven is old", "and warm."])


class Compare(unittest.TestCase):
    def setUp(self):
        self.main = words("We bake moon bred every night. Thank you for watching. The oven is old.")
        self.other = words("we bake moon bread every night") + words("the oven is old", start=4.0)
        self.passages = subflow.cut_passages(self.main)
        self.partner, self.diffs = subflow.align(self.main, self.other)

    def test_an_invented_line_is_flagged(self):
        first, last = self.passages[1]["words"]
        share, heard = subflow.agreement(first, last, self.main, self.other, self.partner)
        self.assertEqual(share, 0.0)

    def test_one_misheard_word_is_listed_not_flagged(self):
        first, last = self.passages[0]["words"]
        share, _ = subflow.agreement(first, last, self.main, self.other, self.partner)
        self.assertGreaterEqual(share, subflow.AGREE)
        self.assertIn("'bred' / 'bread'", subflow.small_differences(first, last, self.main, self.other, self.diffs))

    def test_a_repeated_line_cannot_borrow_its_neighbours_words(self):
        main = words("What could science become? And what could science become if we tried?")
        other = words("and what could science become if we tried")
        partner, _ = subflow.align(main, other)
        ps = subflow.cut_passages(main)
        shares = [subflow.agreement(*p["words"], main, other, partner)[0] for p in ps]
        self.assertLess(min(shares), subflow.AGREE)


class Layout(unittest.TestCase):
    def test_every_piece_fits_two_lines(self):
        text = ("Suppose a conclusion rests on ten steps in a row, and each step is ninety-five percent sure, "
                "then the conclusion as a whole is only about sixty percent sure, which is not much.")
        for piece in subflow.chunks(text):
            lines = subflow.two_lines(piece).split("\n")
            self.assertLessEqual(len(lines), 2)
            self.assertTrue(all(len(l) <= subflow.MAX_LINE for l in lines))

    def test_two_speakers_are_never_split(self):
        text = "– Is the oven still warm from last night, do you think?\n– Always."
        self.assertEqual(subflow.chunks(text), [text])

    def test_subtitles_do_not_overlap(self):
        ps = [{"start": 0.0, "end": 1.0, "target": "A long enough line to need more time than it has."},
              {"start": 1.1, "end": 3.0, "target": "Next."}]
        subs = subflow.lay_out(ps, [], "target")
        self.assertLessEqual(subs[0][1], subs[1][0])


    def test_a_short_word_before_the_next_line_starts_earlier(self):
        ps = [{"start": 0.0, "end": 2.0, "target": "First."},
              {"start": 6.0, "end": 6.2, "target": "Right."},
              {"start": 6.2, "end": 9.0, "target": "And then the next line begins at once."}]
        subs = subflow.lay_out(ps, [], "target")
        self.assertGreaterEqual(subs[1][1] - subs[1][0], 1.0)
        self.assertLessEqual(subs[1][1], subs[2][0])


class Glossary(unittest.TestCase):
    G = [{"source_pattern": r"\bclaims?\b", "target": "afirmație", "target_pattern": r"afirma[țt]i\w*"}]

    def check(self, target):
        lines = []
        bad = subflow.glossary_check([{"start": 1, "source": "Two claims.", "target": target}], [], self.G, lines)
        return bad

    def test_an_inflected_form_passes(self):
        self.assertEqual(self.check("Două afirmații."), 0)

    def test_another_word_for_the_term_fails(self):
        self.assertEqual(self.check("Două susțineri."), 1)

    def test_a_term_with_an_empty_target_can_never_pass(self):
        g = [{"source_pattern": r"claims?", "target": ""}]
        bad = subflow.glossary_check([{"start": 1, "source": "Two claims.", "target": "Anything."}], [], g, [])
        self.assertEqual(bad, 1)


class ModelStep(unittest.TestCase):
    def test_without_a_command_the_prompt_waits_for_an_answer_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(subflow.ask(d, "x", "prompt one", None))
            (Path(d) / "prompts" / "x.answer.txt").write_text("[1]", encoding="utf-8")
            self.assertEqual(subflow.ask(d, "x", "prompt one", None), "[1]")
            # a changed prompt must not reuse the old answer
            self.assertIsNone(subflow.ask(d, "x", "prompt two", None))

    def test_an_answer_that_cannot_be_read_is_set_aside(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "prompts").mkdir()
            afile = Path(d) / "prompts" / "x.answer.txt"
            afile.write_text("I could not do that.", encoding="utf-8")
            with self.assertRaises(SystemExit):
                subflow.answer_list(d, "x", "I could not do that.")
            self.assertFalse(afile.exists())
            self.assertTrue((Path(d) / "prompts" / "x.answer.bad.txt").exists())

    def test_json_is_found_inside_a_wrapped_answer(self):
        self.assertEqual(subflow.json_in('Sure:\n```json\n[{"id": 1}]\n```\n'), [{"id": 1}])


class Guide(unittest.TestCase):
    def test_a_link_opens_the_video_a_few_seconds_before_the_line(self):
        cfg = {"video": "https://www.youtube.com/watch?v=abcdefghijk&feature=share"}
        self.assertEqual(subflow.link(cfg, 181.4), "https://www.youtube.com/watch?v=abcdefghijk&t=176s")
        self.assertEqual(subflow.link({"video": "https://youtu.be/abcdefghijk"}, 2), "https://www.youtube.com/watch?v=abcdefghijk&t=0s")
        self.assertEqual(subflow.link({"video": "https://vimeo.com/123456789"}, 65), "https://vimeo.com/123456789#t=60s")
        self.assertEqual(subflow.at({"video": "https://example.org/a/talk"}, 181.4), "3:01")

    def test_a_local_file_is_linked_at_its_second_when_a_browser_plays_it(self):
        self.assertTrue(subflow.link({"video": "/tmp/a talk.mp4"}, 65).endswith("/a%20talk.mp4#t=60"))
        self.assertEqual(subflow.link({"video": "/tmp/talk.mkv"}, 65), "")

    def test_captions_in_srt_are_read_like_the_platforms(self):
        with tempfile.TemporaryDirectory() as d:
            srt = Path(d) / "mine.srt"
            srt.write_text("1\n00:00:01,000 --> 00:00:03,000\nWelcome to the night bakery.\n\n"
                           "2\n00:00:04,000 --> 00:00:06,000\nOur loaf is the moon bread.\n", encoding="utf-8")
            cfg = {}
            subflow.take_captions(srt, Path(d), cfg)
            words = subflow.vtt_words(Path(d) / "captions.vtt")
            self.assertEqual([w["word"] for w in words][:2], ["Welcome", "to"])
            self.assertEqual(len(words), 11)
            self.assertEqual(words[5]["start"], 4.0)

    def test_a_role_has_its_own_model_or_the_common_one(self):
        cfg = {"model_cmd": "any", "lead_cmd": "strong"}
        self.assertEqual([subflow.cmd_for(cfg, r) for r in ("lead", "interpret", "bulk")], ["strong", "any", "any"])

    def test_without_a_second_language_the_task_is_captions(self):
        self.assertEqual(subflow.task_of({"src": "en"})["mode"], "caption")
        self.assertEqual(subflow.task_of({"src": "en", "to": "en"})["mode"], "caption")
        self.assertEqual(subflow.task_of({"src": "en", "to": "fr"})["dst"], "fr")

    def test_a_number_as_a_word_is_not_a_difference_worth_a_listen(self):
        self.assertTrue(subflow.harmless("30", "thirty"))
        self.assertTrue(subflow.harmless("judgment", "judgement"))
        self.assertFalse(subflow.harmless("waited", "weighed it"))

    def test_confidence_is_lowered_by_what_the_script_measured(self):
        self.assertEqual(subflow.confidence({"naive_conf": 0.9, "flag": "x"}), 0.2)
        self.assertEqual(subflow.confidence({"naive_conf": 0.9, "note": "x"}), 0.6)
        self.assertEqual(subflow.confidence({"naive_conf": 0.9, "p": 0.3}), 0.4)
        self.assertEqual(subflow.confidence({"naive_conf": 0.9}), 0.9)

    def test_the_graph_has_a_low_block_where_a_passage_is_unsure(self):
        ps = [{"start": 0, "end": 290, "naive_conf": 1.0}, {"start": 290, "end": 300, "naive_conf": 0.0}]
        line = subflow.graph(ps, "naive_conf").split("\n")[0]
        self.assertEqual(line[0], "█")
        self.assertEqual(line[-1], "▁")


class EndToEnd(unittest.TestCase):
    """The whole flow on the invented bakery sample, with the stand-in model."""

    def run_flow(self, work, *args):
        return subprocess.run([sys.executable, str(ROOT / "subflow.py"), *args], capture_output=True, text=True)

    def copy(self, d):
        for name in ("captions.vtt", "whisper.json"):
            (Path(d) / name).write_text((ROOT / "examples" / "bakery" / name).read_text(encoding="utf-8"),
                                        encoding="utf-8")

    def bring_context(self, d):
        (Path(d) / "context").mkdir(exist_ok=True)
        (Path(d) / "context" / "bakery-notes.md").write_text(
            (ROOT / "examples" / "bakery" / "bakery-notes.md").read_text(encoding="utf-8"), encoding="utf-8")

    def test_the_flow_stops_for_context_then_for_the_review(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            one = self.run_flow(d, "run", d, "--to", "fr", "--model-cmd", FAKE, "--name", "bakery")
            self.assertEqual(one.returncode, 0, one.stdout + one.stderr)
            self.assertIn("STOP 1 of 2", one.stdout)
            gaps = (Path(d) / "GAPS.md").read_text(encoding="utf-8")
            self.assertIn("C01 · The bakery's own list", gaps)
            self.assertIn("moon bred", gaps)
            self.assertFalse((Path(d) / "bakery.fr.srt").exists())

            self.bring_context(d)
            two = self.run_flow(d, "run", d, "--name", "bakery")  # the settings are remembered
            self.assertEqual(two.returncode, 0, two.stdout + two.stderr)
            self.assertIn("result: PASS", two.stdout)
            self.assertIn("0 mismatches", two.stdout)
            self.assertIn("STOP 2 of 2", two.stdout)
            review = (Path(d) / "REVIEW.md").read_text(encoding="utf-8")
            self.assertIn("**R01** · a word that the two transcripts hear differently", review)
            self.assertIn("a line that one transcript has and the other does not", review)
            self.assertIn("**G01** · the term", review)
            self.assertTrue((Path(d) / "bakery.fr.srt").read_text(encoding="utf-8").startswith("1\n00:00:"))

            self.assertTrue((Path(d) / "brief.md").read_text(encoding="utf-8").startswith("What it is"))
            self.assertIn("moon bread", (Path(d) / "bakery.en.srt").read_text(encoding="utf-8"))  # the caption, put right
            asked = re.search(r"\*\*(R\d\d)\*\* · a line the supervising read questions", review).group(1)
            took = self.run_flow(d, "resolve", d, asked, "--accept")
            self.assertIn("resolved: " + asked, took.stdout)
            self.assertIn("A SHORTER LINE", subprocess.run([sys.executable, "-c", "import json,sys;print(json.load(open(sys.argv[1])))",
                          str(Path(d) / "passages.json")], capture_output=True, text=True).stdout)
            said = self.run_flow(d, "resolve", d, "R01", "--said", "It is called moon bread.")
            self.assertIn("lines to translate again: 1", said.stdout)
            self.assertIn("resolved: R01 · a word that the two transcripts hear differently", said.stdout)
            form = self.run_flow(d, "resolve", d, "G01", "--form", "PATE DOUCE")
            self.assertEqual(form.returncode, 0, form.stdout + form.stderr)
            done = self.run_flow(d, "resolve", d, "--rest")
            self.assertIn("open items left: 0", done.stdout)
            again = self.run_flow(d, "run", d)
            self.assertIn("0 lines to listen to, 0 terms to confirm", again.stdout)
            self.assertIn("Done. No item is open.", again.stdout)
            self.assertIn("PATE DOUCE", (Path(d) / "bakery.fr.srt").read_text(encoding="utf-8"))

    def test_without_a_language_it_writes_captions_in_the_language_spoken(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            done = self.run_flow(d, "run", d, "--no-context", "--model-cmd", FAKE, "--name", "bakery")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("language spoken, as the speech model heard it: en", done.stdout)
            self.assertIn("result: PASS", done.stdout)
            self.assertEqual(sorted(f.name for f in Path(d).glob("*.srt")), ["bakery.en.srt"])
            self.assertIn("| Caption |", (Path(d) / "REVIEW.md").read_text(encoding="utf-8"))

    def test_a_role_without_a_model_waits_for_an_answer_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            done = self.run_flow(d, "run", d, "--to", "fr", "--bulk-cmd", FAKE)
            self.assertIn("first pass: 7 of 7 passages", done.stdout)
            self.assertIn("gaps.answer.txt", done.stdout)  # the lead has no command: its request waits in a file

    def test_a_translation_that_ignores_the_glossary_fails_the_build(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            self.bring_context(d)
            done = self.run_flow(d, "run", d, "--to", "fr", "--model-cmd", FAKE + " --break-glossary")
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("expected 'PAIN DE LUNE'", done.stdout)


if __name__ == "__main__":
    unittest.main()
