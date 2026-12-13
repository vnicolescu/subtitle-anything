#!/usr/bin/env python3
"""Subtitles for a YouTube video, translated with the vocabulary of the project behind it.

Give it a link. It stops twice, each time with a page for a person:

    python3 subflow.py run work --url https://youtu.be/... --to ro

    1. captions and a second transcript      -> passages.json (where the two disagree is flagged)
    2. a first pass, with no knowledge       -> a translation, and how sure the model is of each line
    3. GAPS.md                               -> STOP: what the first pass could not know, and what to bring
    4. the glossary, from what you brought   -> glossary.json
    5. the educated pass                     -> the translation
    6. two .srt files, a receipt, REVIEW.md  -> STOP: the lines to listen to, each with a link to its second

Run the same command again after each stop. Every step is also a command of its own.

Standard library only. The outside tools are optional and named where used:
yt-dlp (captions and audio), whisper (the second transcript), any language model.
"""
import argparse
import difflib
import json
import math
import re
import shlex
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

MAX_LINE = 42      # characters per subtitle line
MAX_CPS = 20.0     # characters per second a viewer can read
MIN_DUR = 1.2      # seconds a subtitle stays at least
GAP = 0.08         # seconds between two subtitles
AGREE = 0.75       # word agreement of the two transcripts below which a passage is flagged
BATCH = 40         # passages per request to the model
UNSURE = 0.7       # confidence below which a line is shown to a person
LEAD = 5           # seconds a link starts before its line


# ---------------------------------------------------------------- small helpers

def load(path, default=None):
    path = Path(path)
    if not path.exists():
        if default is not None:
            return default
        sys.exit(f"missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def stamp(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def clock(t):
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def norm(word):
    """A word without case, accents and punctuation, for comparing two transcripts."""
    word = unicodedata.normalize("NFKD", word.lower())
    return "".join(c for c in word if c.isalnum())


def run(cmd, **kw):
    print("  $", " ".join(shlex.quote(str(c)) for c in cmd))
    return subprocess.run(cmd, **kw)


# ---------------------------------------------------------------- step 1: fetch

def settings(a):
    """The work folder and its settings. What a command line gives is kept in flow.json for the next call."""
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    cfg = load(work / "flow.json", default={})
    for key in ("url", "src", "to", "model_cmd", "context_chars", "name"):
        value = getattr(a, key, None)
        if value:
            cfg[key] = value
    extra = getattr(a, "context", None)
    if extra:
        cfg["context"] = [str(Path(p).resolve()) for p in extra]
    cfg.setdefault("src", "en")
    cfg.setdefault("context_chars", 20000)
    save(work / "flow.json", cfg)
    return work, cfg


def need(cfg, key, flag):
    if not cfg.get(key):
        sys.exit(f"this step needs {flag} (given once, it is kept in flow.json)")
    return cfg[key]


def video_id(url):
    m = re.search(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([\w-]{11})", url or "")
    return m.group(1) if m else None


def link(cfg, t):
    """A link that opens the video a few seconds before a line, so the ear has a run-up."""
    vid = video_id(cfg.get("url"))
    return f"https://www.youtube.com/watch?v={vid}&t={max(0, int(t) - LEAD)}s" if vid else ""


def at(cfg, t):
    """A time as a person reads it; a link to that second when the video is on YouTube."""
    url = link(cfg, t)
    return f"[{clock(t)}]({url})" if url else clock(t)


# ---------------------------------------------------------------- step 1: captions, audio, a second transcript

def step_fetch(work, cfg, whisper_model="turbo", no_whisper=False):
    src = need(cfg, "url", "--url (a video link, or a local file)")
    lang = cfg["src"]
    audio = work / "audio.m4a"
    if re.match(r"https?://", src):
        if not shutil.which("yt-dlp"):
            sys.exit("a link needs yt-dlp (https://github.com/yt-dlp/yt-dlp)")
        # captions a person uploaded are taken first; if there are none, the automatic ones
        run(["yt-dlp", "-q", "--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs",
             "--sub-langs", lang, "--sub-format", "vtt", "-o", str(work / "yt"), src])
        got = sorted(work.glob("yt*.vtt"))
        if got:
            got[0].replace(work / "captions.vtt")
            for extra in got[1:]:
                extra.unlink()
            auto = "<c>" in (work / "captions.vtt").read_text(encoding="utf-8")
            cfg["captions"] = "automatic" if auto else "typed by a person"
            print(f"captions.vtt: the platform's captions ({cfg['captions']})")
        else:
            cfg["captions"] = "none"
            print(f"the platform has no captions in '{lang}'")
        save(work / "flow.json", cfg)
        if not audio.exists() and not no_whisper:
            run(["yt-dlp", "-q", "--no-playlist", "-f", "bestaudio[ext=m4a]/bestaudio", "-o", str(audio), src])
    else:
        if not shutil.which("ffmpeg"):
            sys.exit("a local file needs ffmpeg")
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-c:a", "aac", str(audio)])
    if no_whisper:
        return
    if not shutil.which("whisper"):
        print("whisper is not installed: there is no second transcript, so nothing can be compared. "
              "Put a whisper.json here by other means, or go on with the captions alone.")
        return
    # without the text before it as a prompt, the model cannot fall into repeating one phrase over music
    run(["whisper", str(audio), "--model", whisper_model, "--language", lang, "--word_timestamps", "True",
         "--condition_on_previous_text", "False", "--output_format", "json", "--output_dir", str(work),
         "--verbose", "False"])
    out = work / "audio.json"
    if out.exists():
        out.replace(work / "whisper.json")
        print("whisper.json: the second transcript, with a time for every word")


# ---------------------------------------------------------------- step 2: passages

TAG = re.compile(r"<(\d+):(\d\d):(\d\d)\.(\d{3})>")
CUE = re.compile(r"(\d+):(\d\d):(\d\d)\.(\d{3}) --> (\d+):(\d\d):(\d\d)\.(\d{3})")


def secs(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def vtt_words(path):
    """Words with times from a WebVTT file.

    Automatic captions repeat each line while it scrolls. The new words of a cue
    are on the line that carries inline time tags; only those are taken. A file
    without inline tags (captions typed by a person) gives each cue's words the
    cue's time, spread evenly.
    """
    text = Path(path).read_text(encoding="utf-8")
    words, tagged = [], "<c>" in text
    seen_plain = None
    for block in re.split(r"\n\n+", text.replace("\r\n", "\n")):  # a line holding one space is not a break
        m = CUE.search(block)
        if not m:
            continue
        start, end = secs(*m.groups()[:4]), secs(*m.groups()[4:])
        lines = block[m.end():].split("\n")[1:]
        if tagged:
            for line in lines:
                if not TAG.search(line):
                    continue
                t = start
                for piece in re.split(r"(<\d+:\d\d:\d\d\.\d{3}>)", line):
                    tm = TAG.fullmatch(piece)
                    if tm:
                        t = secs(*tm.groups())
                        continue
                    for w in re.sub(r"<[^>]+>", "", piece).split():
                        words.append({"word": w, "start": t, "end": t})
        else:
            plain = " ".join(re.sub(r"<[^>]+>", "", l) for l in lines).split()
            if plain == seen_plain or not plain:
                continue
            seen_plain = plain
            step = (end - start) / len(plain)
            for i, w in enumerate(plain):
                words.append({"word": w, "start": start + i * step, "end": start + (i + 1) * step})
    for a, b in zip(words, words[1:]):
        if a["end"] <= a["start"]:
            a["end"] = max(a["start"], min(b["start"], a["start"] + 1.0))
    return words


def whisper_words(path):
    out = []
    for seg in load(path)["segments"]:
        for w in seg.get("words", []):
            out.append({"word": w["word"].strip(), "start": w["start"], "end": w["end"],
                        "p": w.get("probability", 1.0)})
    return out


def cut_passages(words, max_len=170, max_gap=1.2, max_dur=14.0):
    """Group words into passages: a sentence, or a part of one at a pause."""
    out, cur = [], []

    def close():
        if cur:
            out.append({"start": round(cur[0]["start"], 2), "end": round(cur[-1]["end"], 2),
                        "source": " ".join(w["word"] for w in cur),
                        "words": [cur[0]["i"], cur[-1]["i"]]})
            cur.clear()

    for i, w in enumerate(words):
        w = dict(w, i=i)
        if cur:
            length = sum(len(x["word"]) + 1 for x in cur)
            if (w["start"] - cur[-1]["end"] > max_gap or length + len(w["word"]) > max_len
                    or w["end"] - cur[0]["start"] > max_dur):
                close()
        cur.append(w)
        if re.search(r"[.?!…][\"”')\]]?$", w["word"]):
            close()
    close()
    return out


def align(main, other):
    """Mark which words of the main transcript the other transcript also has, in order.

    One alignment over the whole video, so a line that one transcript repeats or
    invents cannot borrow the words of its neighbour.
    """
    mine = [norm(w["word"]) for w in main]
    theirs = [norm(w["word"]) for w in other]
    sm = difflib.SequenceMatcher(a=mine, b=theirs, autojunk=False)
    partner = [None] * len(main)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            if mine[blk.a + k] and abs(main[blk.a + k]["start"] - other[blk.b + k]["start"]) < 5.0:
                partner[blk.a + k] = blk.b + k
    diffs = [(i1, i2, j1, j2) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]
    return partner, diffs


def small_differences(first, last, main, other, diffs):
    """Where the two transcripts differ inside a passage that mostly agrees: 'main / other' pairs."""
    out = []
    for i1, i2, j1, j2 in diffs:
        if i1 > last or i2 <= first and not (i1 == i2 and first < i1 <= last):
            continue
        if i1 == i2 and not (first < i1 <= last):
            continue
        a = " ".join(w["word"] for w in main[max(i1, first):min(i2, last + 1)])
        b = " ".join(w["word"] for w in other[j1:j2])
        if norm(a) != norm(b) and not harmless(a, b):
            out.append(f"'{a or '(nothing)'}' / '{b or '(nothing)'}'")
    return "; ".join(out)


def agreement(first, last, main, other, partner):
    """Share of a passage's words found in the other transcript, and what the other one has there."""
    idx = [i for i in range(first, last + 1) if norm(main[i]["word"])]
    if not idx:
        return 1.0, ""
    hit = [partner[i] for i in idx if partner[i] is not None]
    t0, t1 = main[first]["start"] - 0.4, main[last]["end"] + 0.4
    heard = " ".join(w["word"] for w in other if t0 <= w["start"] <= t1)
    return len(hit) / len(idx), heard or "(nothing at this time)"


def harmless(a, b):
    """A difference that is a number written as a word, or a spelling variant."""
    if re.search(r"\d", a + b):
        return True
    return difflib.SequenceMatcher(a=norm(a), b=norm(b)).ratio() >= 0.9


def step_passages(work, cfg):
    have_w, have_c = (work / "whisper.json").exists(), (work / "captions.vtt").exists()
    if not (have_w or have_c):
        sys.exit("no transcript in the work folder: the video has no captions and whisper did not run")
    main = whisper_words(work / "whisper.json") if have_w else vtt_words(work / "captions.vtt")
    other = vtt_words(work / "captions.vtt") if (have_w and have_c) else None
    passages = cut_passages(main)
    partner, diffs = align(main, other) if other is not None else (None, None)
    flagged = noted = 0
    for i, p in enumerate(passages, 1):
        first, last = p.pop("words")
        probs = [w["p"] for w in main[first:last + 1] if "p" in w]
        p.update(id=i, flag="", note="", p=round(sum(probs) / len(probs), 2) if probs else 1.0,
                 naive="", naive_conf=None, doubt="", kind="", target="", conf=None, target_doubt="")
        if other is None:
            continue
        share, heard = agreement(first, last, main, other, partner)
        if share < AGREE:
            p["flag"] = f"the two transcripts agree on {share:.0%} of the words; the other one has: {heard}"
            flagged += 1
        else:
            p["note"] = small_differences(first, last, main, other, diffs)
            noted += bool(p["note"])
    save(work / "words.json", main)
    save(work / "passages.json", passages)
    basis = "whisper, compared with the captions" if other is not None else (
        "whisper alone: nothing to compare with" if have_w else "the captions alone: nothing to compare with")
    print(f"passages: {len(passages)} | basis: {basis} | flagged: {flagged} | with a word that differs: {noted}")
    if other is None:
        print("  with one transcript no passage can be flagged by comparison")


# ---------------------------------------------------------------- the model steps

def ask(work, name, prompt, model_cmd):
    """Get the answer to a prompt, from a command or from a file a person or an agent fills.

    The prompt goes to prompts/<name>.prompt.md. With --model-cmd the command gets the
    prompt on standard input and its output is kept as prompts/<name>.answer.txt. Without
    it, the step stops and says which file to fill; run the step again and it reads the file.
    """
    folder = Path(work) / "prompts"
    folder.mkdir(exist_ok=True)
    pfile, afile = folder / f"{name}.prompt.md", folder / f"{name}.answer.txt"
    old = pfile.read_text(encoding="utf-8") if pfile.exists() else None
    if old != prompt:
        pfile.write_text(prompt, encoding="utf-8")
        if afile.exists():
            afile.unlink()  # the answer belonged to another prompt
            print(f"  the prompt changed, so the old answer was removed: {afile.name}")
    if afile.exists():
        return afile.read_text(encoding="utf-8")
    if not model_cmd:
        print(f"  prompt written: {pfile}\n  put the answer in: {afile}\n  then run this step again")
        return None
    done = subprocess.run(shlex.split(model_cmd), input=prompt, capture_output=True, text=True)
    if done.returncode != 0 or not done.stdout.strip():
        said = (done.stderr.strip() or done.stdout.strip())[:400]
        sys.exit(f"the model command failed (exit {done.returncode}): {said}")
    afile.write_text(done.stdout, encoding="utf-8")
    return done.stdout


def json_in(text):
    """The first JSON array in a model's answer, which may wrap it in words or a code fence."""
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < start:
        raise ValueError("no JSON array in the answer")
    return json.loads(text[start:end + 1])


def answer_list(work, name, answer):
    """The answer as a list of objects. An answer that cannot be read is set aside, so the next run asks again."""
    try:
        rows = json_in(answer)
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError("the JSON is not a list of objects")
        return rows
    except ValueError as err:  # json.JSONDecodeError is a ValueError
        afile = Path(work) / "prompts" / f"{name}.answer.txt"
        afile.replace(afile.with_suffix(".bad.txt"))
        sys.exit(f"the answer to {name} cannot be read ({err}). It was moved to {afile.with_suffix('.bad.txt').name}; "
                 "run the step again to ask again.")


def context_files(work, cfg):
    """What the person brought: every text file in work/context/, and the files named with --context."""
    files = sorted(p for p in (work / "context").glob("*") if p.suffix.lower() in (".md", ".txt", ".srt", ".vtt", ".json"))
    return files + [Path(p) for p in cfg.get("context", [])]


def read_context(work, cfg):
    parts = []
    for p in context_files(work, cfg):
        body = p.read_text(encoding="utf-8", errors="replace")
        parts.append(f"### {p.name}\n\n{body[:int(cfg['context_chars'])]}")
    return "\n\n".join(parts)


def confidence(p, key="naive_conf"):
    """How sure the flow is of a passage, from 0 to 1: the model's own figure, lowered by what the script measured."""
    c = p.get(key)
    c = 1.0 if c is None else float(c)
    if p.get("flag"):
        c = min(c, 0.2)       # the two transcripts disagree on the line
    elif p.get("note"):
        c = min(c, 0.6)       # they disagree on a word
    if p.get("p", 1.0) < 0.5:
        c = min(c, 0.4)       # the speech model itself was unsure of the words
    return max(0.0, min(1.0, c))


def graph(passages, key):
    """Confidence over the length of the video as one line of blocks: a low block is a place to look."""
    if not passages:
        return ""
    end = max(p["end"] for p in passages)
    n = min(60, max(10, math.ceil(end / 30)))
    cells = []
    for i in range(n):
        a, b = end * i / n, end * (i + 1) / n
        inside = [confidence(p, key) for p in passages if p["start"] < b and p["end"] > a]
        cells.append("▁▂▃▄▅▆▇█"[round(min(inside) * 7)] if inside else "·")
    return "".join(cells) + f"\n0:00{' ' * max(1, n - 4 - len(clock(end)))}{clock(end)}"


def label(p, n=7):
    """A plain name for a passage: its time and its first words."""
    words = p["source"].replace("\n", " ").split()
    return f"{clock(p['start'])} \"{' '.join(words[:n])}{'…' if len(words) > n else ''}\""


FIRST_PROMPT = """You translate the subtitles of a video from {src} into {dst}, without any knowledge of the project behind it.

This is a first pass. Its purpose is to find what you cannot know. Translate each passage as well as
the passage and its neighbours allow, and say how sure you are.

For each passage give:
  "target":     the translation: natural spoken {dst}, as short as the meaning allows
  "confidence": a number from 0 to 1. 1 means the passage is clear and you know how to render every
                word. Lower it when a word looks misheard, when a name or a coined term has no form
                you can be sure of, when a word has two senses and the passage does not decide, when
                the sentence does not make sense as transcribed, or when it leans on something the
                viewer is expected to know and you do not
  "doubt":      below 0.7 only: one plain sentence in English that names the word or phrase and what is unclear
  "kind":       below 0.7 only, one of: "name", "coined term", "title", "sense of a word",
                "garbled speech", "reference"

Do not guess silently. A confident wrong line is the failure this pass exists to prevent.
Keep one passage per id. Answer with one JSON array and nothing else:
[{{"id": 1, "target": "...", "confidence": 0.9, "doubt": "", "kind": ""}}, ...]

## The passages before these (for continuity only)

{before}

## Passages to translate

{batch}
"""

GAPS_PROMPT = """A video was transcribed and translated from {src} into {dst} with no knowledge of the project behind it.
Below is the transcript, then the passages where the translator or the transcripts were unsure.

Say what material would resolve the unsure passages. The person who reads your answer may not know what a
translator needs, so ask for specific things and say why each helps. Work through these kinds, and leave
a kind out when nothing in the transcript calls for it:

  "subject"      what the piece is about, in the words its makers use
  "plot"         the order of events or the argument, where a passage depends on what came before
  "people"       who speaks and who is named: the spelling of each name, and their role
  "backgrounds"  what a named person or place is known for, where a passage alludes to it
  "terms"        names, titles and coined words: their written form, and their form in {dst} if one exists
  "public"       public material on the piece that is likely to exist: a description, a statement, a press
                 text, a programme note, a web page, a paper, an earlier translation
  "unpublished"  documents that are not published and would settle passages: a script, a shot list,
                 a transcript the makers corrected, notes of the author
  "question"     a direct question about one passage that a person who knows the piece answers in a line

Answer with one JSON array and nothing else. Each element:
  "kind":      one of the eight words above
  "ask":       what to bring or to answer, in one plain sentence
  "why":       which uncertainty it resolves, in one plain sentence
  "passages":  the ids of the unsure passages it would settle

## Transcript

{transcript}

## Unsure passages

{unsure}
"""

GLOSSARY_PROMPT = """You prepare the translation of a video's subtitles from {src} into {dst}.

Below are documents of the project behind the video, then the transcript of the video, then the
doubts of a first translation made without the documents.
List the vocabulary that is specific to this video and this project: names of people,
places and works, titles, terms the project coined, and ordinary words that the project
uses in a fixed sense. Leave out common words that any translator renders well alone.
Keep only terms that occur in the transcript, or that a transcription could have misheard.

For each term decide the one form it takes in {dst}. If a document gives that form in {dst},
word for word, take it and name the document as the origin. If no document gives a {dst} form,
choose one and write the origin as "model's choice, to confirm", even when a document uses the
term in {src}. A name that stays as it is in {dst} is still listed, with the same form on both sides.

Answer with one JSON array and nothing else. Each element:
  "source_pattern": a regular expression (Python) that finds the term in the {src}
                    transcript, with its inflected forms and likely mishearings
  "target":         the form in {dst}, as it reads in a dictionary
  "target_pattern": a regular expression that finds every inflected form of the target
                    in a {dst} sentence (for a language that does not inflect, the form itself)
  "origin":         the document's name, or "model's choice, to confirm"

## Documents of the project

{context}

## Transcript

{transcript}

## Doubts of the first pass

{doubts}
"""

TRANSLATE_PROMPT = """You translate the subtitles of a video from {src} into {dst}.

Rules:
1. Translate each passage for a viewer who reads it in the time the speaker takes to say it:
   natural spoken {dst}, as short as the meaning allows, nothing added, nothing explained.
2. Use the glossary without exception: where a passage has a glossary term, the translation
   has the glossary's target form (inflected as {dst} grammar asks).
3. The documents tell you what the video is about. Use them to choose the right sense of a
   word. Do not copy from them into a passage.
4. Where the transcript has an obvious mishearing of a glossary term or a name, translate
   what the speaker meant.
5. A line break inside a passage marks two speakers. Keep the break.
6. Keep one passage per id. Do not merge, split or skip passages.
7. Each passage comes with the doubt of a first pass that had no documents. Say how sure you
   are now: "confidence" from 0 to 1, and below 0.7 a "doubt" in one plain English sentence that names
   what the documents did not settle.

Answer with one JSON array and nothing else:
[{{"id": 1, "target": "...", "confidence": 0.95, "doubt": ""}}, ...]

## Documents of the project

{context}

## Glossary ({src} term -> {dst} form)

{glossary}

## The passages before these, already translated (for continuity only)

{before}

## Passages to translate

{batch}
"""

KINDS = [("subject", "The subject"), ("plot", "The plot, or the order of the argument"),
         ("people", "The people: who speaks and who is named"), ("backgrounds", "Their backgrounds"),
         ("terms", "Names, titles and coined words"), ("public", "Public material on the piece"),
         ("unpublished", "Documents that are not published"), ("question", "Direct questions")]


def number(value, default=None):
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default


def in_batches(work, cfg, passages, name, todo, make_prompt, take):
    """Send the passages still to do, one batch after the other, and keep each answer as it comes."""
    waiting = 0
    for n in range(0, len(todo), BATCH):
        batch = todo[n:n + BATCH]
        first = passages.index(batch[0])
        step = f"{name}-{batch[0]['id']:04d}"
        answer = ask(work, step, make_prompt(batch, passages[max(0, first - 4):first]), cfg.get("model_cmd"))
        if answer is None:  # later batches wait: each prompt carries the lines done before it
            waiting = -(-(len(todo) - n) // BATCH)
            break
        got = {}
        for r in answer_list(work, step, answer):
            if str(r.get("id", "")).strip().isdigit() and isinstance(r.get("target"), str) and r["target"].strip():
                got[int(r["id"])] = r
        for p in batch:
            if p["id"] in got:
                take(p, got[p["id"]])
        save(work / "passages.json", passages)
    return waiting


def step_first(work, cfg):
    """The first pass: a translation with no knowledge of the project, and how sure the model is of each line."""
    src, dst = cfg["src"], need(cfg, "to", "--to (the language of the translation)")
    passages = load(work / "passages.json")

    def prompt(batch, before):
        return FIRST_PROMPT.format(
            src=src, dst=dst, before="\n".join(f"{p['source']} => {p['naive']}" for p in before if p["naive"]) or "(none)",
            batch=json.dumps([{"id": p["id"], "source": p["source"]} for p in batch], ensure_ascii=False, indent=1))

    def take(p, r):
        p["naive"] = r["target"].strip()
        p["naive_conf"] = number(r.get("confidence"), 0.5)
        p["doubt"], p["kind"] = str(r.get("doubt") or "").strip(), str(r.get("kind") or "").strip()

    waiting = in_batches(work, cfg, passages, "first", [p for p in passages if not p["naive"]], prompt, take)
    done = sum(1 for p in passages if p["naive"])
    unsure = sum(1 for p in passages if p["naive"] and confidence(p) < UNSURE)
    print(f"first pass: {done} of {len(passages)} passages | unsure (under {UNSURE}): {unsure}"
          + (f" | batches still to answer, one at a time: {waiting}" if waiting else ""))
    return waiting == 0 and done == len(passages)


def unsure_lines(passages, key="naive_conf", doubt="doubt"):
    out = []
    for p in passages:
        if confidence(p, key) < UNSURE:
            why = p.get(doubt) or p.get("flag") or (p.get("note") and f"the transcripts differ: {p['note']}") or \
                "the speech model was unsure of the words"
            out.append(f"- id {p['id']} at {clock(p['start'])} (confidence {confidence(p, key):.2f}): "
                       f"{p['source']!r}: {why}")
    return "\n".join(out)


def step_gaps(work, cfg):
    """From the doubts of the first pass: what a person could bring that would settle them."""
    passages = load(work / "passages.json")
    unsure = unsure_lines(passages)
    if not unsure:
        save(work / "gaps.json", [])
        write_gaps(work, cfg, passages, [])
        print("gaps: the first pass was sure of every passage; nothing is asked for")
        return True
    prompt = GAPS_PROMPT.format(src=cfg["src"], dst=cfg["to"], unsure=unsure,
                                transcript="\n".join(f"[{p['id']}] {p['source']}" for p in passages))
    answer = ask(work, "gaps", prompt, cfg.get("model_cmd"))
    if answer is None:
        return False
    known, gaps = {k for k, _ in KINDS}, []
    for r in answer_list(work, "gaps", answer):
        if not str(r.get("ask") or "").strip():
            continue
        ids = [int(i) for i in r.get("passages") or [] if str(i).isdigit()]
        gaps.append({"kind": r.get("kind") if r.get("kind") in known else "question",
                     "ask": str(r["ask"]).strip(), "why": str(r.get("why") or "").strip(), "passages": ids})
    order = [k for k, _ in KINDS]
    gaps.sort(key=lambda g: order.index(g["kind"]))
    for i, g in enumerate(gaps, 1):
        g["code"] = f"C{i:02d}"
    save(work / "gaps.json", gaps)
    write_gaps(work, cfg, passages, gaps)
    print(f"gaps: {len(gaps)} things asked for (GAPS.md)")
    return True


def write_gaps(work, cfg, passages, gaps):
    by_id = {p["id"]: p for p in passages}
    unsure = [p for p in passages if confidence(p) < UNSURE]
    out = ["# What the first pass could not know", "",
           f"The video was transcribed and translated once with no knowledge of the project behind it. "
           f"{len(unsure)} of {len(passages)} passages came out unsure. This page says what would settle them.", "",
           "## Confidence over the video", "",
           "One block for each stretch of the video, at the lowest confidence in it. A low block is a place "
           "where the first pass did not know.", "", "```", graph(passages, "naive_conf"), "```", ""]
    if gaps:
        out += ["## What would help", "",
                "Each item has a code and says what it is. You do not need all of them: bring what you have."]
        for kind, title in KINDS:
            rows = [g for g in gaps if g["kind"] == kind]
            if not rows:
                continue
            out += ["", f"### {title}", ""]
            for g in rows:
                where = ", ".join(at(cfg, by_id[i]["start"]) for i in g["passages"] if i in by_id)
                out.append(f"- **{g['code']} · {g['ask']}** {g['why']}" + (f" Passages: {where}." if where else ""))
        out.append("")
    if unsure:
        out += ["## The unsure passages", "",
                f"Each time is a link that starts {LEAD} seconds before the line." if link(cfg, 0) else "",
                "", "| Time | What is said | First translation | Confidence | The doubt |", "|---|---|---|---|---|"]
        cell = lambda s: str(s).replace("\n", " / ").replace("|", "\\|")
        for p in unsure:
            why = p["doubt"] or p["flag"] or (p["note"] and f"the transcripts differ: {p['note']}") or \
                "the speech model was unsure of the words"
            out.append(f"| {at(cfg, p['start'])} | {cell(p['source'])} | {cell(p['naive'])} | "
                       f"{confidence(p):.2f} | {cell(why)} |")
        out.append("")
    out += ["## How to answer", "",
            "1. Put what you have into the folder `context/` beside this page, as text files: a statement, "
            "a description, a script, a web page saved as text, your own notes.",
            "2. Or talk. Answer the items by their code and their name, in any order, and save what you "
            "said as `context/notes.md`. A dictation that switches languages mishears names: spell them.",
            "3. Run the same command again. With nothing to bring, run it with `--no-context`.", ""]
    (work / "GAPS.md").write_text("\n".join(out), encoding="utf-8")


def step_glossary(work, cfg, force=False):
    passages = load(work / "passages.json")
    if (work / "glossary.json").exists() and not force:
        sys.exit("glossary.json exists and may hold a person's corrections: use --force to replace it")
    prompt = GLOSSARY_PROMPT.format(src=cfg["src"], dst=need(cfg, "to", "--to"),
                                    context=read_context(work, cfg) or "(none given)",
                                    transcript="\n".join(p["source"] for p in passages),
                                    doubts=unsure_lines(passages) or "(none)")
    answer = ask(work, "glossary", prompt, cfg.get("model_cmd"))
    if answer is None:
        return False
    terms, bad = [], 0
    for t in answer_list(work, "glossary", answer):
        try:
            if not str(t["target"]).strip() or not t["source_pattern"]:
                raise KeyError("empty")
            re.compile(t["source_pattern"]), re.compile(t.get("target_pattern") or re.escape(t["target"]))
        except (re.error, KeyError, TypeError):
            bad += 1
            continue
        t.setdefault("target_pattern", re.escape(t["target"]))
        t.setdefault("origin", "model's choice, to confirm")
        terms.append(t)
    save(work / "glossary.json", terms)
    confirm = sum(1 for t in terms if "to confirm" in t["origin"])
    print(f"glossary: {len(terms)} terms | origin named as a document: {len(terms) - confirm} | "
          f"the model's choice, to confirm: {confirm} | dropped (empty or broken): {bad}")
    return True


def step_translate(work, cfg, force=False):
    """The educated pass: the same passages, now with the documents and the glossary."""
    src, dst = cfg["src"], need(cfg, "to", "--to")
    passages = load(work / "passages.json")
    glossary = load(work / "glossary.json", default=[])
    gloss = "\n".join(f"- /{t['source_pattern']}/ -> {t['target']}" for t in glossary) or "(empty)"
    context = read_context(work, cfg) or "(none given)"

    def prompt(batch, before):
        rows = [{"id": p["id"], "source": p["source"], **({"first_pass_doubt": p["doubt"]} if p.get("doubt") else {})}
                for p in batch]
        return TRANSLATE_PROMPT.format(
            src=src, dst=dst, context=context, glossary=gloss,
            before="\n".join(f"{p['source']} => {p['target']}" for p in before if p["target"]) or "(none)",
            batch=json.dumps(rows, ensure_ascii=False, indent=1))

    def take(p, r):
        p["target"] = r["target"].strip()
        p["conf"] = number(r.get("confidence"), 1.0 if "confidence" not in r else 0.5)
        p["target_doubt"] = str(r.get("doubt") or "").strip()

    todo = [p for p in passages if not p["target"] or force]
    waiting = in_batches(work, cfg, passages, "translate", todo, prompt, take)
    done = sum(1 for p in passages if p["target"])
    print(f"educated pass: {done} of {len(passages)} passages"
          + (f" | batches still to answer, one at a time: {waiting}" if waiting else ""))
    return waiting == 0 and done == len(passages)


# ---------------------------------------------------------------- step 6: build, check, review

def two_lines(text):
    if "\n" in text or len(text) <= MAX_LINE:
        return text
    best, best_score = None, None
    for m in re.finditer(r"\s", text):
        p = m.start()
        a, b = text[:p], text[p + 1:]
        if len(a) > MAX_LINE or len(b) > MAX_LINE:
            continue
        score = abs(len(a) - len(b)) - (8 if a[-1] in ",.;:?!…”" else 0)
        if best_score is None or score < best_score:
            best, best_score = p, score
    return text if best is None else text[:best] + "\n" + text[best + 1:]


def fits(text):
    return all(len(l) <= MAX_LINE for l in two_lines(text).split("\n"))


def chunks(text):
    """Split a passage into pieces of at most two lines, each cut at the best break."""
    if "\n" in text or fits(text):
        return [text]
    n = max(2, -(-len(text) // (2 * MAX_LINE)))
    while n <= len(text):
        out, rest = [], text
        for i in range(n, 1, -1):
            ideal = len(rest) / i
            best, best_score = None, None
            for m in re.finditer(r"\s", rest):
                p = m.start()
                if p > 2 * MAX_LINE:
                    break
                prev = rest[p - 1]
                bonus = 30 if prev in ".?!”" else 14 if prev in ",;:…" else 0
                score = abs(p - ideal) - bonus
                if best_score is None or score < best_score:
                    best, best_score = p, score
            if best is None:  # one word longer than a subtitle
                break
            out.append(rest[:best])
            rest = rest[best + 1:]
        out.append(rest)
        if all(fits(c) for c in out):
            return out
        n += 1
    return [text]


def time_at(words, start, end, frac):
    """The time at which the speaker has said `frac` of the passage.

    Uses the word times inside the passage, so a pause in the middle of a long
    sentence stays a pause. Falls back to a straight line.
    """
    ws = [w for w in words if w["start"] >= start - 0.3 and w["end"] <= end + 0.3]
    if len(ws) < 4:
        return start + frac * (end - start)
    total = sum(len(w["word"]) for w in ws)
    acc, target = 0, frac * total
    for w in ws:
        n = len(w["word"])
        if acc + n >= target:
            inner = (target - acc) / n if n else 0
            return min(end, max(start, w["start"] + inner * (w["end"] - w["start"])))
        acc += n
    return end


def lay_out(passages, words, key, cards=()):
    subs = []
    for c in cards:  # text on screen, not spoken: spread evenly over the time the card shows
        parts = chunks(c[key])
        total, acc = sum(len(p) for p in parts), 0
        for p in parts:
            a = c["start"] + (c["end"] - c["start"]) * acc / total
            acc += len(p)
            subs.append([a, c["start"] + (c["end"] - c["start"]) * acc / total, two_lines(p)])
    for cue in passages:
        start, end, text = cue["start"], cue["end"], cue[key]
        if not text:
            continue
        parts = chunks(text)
        total = sum(len(p) for p in parts)

        def cut(at):
            rows, acc = [], 0
            for p in parts:
                a = at(acc / total)
                acc += len(p)
                rows.append([a, at(acc / total), two_lines(p)])
            return rows

        rows = cut(lambda f: time_at(words, start, end, f))
        # where the word times squeeze a piece, share the passage's time evenly
        if any(len(p) / max(0.01, r[1] - r[0]) > MAX_CPS * 1.15 for p, r in zip(parts, rows)):
            rows = cut(lambda f: start + f * (end - start))
        subs += rows
    subs.sort(key=lambda s: s[0])
    # give a short or fast subtitle more time, out of the silence that follows it
    for i, s in enumerate(subs):
        nxt = subs[i + 1][0] if i + 1 < len(subs) else s[1] + 3
        need = max(MIN_DUR, len(s[2].replace("\n", " ")) / MAX_CPS)
        if s[1] - s[0] < need:
            s[1] = min(s[0] + need, nxt - GAP, s[1] + 2.5)
        s[1] = max(s[0] + 0.05, min(s[1], nxt - GAP))
    # a short word right before the next line cannot stay longer: let it start earlier, in the silence before it
    for i, s in enumerate(subs):
        need = max(MIN_DUR, len(s[2].replace("\n", " ")) / MAX_CPS)
        if s[1] - s[0] < need:
            floor = subs[i - 1][1] + GAP if i else 0.0
            s[0] = min(s[0], max(floor, s[1] - need))
    return subs


def measure(subs, label, lines):
    long_lines = [s for s in subs if any(len(l) > MAX_LINE for l in s[2].split("\n"))]
    three = [s for s in subs if s[2].count("\n") > 1]
    fast = [s for s in subs if len(s[2].replace("\n", " ")) / (s[1] - s[0]) > MAX_CPS + 0.05]
    short = [s for s in subs if s[1] - s[0] < 1.0]
    overlap = [1 for a, b in zip(subs, subs[1:]) if a[1] > b[0]]
    lines.append(f"{label}: {len(subs)} subtitles | lines over {MAX_LINE} chars: {len(long_lines)} | "
                 f"over two lines: {len(three)} | faster than {MAX_CPS:.0f} chars/s: {len(fast)} | "
                 f"under 1 s: {len(short)} | overlaps: {len(overlap)}")
    for s in fast + [x for x in long_lines if x not in fast]:
        lines.append(f"    {stamp(s[0])}  {len(s[2].replace(chr(10), ' ')) / (s[1] - s[0]):.1f} c/s  {s[2]!r}")
    if any(len(l) > MAX_LINE for s in long_lines for l in s[2].split("\n")) and long_lines:
        lines.append(f"    a line over {MAX_LINE} characters is a passage with a line break (two speakers) or one "
                     "very long word: shorten it in passages.json, or make it two passages")
    return len(long_lines) + len(three) + len(overlap), len(fast)


def glossary_check(passages, cards, glossary, lines):
    """Every place the source has a glossary term, the translation must have its target form."""
    bad, used = [], {}
    for p in list(passages) + list(cards):
        if not p.get("target"):
            continue
        for t in glossary:
            if re.search(t["source_pattern"], p["source"], re.I):
                used[t["target"]] = used.get(t["target"], 0) + 1
                want = t.get("target_pattern") or re.escape(t["target"])
                if not t["target"].strip() or not re.search(want, p["target"], re.I):
                    bad.append((p["start"], t["target"], p["target"]))
    lines.append(f"glossary: {len(glossary)} terms, {len(used)} occur in the video, "
                 f"{sum(used.values())} occurrences checked, {len(bad)} mismatches")
    for start, target, text in bad:
        lines.append(f"    {stamp(start)}  expected '{target}' in: {text!r}")
    unused = [t["target"] for t in glossary if t["target"] not in used]
    if unused:
        lines.append("    terms in the glossary that the transcript never has: " + ", ".join(unused))
    return len(bad)


def review_items(work, cfg, passages, glossary):
    """What a person still has to look at, each with a code that stays the same from one build to the next."""
    book = load(work / "review.json", default={"codes": {}, "next": {"R": 1, "G": 1}})
    items = []

    def add(letter, key, **item):
        if key not in book["codes"]:
            book["codes"][key] = f"{letter}{book['next'][letter]:02d}"
            book["next"][letter] += 1
        items.append(dict(code=book["codes"][key], key=key, **item))

    for p in passages:
        if p.get("flag"):
            add("R", f"flag:{p['id']}", p=p, what="a line that one transcript has and the other does not",
                decide="Listen. Is this said? Correct the words, or remove the passage.", why=p["flag"])
        elif p.get("note"):
            add("R", f"note:{p['id']}", p=p, what=f"a word that the two transcripts hear differently: {p['note']}",
                decide="Listen. Which of the two is said?", why=p["note"])
        elif p.get("target") and confidence(p, "conf") < UNSURE and not p.get("checked"):
            add("R", f"unsure:{p['id']}", p=p, what="a line the educated pass is still unsure of",
                decide=p.get("target_doubt") or "Read the translation against what is said.",
                why=p.get("target_doubt") or "low confidence")
    for t in glossary:
        if "to confirm" in t.get("origin", ""):
            first = next((p for p in passages if re.search(t["source_pattern"], p["source"], re.I)), None)
            said = re.search(t["source_pattern"], first["source"], re.I).group(0) if first else ""
            if norm(said) == norm(t["target"]):
                continue  # a name that stays as it is: nothing to decide
            add("G", f"term:{t['source_pattern']}", t=t, p=first, what=f"the form \"{t['target']}\", chosen by the model",
                decide="Is this the form the project uses? If not, correct it in glossary.json.", why=t["origin"])
    save(work / "review.json", book)
    return items


def name_of(item):
    """An item is never called by its code alone: the code, then what it is."""
    where = f" at {label(item['p'])}" if item.get("p") else ""
    return f"{item['code']} · {item['what']}{where}"


def write_review(work, cfg, title, passages, items, omitted):
    cell = lambda s: str(s).replace("\n", " / ").replace("|", "\\|")
    lines = [i for i in items if i["code"].startswith("R")]
    terms = [i for i in items if i["code"].startswith("G")]
    out = [f"# Review of {title}", "",
           f"{len(lines)} lines to listen to and {len(terms)} terms to confirm, out of {len(passages)} passages. "
           "Everything else passed the checks in `receipt.txt`.", "",
           "## Confidence, before and after the project's documents", "", "```",
           "first pass, no documents", graph(passages, "naive_conf"), "",
           "educated pass", graph(passages, "conf"), "```", ""]
    if lines:
        out += ["## Lines to listen to", "",
                (f"Each time is a link that opens the video {LEAD} seconds before the line." if link(cfg, 0) else
                 "The video is a local file: go to each time in your player."), "",
                "| Item | Time | What is said | Translation | What to decide |", "|---|---|---|---|---|"]
        for i in lines:
            p = i["p"]
            out.append(f"| **{i['code']}** · {cell(i['what'])} | {at(cfg, p['start'])} | {cell(p['source'])} | "
                       f"{cell(p['target'])} | {cell(i['decide'])} |")
        out.append("")
    if terms:
        out += ["## Terms to confirm", "", "| Item | In the video | Form in the translation | First heard |", "|---|---|---|---|"]
        for i in terms:
            t, p = i["t"], i.get("p")
            said = re.search(t["source_pattern"], p["source"], re.I).group(0) if p else "(not in the transcript)"
            out.append(f"| **{i['code']}** · the term \"{cell(said)}\" | {cell(said)} | {cell(t['target'])} | "
                       f"{at(cfg, p['start']) if p else ''} |")
        out.append("")
    if omitted:
        out += ["## Heard but not subtitled", "", "| Time | What is there |", "|---|---|"]
        out += [f"| {at(cfg, o['start'])} | {cell(o['what'])} |" for o in omitted] + [""]
    out += ["## How to answer", "",
            "Open the links and talk it through, or write. Name an item by its code and by what it is"
            + (f", for example \"{lines[0]['code']}, the line at {clock(lines[0]['p']['start'])}\"" if lines else "")
            + ". A person, or the model you work with, then gives each answer to the script:", "",
            "| Your answer | Command |", "|---|---|",
            "| It is correct as it stands. | `python3 subflow.py resolve <work> R01` |",
            "| These are the words that are said. | `python3 subflow.py resolve <work> R01 --said \"the words\"` |",
            "| Nothing is said there. | `python3 subflow.py resolve <work> R01 --remove` |",
            "| The term has this form. | `python3 subflow.py resolve <work> G01 --form \"the form\"` |",
            "| Everything I did not name is correct. | `python3 subflow.py resolve <work> --rest` |", "",
            "Then run `run` again. It translates the lines you corrected and builds the files. A resolved item "
            "leaves this page, and an item keeps its code. If you dictate your answers, say names and foreign "
            "words slowly: a dictation that switches languages mishears them.", ""]
    (work / "REVIEW.md").write_text("\n".join(out), encoding="utf-8")


def write_srt(subs, path):
    body = "".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(subs, 1))
    Path(path).write_text(body, encoding="utf-8")


def step_build(work, cfg, name=None):
    src, dst = cfg["src"], need(cfg, "to", "--to")
    passages = load(work / "passages.json")
    words = load(work / "words.json", default=[])
    glossary = load(work / "glossary.json", default=[])
    cards = load(work / "cards.json", default=[])
    omitted = load(work / "omitted.json", default=[])
    stem = name or cfg.get("name") or work.resolve().name
    cfg["name"] = stem
    save(work / "flow.json", cfg)
    lines = []
    order = [1 for x, y in zip(passages, passages[1:]) if x["end"] > y["start"] + 0.01]
    missing = [p for p in passages if not p["target"]]
    lines.append(f"passages: {len(passages)} | out of order or overlapping: {len(order)} | "
                 f"without a translation: {len(missing)} | text cards: {len(cards)}")
    src_subs = lay_out(passages, words, "source")
    dst_subs = lay_out(passages, words, "target", cards)
    write_srt(src_subs, work / f"{stem}.{src}.srt")
    write_srt(dst_subs, work / f"{stem}.{dst}.srt")
    hard_s, fast_s = measure(src_subs, src, lines)
    hard_t, fast_t = measure(dst_subs, dst, lines)
    bad = glossary_check(passages, cards, glossary, lines)
    items = review_items(work, cfg, passages, glossary)
    write_review(work, cfg, stem, passages, items, omitted)
    was = sum(1 for p in passages if p.get("naive") and confidence(p, "naive_conf") < UNSURE)
    now = sum(1 for p in passages if p.get("target") and confidence(p, "conf") < UNSURE)
    lines.append(f"unsure passages: {was} after the first pass, {now} after the educated pass")
    r, g = sum(i["code"][0] == "R" for i in items), sum(i["code"][0] == "G" for i in items)
    lines.append(f"for a person (REVIEW.md): {r} lines to listen to, {g} terms to confirm")
    problems = len(order) + len(missing) + hard_s + hard_t + bad
    lines.append(f"result: {'PASS' if not problems else 'FAIL'} | hard problems: {problems} | "
                 f"fast subtitles (a warning, listed above): {fast_s + fast_t}")
    (work / "receipt.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return problems


def cmd_resolve(a):
    """A person answered an item: record the answer and take the item off the review page."""
    work, cfg = settings(a)
    passages, glossary = load(work / "passages.json"), load(work / "glossary.json", default=[])
    items = review_items(work, cfg, passages, glossary)
    codes = {c.upper() for c in a.codes}
    chosen = items if a.rest else [i for i in items if i["code"] in codes]
    if (a.said or a.remove or a.form) and len(chosen) != 1:
        sys.exit("--said, --remove and --form answer one item: name exactly one open code")
    gone = []
    for i in chosen:
        if i["code"][0] == "G":
            if a.said or a.remove:
                sys.exit(f"{name_of(i)} is a term: answer it with --form")
            if a.form:
                i["t"]["target"], i["t"]["target_pattern"] = a.form, re.escape(a.form)
                for p in passages:  # lines with the term are translated again with the new form
                    if re.search(i["t"]["source_pattern"], p["source"], re.I):
                        p["target"] = ""
            i["t"]["origin"] = "confirmed by a person"
        elif a.form:
            sys.exit(f"{name_of(i)} is a line: answer it with --said or --remove")
        elif a.remove:
            gone.append(i["p"]["id"])
        else:
            if a.said:
                i["p"].update(source=a.said, target="")
            i["p"].update(flag="", note="", p=1.0, target_doubt="", conf=1.0 if i["p"]["target"] else None,
                          checked="by a person")
        print(f"resolved: {name_of(i)}")
    passages = [p for p in passages if p["id"] not in gone]
    save(work / "passages.json", passages)
    save(work / "glossary.json", glossary)
    unknown = codes - {i["code"] for i in items}
    if unknown:
        print("not on the review page (already resolved, or never there):", ", ".join(sorted(unknown)))
    again = sum(1 for p in passages if not p["target"])
    print(f"open items left: {len(items) - len(chosen)} | lines to translate again: {again}. "
          "Run `run` again for the new files.")


def cmd_watch(a):
    """Get the video beside the subtitles, to watch the result in a player before anything is uploaded."""
    work, cfg = settings(a)
    video = work / "video.mp4"
    if not video.exists() and re.match(r"https?://", cfg.get("url", "")):
        run(["yt-dlp", "-q", "--no-playlist", "-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
             "-o", str(video), cfg["url"]])
    srt = work / f"{cfg.get('name', work.resolve().name)}.{cfg.get('to', '')}.srt"
    shown = video if video.exists() else cfg.get("url")
    if not shown:
        sys.exit(f"this folder has no link and no video.mp4; the subtitles are in {srt}")
    print(f"video: {shown}\nsubtitles: {srt}")
    print(f"in VLC: open the video, then Subtitles > Add Subtitle File. Or:\n  vlc {shlex.quote(str(shown))} "
          f"--sub-file {shlex.quote(str(srt))}")


def cmd_run(a):
    """Go as far as the files allow, and stop where a person is needed."""
    work, cfg = settings(a)
    if not (work / "passages.json").exists():
        if not ((work / "captions.vtt").exists() or (work / "whisper.json").exists()):
            step_fetch(work, cfg, a.whisper_model, a.no_whisper)
        step_passages(work, cfg)
    if not step_first(work, cfg):
        return 0
    if not (work / "gaps.json").exists():
        if not step_gaps(work, cfg):
            return 0
    if a.no_context:
        cfg["no_context"] = True
        save(work / "flow.json", cfg)
    if not context_files(work, cfg) and not cfg.get("no_context"):
        (work / "context").mkdir(exist_ok=True)
        gaps = load(work / "gaps.json", default=[])
        print(f"\nSTOP 1 of 2. Read {work / 'GAPS.md'}: it asks for {len(gaps)} things.")
        for g in gaps[:5]:
            print(f"  {g['code']} · {g['ask']}")
        if len(gaps) > 5:
            print(f"  and {len(gaps) - 5} more in the file")
        print(f"Put what you have into {work / 'context'}/ and run this again. "
              "With nothing to bring, run it with --no-context.")
        return 0
    if not (work / "glossary.json").exists():
        if not step_glossary(work, cfg):
            return 0
    if not step_translate(work, cfg):
        return 0
    problems = step_build(work, cfg, a.name)
    left = len(review_items(work, cfg, load(work / "passages.json"), load(work / "glossary.json", default=[])))
    if left:
        how = "every line with a link to its second" if link(cfg, 0) else "every line with its time"
        print(f"\nSTOP 2 of 2. Read {work / 'REVIEW.md'}: {left} items, {how}. Answer them, then run this again.")
    else:
        print("\nDone. No item is open. Watch the result once before you upload it: `subflow.py watch`.")
    return 1 if problems else 0


# ---------------------------------------------------------------- command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def command(name, fn, text):
        p = sub.add_parser(name, help=text)
        p.add_argument("work", help="the work folder of this video")
        p.add_argument("--url", help="the video: a YouTube link (or another link yt-dlp reads, or a local file)")
        p.add_argument("--src", help="language spoken in the video (code, default en)")
        p.add_argument("--to", help="language of the translation (code)")
        p.add_argument("--model-cmd", dest="model_cmd", help="a command that reads a prompt on standard input "
                       "and prints the answer, for example: claude -p")
        p.add_argument("--context", nargs="*", help="more text files of the project, beside the folder context/")
        p.add_argument("--context-chars", dest="context_chars", type=int, help="characters read of each file")
        p.add_argument("--force", action="store_true")
        p.set_defaults(fn=fn)
        return p

    p = command("run", cmd_run, "the whole flow: go as far as the files allow, stop where a person is needed")
    p.add_argument("--no-context", action="store_true", help="go on without documents of the project")
    p.add_argument("--whisper-model", default="turbo")
    p.add_argument("--no-whisper", action="store_true", help="captions only: nothing is compared")
    p.add_argument("--name", help="file name stem of the subtitle files (default: the work folder's name)")

    p = command("fetch", lambda a: step_fetch(*settings(a), a.whisper_model, a.no_whisper),
                "step 1: captions, audio and a second transcript")
    p.add_argument("--whisper-model", default="turbo")
    p.add_argument("--no-whisper", action="store_true")
    command("passages", lambda a: step_passages(*settings(a)), "step 2: cut passages, compare the transcripts")
    command("first", lambda a: step_first(*settings(a)), "step 3: the first pass, with confidence")
    command("gaps", lambda a: step_gaps(*settings(a)), "step 3: what is missing (GAPS.md)")
    command("glossary", lambda a: step_glossary(*settings(a), a.force), "step 4: the project's vocabulary")
    command("translate", lambda a: step_translate(*settings(a), a.force), "step 5: the educated pass")
    p = command("build", lambda a: step_build(*settings(a), a.name), "step 6: subtitle files, receipt, REVIEW.md")
    p.add_argument("--name", help="file name stem of the subtitle files")
    p = command("resolve", cmd_resolve, "take reviewed items off the review page")
    p.add_argument("codes", nargs="*", help="item codes, for example R03 G01")
    p.add_argument("--rest", action="store_true", help="every item still open is correct")
    p.add_argument("--said", help="the words that are said in this line")
    p.add_argument("--remove", action="store_true", help="nothing is said there: drop the passage")
    p.add_argument("--form", help="the form this term takes in the translation")
    command("watch", cmd_watch, "get the video beside the subtitles, to watch the result")

    a = ap.parse_args(argv)
    result = a.fn(a)
    sys.exit(result if isinstance(result, int) and not isinstance(result, bool) else 0)


if __name__ == "__main__":
    main()
