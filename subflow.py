#!/usr/bin/env python3
"""Captions or subtitles for any video, made with the knowledge of the project behind it.

Give it a video: a link, or a file. Name a language and it translates; name none and it writes
captions in the language spoken. It stops twice, each time with a page for a person:

    python3 subflow.py run work --video https://youtu.be/... --to ro
    python3 subflow.py run work --video talk.mp4

    1. the sound, a transcript, the captions -> passages.json (where two transcripts disagree is flagged)
    2. a first pass, with no knowledge       -> every line, and how sure the model is of it
    3. GAPS.md                               -> STOP: what the first pass could not know, and what to bring
    4. a brief and a glossary                -> brief.md, glossary.json, from what you brought
    5. the educated pass, then one read of   -> every line written from the brief; the lines a
       the whole by the lead model              supervising read questions
    6. the .srt files, a receipt, REVIEW.md  -> STOP: the lines to listen to, each with a link to its second

Run the same command again after each stop. Every step is also a command of its own.

Standard library only. The outside tools are named where used: yt-dlp (links), ffmpeg (files),
whisper (the transcript from the sound), and any language model, or three of them by role.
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


# ---------------------------------------------------------------- settings, and links to a second

def settings(a):
    """The work folder and its settings. What a command line gives is kept in flow.json for the next call."""
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    cfg = load(work / "flow.json", default={})
    if "url" in cfg:  # the name this setting had before
        cfg.setdefault("video", cfg.pop("url"))
    for key in ("video", "src", "to", "model_cmd", "lead_cmd", "interpret_cmd", "bulk_cmd", "context_chars", "name"):
        value = getattr(a, key, None)
        if value:
            cfg[key] = value
    video = cfg.get("video")
    if video and not re.match(r"https?://", video) and Path(video).exists():
        cfg["video"] = str(Path(video).resolve())
    extra = getattr(a, "context", None)
    if extra:
        cfg["context"] = [str(Path(p).resolve()) for p in extra]
    cfg.setdefault("context_chars", 20000)
    save(work / "flow.json", cfg)
    return work, cfg


def need(cfg, key, flag):
    if not cfg.get(key):
        sys.exit(f"this step needs {flag} (given once, it is kept in flow.json)")
    return cfg[key]


def task_of(cfg):
    """The words of the task. With a second language it is a translation; without one, captions in the language spoken."""
    src, to = cfg["src"], cfg.get("to")
    if to and to != src:
        return dict(
            mode="translate", src=src, dst=to, result="translation",
            job=f"translate the subtitles of a video from {src} into {to}",
            line=(f"the translation: natural spoken {to} for a viewer who reads it in the time the speaker takes "
                  "to say it, as short as the meaning allows, nothing added, nothing explained"),
            form=f"the one form it takes in {to}",
            origin=(f"If a document gives that form in {to}, word for word, take it and name the document as the "
                    f"origin. If no document gives a {to} form, choose one and write the origin as \"model's choice, "
                    f"to confirm\", even when a document uses the term in {src}. A name that stays as it is in {to} "
                    "is still listed, with the same form on both sides."))
    return dict(
        mode="caption", src=src, dst=src, result="caption",
        job=f"correct the captions of a video. The language spoken is {src}, and the captions stay in {src}",
        line=("the caption: the speaker's own words, with what the transcription misheard put right, names and terms "
              "spelled as the project writes them, and punctuation that reads well. Do not rephrase, shorten or "
              "tidy the speech"),
        form="the one written form the project uses",
        origin=("If a document writes the term, take its spelling and name the document as the origin. If no "
                "document writes it, choose the most likely spelling and write the origin as \"model's choice, "
                "to confirm\"."))


def cmd_for(cfg, role):
    """The command of a role: lead (understanding), interpret (the educated pass) or bulk (the first pass)."""
    return cfg.get(f"{role}_cmd") or cfg.get("model_cmd")


def video_id(url):
    m = re.search(r"(?:[?&]v=|youtu\.be/|/shorts/|/embed/|/live/)([\w-]{11})", url or "")
    return m.group(1) if m else None


PLAYS_IN_A_BROWSER = (".mp4", ".m4v", ".webm", ".mov", ".mp3", ".m4a", ".wav", ".ogg")


def link(cfg, t):
    """A link that opens the video a few seconds before a line, so the ear has a run-up."""
    video, t = cfg.get("video") or "", max(0, int(t) - LEAD)
    if video_id(video):
        return f"https://www.youtube.com/watch?v={video_id(video)}&t={t}s"
    m = re.match(r"https?://(?:www\.|player\.)?vimeo\.com/(?:video/)?(\d+)", video)
    if m:
        return f"https://vimeo.com/{m.group(1)}#t={t}s"
    if video and not re.match(r"https?://", video) and Path(video).suffix.lower() in PLAYS_IN_A_BROWSER:
        return Path(video).resolve().as_uri() + f"#t={t}"  # a browser opens the file at that second
    return ""


def at(cfg, t):
    """A time as a person reads it, as a link to that second where the video can be opened at one."""
    url = link(cfg, t)
    return f"[{clock(t)}]({url})" if url else clock(t)


# ---------------------------------------------------------------- step 1: the sound, a transcript, the captions

def take_captions(path, work, cfg):
    """Captions the person already has (.vtt or .srt) stand in for the platform's captions."""
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    text = re.sub(r"(\d\d:\d\d:\d\d),(\d{3})", r"\1.\2", text)  # the one difference of .srt that matters here
    (work / "captions.vtt").write_text(text if text.startswith("WEBVTT") else "WEBVTT\n\n" + text, encoding="utf-8")
    cfg["captions"] = "a file you gave"
    print(f"captions.vtt: from {Path(path).name}")


def step_fetch(work, cfg, whisper_model="turbo", no_whisper=False, captions=None):
    video = need(cfg, "video", "--video (a link, or a video or audio file)")
    online = bool(re.match(r"https?://", video))
    audio = work / "audio.m4a"
    if captions:
        take_captions(captions, work, cfg)
    if not no_whisper and not (work / "whisper.json").exists():
        if not audio.exists():
            if online:
                if not shutil.which("yt-dlp"):
                    sys.exit("a link needs yt-dlp (https://github.com/yt-dlp/yt-dlp)")
                run(["yt-dlp", "-q", "--no-playlist", "-f", "bestaudio[ext=m4a]/bestaudio/best", "-o", str(audio),
                     video], check=True)
            else:
                if not Path(video).exists():
                    sys.exit(f"no such file: {video}")
                if not shutil.which("ffmpeg"):
                    sys.exit("a file needs ffmpeg, which reads the common video and audio formats")
                run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vn", "-ac", "1", "-c:a", "aac", str(audio)],
                    check=True)
        if not shutil.which("whisper"):
            print("whisper is not installed: there is no second transcript, so nothing can be compared. "
                  "Put a whisper.json here by other means, or go on with the captions alone.")
        else:
            # without the text before it as a prompt, the model cannot fall into repeating one phrase over music
            cmd = ["whisper", str(audio), "--model", whisper_model, "--word_timestamps", "True",
                   "--condition_on_previous_text", "False", "--output_format", "json", "--output_dir", str(work),
                   "--verbose", "False"]
            run(cmd + (["--language", cfg["src"]] if cfg.get("src") else []), check=True)
            (work / "audio.json").replace(work / "whisper.json")
            print("whisper.json: a transcript from the sound, with a time for every word")
    spoken(work, cfg)
    if online and not (work / "captions.vtt").exists() and shutil.which("yt-dlp"):
        lang = cfg.get("src") or sys.exit("without a transcript from the sound, say the language: --src")
        # captions a person uploaded are taken first; if there are none, the automatic ones
        run(["yt-dlp", "-q", "--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs",
             "--sub-langs", f"{lang}.*", "--sub-format", "vtt", "-o", str(work / "yt"), video])
        got = sorted(work.glob("yt*.vtt"), key=lambda f: ("<c>" in f.read_text(encoding="utf-8"), len(f.name)))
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


def spoken(work, cfg):
    """The language spoken: what the person said, or what the speech model heard."""
    if not cfg.get("src") and (work / "whisper.json").exists():
        cfg["src"] = load(work / "whisper.json").get("language") or ""
        if cfg["src"]:
            print(f"language spoken, as the speech model heard it: {cfg['src']}")
    save(work / "flow.json", cfg)
    return cfg.get("src")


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
    if not spoken(work, cfg):
        sys.exit("say the language spoken: --src (no transcript from the sound is here to tell)")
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


FIRST_PROMPT = """Your task: {job}, without any knowledge of the project behind it.

This is a first pass. Its purpose is to find what you cannot know. Do each passage as well as
the passage and its neighbours allow, and say how sure you are.

For each passage give:
  "target":     {line}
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

## Passages

{batch}
"""

GAPS_PROMPT = """A team has this task: {job}. A first pass was made with no knowledge of the project behind the video.
Below is the transcript, then the passages where that pass or the transcripts were unsure.

Say what material would resolve the unsure passages. The person who reads your answer may not know what
the work needs, so ask for specific things and say why each helps. Work through these kinds, and leave
a kind out when nothing in the transcript calls for it:

  "subject"      what the piece is about, in the words its makers use
  "plot"         the order of events or the argument, where a passage depends on what came before
  "people"       who speaks and who is named: the spelling of each name, and their role
  "backgrounds"  what a named person or place is known for, where a passage alludes to it
  "terms"        names, titles and coined words: their written form, and for each {form}, if one exists
  "public"       public material on the piece that is likely to exist: a description, a statement, a press
                 text, a programme note, a web page, a paper, an earlier translation
  "unpublished"  documents that are not published and would settle passages: a script, a shot list,
                 a transcript the makers corrected, notes of the author
  "question"     a direct question about one passage that a person who knows the piece answers in a line

Answer with one JSON array and nothing else. Each element:
  "kind":      one of the eight words above
  "ask":       what to bring or to answer, in one plain English sentence
  "why":       which uncertainty it resolves, in one plain English sentence
  "passages":  the ids of the unsure passages it would settle

## Transcript

{transcript}

## Unsure passages

{unsure}
"""

BRIEF_PROMPT = """You lead a small team with this task: {job}.

Below is what the person brought about the video (possibly nothing), then the transcript, then the doubts
of a first pass that worked without that material. Write the brief the team works from. A machine that
only hears words produces captions with no idea what the piece is. The brief is that idea.

Plain text in English, at most 300 words, these five parts in this order, each with its heading:

  What it is            one or two sentences: the kind of piece, its subject, who it is for
  Who speaks            each voice, and how each one talks: register, formality, humour
  The line of the piece the argument or the events in order, one short sentence per part, with the time
                        where each part starts
  For the work          the choices that must be the same in every line (form of address, tense of the
                        narration, how names and titles are treated) and the traps you see
  Not known             what neither the material nor the transcript settles

State only what the material or the transcript supports. Where you infer, say that you infer.

## What the person brought

{context}

## Transcript, with times

{transcript}

## Doubts of the first pass

{doubts}
"""

GLOSSARY_PROMPT = """You prepare this task: {job}.

Below are the brief, the material the person brought, the transcript of the video, and the doubts of a
first pass made without the material.
List the vocabulary that is specific to this video and this project: names of people, places and works,
titles, terms the project coined, and ordinary words that the project uses in a fixed sense. Leave out
common words that anyone renders well alone. Keep only terms that occur in the transcript, or that a
transcription could have misheard.

For each term decide {form}. {origin}

Answer with one JSON array and nothing else. Each element:
  "source_pattern": a regular expression (Python) that finds the term in the transcript, with its
                    inflected forms and likely mishearings
  "target":         the form, as it reads in a dictionary
  "target_pattern": a regular expression that finds every inflected form of the target in a finished
                    line (for a language that does not inflect, the form itself)
  "origin":         the document's name, or "model's choice, to confirm"

## Brief

{brief}

## What the person brought

{context}

## Transcript

{transcript}

## Doubts of the first pass

{doubts}
"""

TRANSLATE_PROMPT = """Your task: {job}. You have what the first pass lacked: a brief, the material of the project and a glossary.

Rules:
1. For each passage write {line}.
2. Use the glossary without exception: where a passage has a glossary term, your line has the
   glossary's form (inflected as the grammar of {dst} asks).
3. The brief and the material tell you what the video is about. Use them to choose the right sense
   of a word and to keep the choices of the brief in every line. Do not copy from them into a passage.
4. Where the transcript has an obvious mishearing of a glossary term or a name, write what the
   speaker meant.
5. A line break inside a passage marks two speakers. Keep the break.
6. Keep one passage per id. Do not merge, split or skip passages.
7. Each passage comes with the doubt of the first pass. Say how sure you are now: "confidence" from
   0 to 1, and below 0.7 a "doubt" in one plain English sentence that names what the material did
   not settle.
{caption_rule}
Answer with one JSON array and nothing else:
{shape}

## Brief

{brief}

## What the person brought

{context}

## Glossary

{glossary}

## The passages before these, already done (for continuity only)

{before}

## Passages

{batch}
"""

SUPERVISE_PROMPT = """You supervise a team that had this task: {job}. The work is done.
Read all of it once, as a viewer will, against the brief and the glossary.

List only the lines that should change: a wrong sense, a line that contradicts another line, a break in
register or in the form of address, a name or a term in a second form, a mishearing carried into the
{result}, a line a viewer would not understand. Do not list matters of taste. An empty list is a good answer.

Answer with one JSON array and nothing else. Each element:
  "id":         the id of the passage
  "concern":    what is wrong, in one plain English sentence
  "suggestion": the line as it should read, in {dst}

## Brief

{brief}

## Glossary

{glossary}

## The work: id, time, what is said, the {result}

{work}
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


def in_batches(work, cfg, passages, name, role, todo, make_prompt, take):
    """Send the passages still to do, one batch after the other, and keep each answer as it comes."""
    waiting = 0
    for n in range(0, len(todo), BATCH):
        batch = todo[n:n + BATCH]
        first = passages.index(batch[0])
        step = f"{name}-{batch[0]['id']:04d}"
        answer = ask(work, step, make_prompt(batch, passages[max(0, first - 4):first]), cmd_for(cfg, role))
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
    """The first pass: the work done with no knowledge of the project, and how sure the model is of each line."""
    t = task_of(cfg)
    passages = load(work / "passages.json")

    def prompt(batch, before):
        return FIRST_PROMPT.format(
            **t, before="\n".join(f"{p['source']} => {p['naive']}" for p in before if p["naive"]) or "(none)",
            batch=json.dumps([{"id": p["id"], "source": p["source"]} for p in batch], ensure_ascii=False, indent=1))

    def take(p, r):
        p["naive"] = r["target"].strip()
        p["naive_conf"] = number(r.get("confidence"), 0.5)
        p["doubt"], p["kind"] = str(r.get("doubt") or "").strip(), str(r.get("kind") or "").strip()

    waiting = in_batches(work, cfg, passages, "first", "bulk", [p for p in passages if not p["naive"]], prompt, take)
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
    prompt = GAPS_PROMPT.format(**task_of(cfg), unsure=unsure,
                                transcript="\n".join(f"[{p['id']}] {p['source']}" for p in passages))
    answer = ask(work, "gaps", prompt, cmd_for(cfg, "lead"))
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
           f"The video was transcribed and worked through once with no knowledge of the project behind it. "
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
                "", "| Time | What is said | First pass | Confidence | The doubt |", "|---|---|---|---|---|"]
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
            "3. Run the same command again. With nothing to bring, run it with `--no-context`: the flow then "
            "writes its brief from the transcript alone.", ""]
    (work / "GAPS.md").write_text("\n".join(out), encoding="utf-8")


def brief_of(work):
    f = work / "brief.md"
    return f.read_text(encoding="utf-8").strip() if f.exists() else "(no brief)"


def step_brief(work, cfg, force=False):
    """The lead model says what the piece is, who speaks and how, before anyone works on a line."""
    if (work / "brief.md").exists() and not force:
        return True  # it may hold a person's corrections
    passages = load(work / "passages.json")
    prompt = BRIEF_PROMPT.format(**task_of(cfg), context=read_context(work, cfg) or "(nothing)",
                                 transcript="\n".join(f"[{clock(p['start'])}] {p['source']}" for p in passages),
                                 doubts=unsure_lines(passages) or "(none)")
    answer = ask(work, "brief", prompt, cmd_for(cfg, "lead"))
    if answer is None:
        return False
    (work / "brief.md").write_text(answer.strip() + "\n", encoding="utf-8")
    print(f"brief: {len(answer.split())} words (brief.md). Read it: every line is written from it.")
    return True


def step_glossary(work, cfg, force=False):
    passages = load(work / "passages.json")
    if (work / "glossary.json").exists() and not force:
        sys.exit("glossary.json exists and may hold a person's corrections: use --force to replace it")
    prompt = GLOSSARY_PROMPT.format(**task_of(cfg), brief=brief_of(work),
                                    context=read_context(work, cfg) or "(nothing)",
                                    transcript="\n".join(p["source"] for p in passages),
                                    doubts=unsure_lines(passages) or "(none)")
    answer = ask(work, "glossary", prompt, cmd_for(cfg, "lead"))
    if answer is None:
        return False
    found, bad = [], 0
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
        found.append(t)
    save(work / "glossary.json", found)
    confirm = sum(1 for t in found if "to confirm" in t["origin"])
    print(f"glossary: {len(found)} terms | origin named as a document: {len(found) - confirm} | "
          f"the model's choice, to confirm: {confirm} | dropped (empty or broken): {bad}")
    return True


def glossary_lines(glossary):
    return "\n".join(f"- /{t['source_pattern']}/ -> {t['target']}" for t in glossary) or "(empty)"


def step_translate(work, cfg, force=False):
    """The educated pass: the same passages, now with the brief, the material and the glossary."""
    t = task_of(cfg)
    passages = load(work / "passages.json")
    gloss = glossary_lines(load(work / "glossary.json", default=[]))
    context, brief = read_context(work, cfg) or "(nothing)", brief_of(work)
    both = t["mode"] == "translate"
    shape = ('[{"id": 1, "caption": "...", "target": "...", "confidence": 0.95, "doubt": ""}, ...]' if both else
             '[{"id": 1, "target": "...", "confidence": 0.95, "doubt": ""}, ...]')
    caption_rule = (f"8. Give each passage twice. \"caption\" is what the speaker says in {t['src']}: the transcript "
                    "with mishearings put right and names spelled as the project writes them, not rephrased and "
                    "not shortened. \"target\" is the translation of that.\n") if both else ""

    def prompt(batch, before):
        rows = [{"id": p["id"], "source": p["source"], **({"first_pass_doubt": p["doubt"]} if p.get("doubt") else {})}
                for p in batch]
        return TRANSLATE_PROMPT.format(
            **t, context=context, brief=brief, glossary=gloss, shape=shape, caption_rule=caption_rule,
            before="\n".join(f"{p['source']} => {p['target']}" for p in before if p["target"]) or "(none)",
            batch=json.dumps(rows, ensure_ascii=False, indent=1))

    def take(p, r):
        p["target"] = r["target"].strip()
        caption = r.get("caption") if both else r["target"]
        p["caption"] = caption.strip() if isinstance(caption, str) and caption.strip() else p["source"]
        p["conf"] = number(r.get("confidence"), 1.0 if "confidence" not in r else 0.5)
        p["target_doubt"] = str(r.get("doubt") or "").strip()

    todo = [p for p in passages if not p["target"] or force]
    waiting = in_batches(work, cfg, passages, "translate", "interpret", todo, prompt, take)
    done = sum(1 for p in passages if p["target"])
    print(f"educated pass: {done} of {len(passages)} passages"
          + (f" | batches still to answer, one at a time: {waiting}" if waiting else ""))
    return waiting == 0 and done == len(passages)


def step_supervise(work, cfg, force=False):
    """The lead model reads the finished work once, whole, and names the lines that should change."""
    if cfg.get("supervised") and not force:
        return True
    t = task_of(cfg)
    passages = load(work / "passages.json")
    gloss, by_id, found = glossary_lines(load(work / "glossary.json", default=[])), {p["id"]: p for p in passages}, 0
    for n in range(0, len(passages), 150):
        part = passages[n:n + 150]
        rows = "\n".join(f"[{p['id']}] {clock(p['start'])}\n  {p['source']}\n  => {p['target']}" for p in part)
        prompt = SUPERVISE_PROMPT.format(**t, brief=brief_of(work), glossary=gloss, work=rows)
        step = f"supervise-{part[0]['id']:04d}"
        answer = ask(work, step, prompt, cmd_for(cfg, "lead"))
        if answer is None:
            return False
        for r in answer_list(work, step, answer) if answer.strip() not in ("", "[]") else []:
            p = by_id.get(int(r["id"])) if str(r.get("id", "")).strip().isdigit() else None
            if p and str(r.get("concern") or "").strip() and not p.get("checked"):
                p["concern"], p["suggestion"] = str(r["concern"]).strip(), str(r.get("suggestion") or "").strip()
                found += 1
    cfg["supervised"] = True
    save(work / "passages.json", passages)
    save(work / "flow.json", cfg)
    print(f"supervising read: {len(passages)} passages read whole | lines it questions: {found}")
    return True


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
        if p.get("concern"):
            add("R", f"concern:{p['id']}", p=p, what="a line the supervising read questions",
                decide=p["concern"] + (f" Suggested: {p['suggestion']}" if p.get("suggestion") else ""),
                why=p["concern"])
        elif (p.get("target") and confidence(p, "conf") < UNSURE and not p.get("checked")
              and not p.get("flag") and not p.get("note")):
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
           "## Confidence, before and after what you brought", "", "```",
           "first pass, no knowledge", graph(passages, "naive_conf"), "",
           "educated pass", graph(passages, "conf"), "```", ""]
    if lines:
        out += ["## Lines to listen to", "",
                (f"Each time is a link that opens the video {LEAD} seconds before the line." if link(cfg, 0) else
                 "Go to each time in your player."), "",
                f"| Item | Time | What is said | {task_of(cfg)['result'].capitalize()} | What to decide |",
                "|---|---|---|---|---|"]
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
            "| The suggested line is right. | `python3 subflow.py resolve <work> R01 --accept` |",
            "| The line should read like this. | `python3 subflow.py resolve <work> R01 --line \"the line\"` |",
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
    t = task_of(cfg)
    src, dst, both = t["src"], t["dst"], t["mode"] == "translate"
    passages = load(work / "passages.json")
    for p in passages:  # the caption is the transcript put right; without one, the transcript itself
        p["caption"] = p.get("caption") or (p["target"] if not both else "") or p["source"]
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
                 f"without a {t['result']}: {len(missing)} | text cards: {len(cards)}")
    hard_s = fast_s = 0
    if both:  # two files: captions in the language spoken, subtitles in the other
        src_subs = lay_out(passages, words, "caption")
        write_srt(src_subs, work / f"{stem}.{src}.srt")
        hard_s, fast_s = measure(src_subs, src, lines)
    dst_subs = lay_out(passages, words, "target", cards)
    write_srt(dst_subs, work / f"{stem}.{dst}.srt")
    hard_t, fast_t = measure(dst_subs, dst, lines)
    bad = glossary_check(passages, cards, glossary, lines)
    items = review_items(work, cfg, passages, glossary)
    write_review(work, cfg, stem, passages, items, omitted)
    was = sum(1 for p in passages if p.get("naive") and confidence(p, "naive_conf") < UNSURE)
    now = sum(1 for p in passages if p.get("target") and confidence(p, "conf") < UNSURE)
    lines.append(f"unsure passages: {was} after the first pass, {now} after the educated pass")
    r, g = sum(i["code"][0] == "R" for i in items), sum(i["code"][0] == "G" for i in items)
    asked = sum(1 for p in passages if p.get("concern"))
    lines.append(f"supervising read: {'done' if cfg.get('supervised') else 'not run'} | lines it questions, still open: {asked}")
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
    if (a.said or a.remove or a.form or a.accept or a.line) and len(chosen) != 1:
        sys.exit("--said, --remove, --accept, --line and --form answer one item: name exactly one open code")
    gone = []
    for i in chosen:
        if i["code"][0] == "G":
            if a.said or a.remove or a.accept or a.line:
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
            p, kind = i["p"], i["key"].split(":")[0]
            if a.accept and not p.get("suggestion"):
                sys.exit(f"{name_of(i)} has no suggested line: give the line with --line")
            if a.accept or a.line:
                p["target"] = a.line or p["suggestion"]
                if task_of(cfg)["mode"] == "caption":
                    p["caption"] = p["target"]
            if a.said:  # other words were said: the line is written again from them
                p.update(source=a.said, target="", caption="", concern="", suggestion="")
            if kind in ("flag", "note"):
                p.update(flag="", note="", p=1.0)
            if kind == "concern" or a.accept or a.line:
                p.update(concern="", suggestion="")
            p.update(target_doubt="", conf=1.0 if p["target"] else None, checked="by a person")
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
    source = cfg.get("video") or ""
    video = work / "video.mp4"
    if re.match(r"https?://", source):
        if not video.exists():
            run(["yt-dlp", "-q", "--no-playlist", "-f", "bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
                 "-o", str(video), source])
    elif source:
        video = Path(source)
    stem = cfg.get("name", work.resolve().name)
    srt = work / f"{stem}.{cfg.get('to') or cfg.get('src', '')}.srt"
    if not video.exists():
        sys.exit(f"this folder has no video to show; the subtitles are in {srt}")
    print(f"video: {video}\nsubtitles: {srt}")
    print(f"in VLC: open the video, then Subtitles > Add Subtitle File. Or:\n  vlc {shlex.quote(str(video))} "
          f"--sub-file {shlex.quote(str(srt))}")


def cmd_run(a):
    """Go as far as the files allow, and stop where a person is needed."""
    work, cfg = settings(a)
    if not (work / "passages.json").exists():
        if not ((work / "captions.vtt").exists() or (work / "whisper.json").exists()) or a.captions:
            step_fetch(work, cfg, a.whisper_model, a.no_whisper, a.captions)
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
    if not step_brief(work, cfg):
        return 0
    if not (work / "glossary.json").exists():
        if not step_glossary(work, cfg):
            return 0
    if not step_translate(work, cfg):
        return 0
    if not step_supervise(work, cfg):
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
        p.add_argument("--video", "--url", dest="video", help="the video: a link that yt-dlp reads (YouTube, Vimeo "
                       "and many others), or a video or audio file that ffmpeg reads (mp4, mov, mkv, webm, mp3, wav)")
        p.add_argument("--src", help="language spoken (code). Left out, the speech model says which it heard")
        p.add_argument("--to", help="language of the subtitles (code). Left out, the result is captions in the "
                       "language spoken")
        p.add_argument("--model-cmd", dest="model_cmd", help="a command that reads a prompt on standard input "
                       "and prints the answer, for example: claude -p. It serves every role that has no own command")
        p.add_argument("--lead-cmd", dest="lead_cmd", help="the model that understands the whole: what is missing, "
                       "the brief, the glossary, the supervising read. The strongest model you have")
        p.add_argument("--interpret-cmd", dest="interpret_cmd", help="the model of the educated pass, which writes "
                       "every line from the brief")
        p.add_argument("--bulk-cmd", dest="bulk_cmd", help="the model of the first pass, which needs no knowledge. "
                       "A fast, cheap model")
        p.add_argument("--context", nargs="*", help="more text files of the project, beside the folder context/")
        p.add_argument("--context-chars", dest="context_chars", type=int, help="characters read of each file")
        p.add_argument("--force", action="store_true")
        p.set_defaults(fn=fn)
        return p

    def fetching(p):
        p.add_argument("--captions", help="captions you already have for the video (.srt or .vtt), to compare with")
        p.add_argument("--whisper-model", default="turbo")
        p.add_argument("--no-whisper", action="store_true", help="captions only: nothing is compared")

    p = command("run", cmd_run, "the whole flow: go as far as the files allow, stop where a person is needed")
    p.add_argument("--no-context", action="store_true", help="go on without material of the project")
    p.add_argument("--name", help="file name stem of the subtitle files (default: the work folder's name)")
    fetching(p)

    fetching(command("fetch", lambda a: step_fetch(*settings(a), a.whisper_model, a.no_whisper, a.captions),
                     "step 1: the sound, a transcript from it, the captions"))
    command("passages", lambda a: step_passages(*settings(a)), "step 2: cut passages, compare the transcripts")
    command("first", lambda a: step_first(*settings(a)), "step 3: the first pass, with confidence")
    command("gaps", lambda a: step_gaps(*settings(a)), "step 3: what is missing (GAPS.md)")
    command("brief", lambda a: step_brief(*settings(a), a.force), "step 4: the brief (brief.md)")
    command("glossary", lambda a: step_glossary(*settings(a), a.force), "step 4: the project's vocabulary")
    command("translate", lambda a: step_translate(*settings(a), a.force), "step 5: the educated pass")
    command("supervise", lambda a: step_supervise(*settings(a), a.force), "step 5: the supervising read")
    p = command("build", lambda a: step_build(*settings(a), a.name), "step 6: subtitle files, receipt, REVIEW.md")
    p.add_argument("--name", help="file name stem of the subtitle files")
    p = command("resolve", cmd_resolve, "record a person's answer to a review item")
    p.add_argument("codes", nargs="*", help="item codes, for example R03 G01")
    p.add_argument("--rest", action="store_true", help="every item still open is correct")
    p.add_argument("--said", help="the words that are said in this line")
    p.add_argument("--remove", action="store_true", help="nothing is said there: drop the passage")
    p.add_argument("--accept", action="store_true", help="take the line the supervising read suggests")
    p.add_argument("--line", help="the line as it should read in the result")
    p.add_argument("--form", help="the form this term takes in the result")
    command("watch", cmd_watch, "get the video beside the subtitles, to watch the result")

    a = ap.parse_args(argv)
    result = a.fn(a)
    sys.exit(result if isinstance(result, int) and not isinstance(result, bool) else 0)


if __name__ == "__main__":
    main()
