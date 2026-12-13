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

    NOTES = str(ROOT / "examples" / "bakery" / "bakery-notes.md")

    def test_with_documents_the_flow_asks_one_question_then_stops_for_the_review(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            one = self.run_flow(d, "run", d, "--to", "fr", "--docs", self.NOTES, "--model-cmd", FAKE, "--name", "bakery")
            self.assertEqual(one.returncode, 0, one.stdout + one.stderr)
            self.assertIn("documents: 1 taken", one.stdout)
            self.assertIn("sheet: 2 things of the piece, from 1 document | still open: 1", one.stdout)
            self.assertIn("research: not done", one.stdout)  # nothing to look up, and no command that can search
            self.assertIn("STOP 1 of 2. 1 question for you", one.stdout)
            self.assertIn(" answer ", one.stdout)  # the command to answer is printed ready to paste
            page = (Path(d) / "QUESTIONS.md").read_text(encoding="utf-8")
            self.assertIn("**Q01 · Does the bakery have a French name for 'slow dough'?", page)
            self.assertIn("Line: 0:08, 0:16.", page)  # the question points at the lines of its sheet entry
            self.assertIn("**E01** · moon bread (heard as \"moon bred\")", page)
            self.assertNotIn("Documents that would help", page)  # not asked for when there is enough to read
            self.assertFalse((Path(d) / "bakery.fr.srt").exists())

            wrong = self.run_flow(d, "answer", d, "Q09", "x")
            self.assertIn("there is no Q09 to answer. The codes: Q01, E01, E02", wrong.stderr)
            both = self.run_flow(d, "answer", d, "Q01", "x", "--skip")
            self.assertIn("--skip skips every open question and takes no code", both.stderr)
            self.run_flow(d, "answer", d, "Q01", "I do not know.")
            said = self.run_flow(d, "answer", d, "Q01", "Yes, pâte lente.")
            self.assertIn("answered: Q01", said.stdout)
            self.assertIn("this replaces your earlier answer: I do not know.", said.stdout)
            self.assertIn("questions left: 0", said.stdout)
            answers = (Path(d) / "context" / "answers.md").read_text(encoding="utf-8")
            self.assertIn("Yes, pâte lente.", answers)
            self.assertNotIn("I do not know.", answers)

            two = self.run_flow(d, "run", d)  # the settings are remembered, and an answer is not a new document
            self.assertEqual(two.returncode, 0, two.stdout + two.stderr)
            self.assertNotIn("you brought more material", two.stdout)
            self.assertIn("with a source that is there (a document, your answer, a page): 2", two.stdout)
            self.assertIn("checks: PASS", two.stdout)
            self.assertIn("0 mismatches", two.stdout)
            self.assertIn("STOP 2 of 2", two.stdout)
            self.assertIn("The person's own answers", (Path(d) / "prompts" / "brief.prompt.md").read_text(encoding="utf-8"))
            review = (Path(d) / "REVIEW.md").read_text(encoding="utf-8")
            self.assertIn("**R01** · a word that the two transcripts hear differently", review)
            self.assertIn("a line that one transcript has and the other does not", review)
            self.assertNotIn("Terms to confirm", review)  # one form from the notes, one from the answer: nothing to ask
            self.assertNotIn("<work>", review)  # every command on the page is ready for this folder
            self.assertIn(f"resolve {d} R01", review)
            self.assertTrue((Path(d) / "bakery.fr.srt").read_text(encoding="utf-8").startswith("1\n00:00:"))

            self.assertTrue((Path(d) / "brief.md").read_text(encoding="utf-8").startswith("What it is"))
            self.assertIn("moon bread", (Path(d) / "bakery.en.srt").read_text(encoding="utf-8"))  # the caption, put right
            late = self.run_flow(d, "answer", d, "E01", "It is written Moon Bread.")
            self.assertIn("the lines are already written, so this answer changes nothing by itself", late.stdout)
            asked = re.search(r"\*\*(R\d\d)\*\* · a line the supervising read questions", review).group(1)
            took = self.run_flow(d, "resolve", d, asked, "--accept")
            self.assertIn("resolved: " + asked, took.stdout)
            self.assertIn("A SHORTER LINE", (Path(d) / "passages.json").read_text(encoding="utf-8"))
            both = self.run_flow(d, "resolve", d, "R01", "--said", "x", "--remove")
            self.assertIn("give one kind of answer", both.stderr)
            none = self.run_flow(d, "resolve", d, "R99")
            self.assertEqual(none.returncode, 1)
            self.assertIn("not on the review page", none.stdout)
            said = self.run_flow(d, "resolve", d, "R01", "--said", "It is called moon bread.")
            self.assertIn("lines to write again: 1", said.stdout)
            self.assertIn("resolved: R01 · a word that the two transcripts hear differently", said.stdout)
            done = self.run_flow(d, "resolve", d, "--rest")
            self.assertIn("open items left: 0", done.stdout)
            again = self.run_flow(d, "run", d)
            self.assertIn("0 lines to listen to, 0 terms to confirm", again.stdout)
            self.assertIn("Done. No item is open.", again.stdout)
            self.assertIn("Nothing is open.", (Path(d) / "REVIEW.md").read_text(encoding="utf-8"))

    def test_an_answer_outlives_new_documents_and_is_not_asked_again(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            self.run_flow(d, "run", d, "--to", "fr", "--model-cmd", FAKE, "--research-cmd", "none")
            self.run_flow(d, "answer", d, "Q01", "Yes, pâte lente.")
            self.run_flow(d, "answer", d, "E01", "It is written Moon Bread.")
            more = self.run_flow(d, "run", d, "--docs", self.NOTES)
            self.assertIn("you brought more material", more.stdout)
            page = (Path(d) / "QUESTIONS.md").read_text(encoding="utf-8")
            self.assertNotIn("slow dough'? Is", page.split("## What the flow knows")[0])  # answered: not asked again
            answers = (Path(d) / "context" / "answers.md").read_text(encoding="utf-8")
            self.assertIn("Yes, pâte lente.", answers)
            self.assertIn("It is written Moon Bread.", answers)
            self.run_flow(d, "run", d, "--no-questions")
            late = self.run_flow(d, "run", d, "--docs", str(ROOT / "README.md"))
            self.assertIn("this run does not read the new document", late.stdout)

    def test_a_line_without_the_glossary_form_is_an_item_and_never_done(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            self.run_flow(d, "run", d, "--to", "fr", "--docs", self.NOTES, "--no-questions", "--model-cmd", FAKE)
            review = (Path(d) / "REVIEW.md").read_text(encoding="utf-8")
            code = re.search(r"\*\*(G\d\d)\*\* · the term \"slow dough\"", review).group(1)
            form = self.run_flow(d, "resolve", d, code, "--form", "PATE DOUCE")
            self.assertEqual(form.returncode, 0, form.stdout + form.stderr)
            asked = re.search(r"\*\*(R\d\d)\*\* · a line the supervising read questions", review).group(1)
            self.run_flow(d, "resolve", d, asked, "--accept")  # the suggested line has no moon bread in it
            self.run_flow(d, "resolve", d, "--rest")
            again = self.run_flow(d, "run", d)
            self.assertEqual(again.returncode, 1)
            self.assertIn("checks: FAIL", again.stdout)
            self.assertNotIn("Done.", again.stdout)
            self.assertIn("PATE DOUCE", (Path(d) / next(f.name for f in Path(d).glob("*.fr.srt"))).read_text(encoding="utf-8"))
            page = (Path(d) / "REVIEW.md").read_text(encoding="utf-8")
            item = re.search(r"\*\*(R\d\d)\*\* · a line without the glossary's form \"PAIN DE LUNE\"", page).group(1)
            plain = self.run_flow(d, "resolve", d, item)
            self.assertIn("give the line with --line", plain.stderr)
            self.run_flow(d, "resolve", d, item, "--line", "LE PAIN DE LUNE.")
            done = self.run_flow(d, "run", d)
            self.assertIn("Done. No item is open.", done.stdout)

    def test_a_research_answer_that_cannot_be_read_does_not_stop_the_flow(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            one = self.run_flow(d, "run", d, "--to", "fr", "--model-cmd", FAKE, "--research-cmd", FAKE + " --garbage")
            self.assertEqual(one.returncode, 0, one.stdout + one.stderr)
            self.assertIn("research: not done: the answer of the research command could not be read", one.stdout)
            self.assertIn("STOP 1 of 2", one.stdout)
            two = self.run_flow(d, "run", d, "--research-cmd", FAKE)  # a command that works, given later, is used
            self.assertIn("a research command was given after the step was skipped", two.stdout)
            self.assertIn("research: 2 searches | 1 finding", two.stdout)

    def test_documents_worth_finding_are_named_once_even_with_no_question(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            one = self.run_flow(d, "run", d, "--to", "fr", "--model-cmd", FAKE + " --only-documents")
            self.assertIn("STOP 1 of 2. No question for you. 1 document would help", one.stdout)
            self.assertIn("D01 · The bakery's own list of its breads", one.stdout)
            two = self.run_flow(d, "run", d)
            self.assertIn("STOP 2 of 2", two.stdout)

    def test_the_review_shows_what_was_answered_about_a_line_at_the_first_stop(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            p = {"id": 1, "start": 1.0, "end": 3.0, "source": "Thank you.", "target": "MERCI.", "caption": "Thank you.",
                 "flag": "only one transcript has this line", "note": "", "naive": "THANK YOU.", "naive_conf": 0.2,
                 "conf": 0.2, "doubt": "", "p": 0.2}
            subflow.save(work / "answers.json", [{"code": "Q01", "about": "Is anything said at the end?",
                                                  "answer": "No, only music.", "passages": [1]}])
            cfg = {"src": "en", "to": "fr"}
            subflow.write_review(work, cfg, "a talk", [p], subflow.review_items(work, cfg, [p], []), [])
            page = (work / "REVIEW.md").read_text(encoding="utf-8")
            self.assertIn('At the first stop you answered "No, only music." to: Is anything said at the end?', page)

    def test_commands_out_of_order_say_what_to_do(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            early = self.run_flow(d, "answer", d, "--skip")
            self.assertIn("there are no questions yet", early.stderr)
            self.assertFalse((Path(d) / "questions.json").exists())
            self.assertIn("there is no review yet", self.run_flow(d, "resolve", d, "R01").stderr)

    def test_documents_are_taken_once_and_two_of_one_name_are_both_kept(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d) / "work"
            work.mkdir()
            for side in ("a", "b"):
                (Path(d) / side).mkdir()
                (Path(d) / side / "notes.md").write_text(f"notes of {side}", encoding="utf-8")
            (Path(d) / "a" / "whisper.json").write_text("{}", encoding="utf-8")
            notes = str(Path(d) / "a" / "notes.md")
            subflow.take_docs(work, [notes, notes, str(Path(d) / "a"), str(Path(d) / "b")])
            kept = sorted(f.name for f in (work / "context").iterdir())
            self.assertEqual(kept, ["b-notes.md", "notes.md"])  # no double, no overwrite, no data file from a folder

    def test_without_documents_the_flow_searches_then_asks_and_names_a_document(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            one = self.run_flow(d, "run", d, "--to", "fr", "--model-cmd", FAKE, "--research-cmd", FAKE)
            self.assertEqual(one.returncode, 0, one.stdout + one.stderr)
            self.assertIn("still open: 2 | of those, to look up: 1", one.stdout)
            self.assertIn("research: 2 searches | 1 finding", one.stdout)  # the finding with no page is dropped
            self.assertIn("entries settled: 1", one.stdout)
            found = (Path(d) / "found" / "research.md").read_text(encoding="utf-8")
            self.assertIn("https://example.org/bakery/breads", found)
            page = (Path(d) / "QUESTIONS.md").read_text(encoding="utf-8")
            self.assertIn("searched the web (2 searches, 1 finding)", page)
            self.assertIn("1 question is left for you", page)  # the search settled the other one
            self.assertIn("slow dough", page)
            self.assertIn("**D01 · The bakery's own list of its breads", page)

            self.run_flow(d, "run", d, "--docs", self.NOTES)  # more material: everything is read again
            again = self.run_flow(d, "run", d)
            self.assertIn("STOP 1 of 2", again.stdout)
            self.assertNotIn("**D01", (Path(d) / "QUESTIONS.md").read_text(encoding="utf-8"))
            on = self.run_flow(d, "run", d, "--no-questions")
            self.assertIn("STOP 2 of 2", on.stdout)

    def test_a_model_that_cannot_search_is_not_believed(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            one = self.run_flow(d, "run", d, "--to", "fr", "--model-cmd", FAKE, "--research-cmd", FAKE + " --no-web")
            self.assertIn("research: not done: the research command has no tool to search the web", one.stdout)
            self.assertIn("did not search the web", (Path(d) / "QUESTIONS.md").read_text(encoding="utf-8"))
            self.assertFalse((Path(d) / "found" / "research.md").exists())

    def test_without_a_language_it_writes_captions_in_the_language_spoken(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            done = self.run_flow(d, "run", d, "--no-questions", "--model-cmd", FAKE, "--name", "bakery")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
            self.assertIn("language spoken, as the speech model heard it: en", done.stdout)
            self.assertIn("checks: PASS", done.stdout)
            self.assertEqual(sorted(f.name for f in Path(d).glob("*.srt")), ["bakery.en.srt"])
            self.assertIn("| Caption |", (Path(d) / "REVIEW.md").read_text(encoding="utf-8"))

    def test_a_role_without_a_model_waits_for_an_answer_file(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            done = self.run_flow(d, "run", d, "--to", "fr", "--bulk-cmd", FAKE)
            self.assertIn("first pass: 7 of 7 passages", done.stdout)
            self.assertIn("sheet.answer.txt", done.stdout)  # the lead has no command: its request waits in a file

    def test_a_wrong_path_or_folder_is_said_before_anything_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            bad = self.run_flow(d, "run", d, "--video", "/no/such/talk.mp4")
            self.assertIn("no such file: /no/such/talk.mp4", bad.stderr)
            self.assertFalse((Path(d) / "flow.json").exists())
            none = self.run_flow(d, "run", str(Path(d) / "nope"))
            self.assertIn("there is no work folder", none.stderr)
            self.assertFalse((Path(d) / "nope").exists())

    def test_a_typed_caption_that_the_line_follows_needs_no_person(self):
        p = {"id": 1, "start": 1, "note": "'waited' / 'weighed it'", "flag": "", "target": "x",
             "caption": "Only when people have weighed it does it join what we know."}
        self.assertEqual(subflow.follows(p), "captions")
        self.assertEqual(subflow.settled_by_captions({"captions": "typed by a person"}, [p]), [p])
        self.assertEqual(subflow.settled_by_captions({"captions": "automatic"}, [p]), [])
        p["caption"] = "Only when people have waited does it join what we know."
        self.assertEqual(subflow.follows(p), "speech")
        self.assertEqual(subflow.settled_by_captions({"captions": "typed by a person"}, [p]), [])

    def test_an_origin_is_kept_only_when_its_source_is_there(self):
        with tempfile.TemporaryDirectory() as d:
            work = Path(d)
            (work / "context").mkdir()
            (work / "context" / "notes.md").write_text("moon bread: pain de lune", encoding="utf-8")
            subflow.save(work / "research.json", {"searched": 1, "findings": [{"source": "https://example.org/breads"}]})
            keep = lambda origin: "to confirm" not in subflow.checked_origin(work, {}, origin)
            self.assertTrue(keep("notes.md"))
            self.assertTrue(keep("https://example.org/breads"))
            self.assertFalse(keep("Brief"))                      # the flow's own writing is no source
            self.assertFalse(keep("press-kit.pdf"))              # a document nobody gave
            self.assertFalse(keep("https://example.org/other"))  # a page the research did not open
            self.assertFalse(keep("the person's answer"))        # nobody answered anything
            self.assertEqual(subflow.checked_origin(work, {}, "Brief"), "model's choice, to confirm (it named: Brief)")

    def test_a_docx_and_a_web_page_are_read_as_text(self):
        import zipfile
        with tempfile.TemporaryDirectory() as d:
            doc = Path(d) / "notes.docx"
            with zipfile.ZipFile(doc, "w") as z:
                z.writestr("word/document.xml", "<w:document><w:p><w:t>Moon bread</w:t></w:p><w:p><w:t>R&amp;D</w:t></w:p></w:document>")
            page = Path(d) / "page.html"
            page.write_text("<html><style>p{}</style><body><p>The night bakery</p><script>x()</script></body></html>", encoding="utf-8")
            self.assertEqual(subflow.as_text(doc), "Moon bread\nR&D")
            self.assertEqual(subflow.as_text(page), "The night bakery")
            self.assertIsNone(subflow.as_text(Path(d) / "film.mov"))

    def test_a_translation_that_ignores_the_glossary_fails_the_build(self):
        with tempfile.TemporaryDirectory() as d:
            self.copy(d)
            done = self.run_flow(d, "run", d, "--to", "fr", "--docs", self.NOTES, "--no-questions",
                                 "--model-cmd", FAKE + " --break-glossary")
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("expected 'PAIN DE LUNE'", done.stdout)


if __name__ == "__main__":
    unittest.main()
