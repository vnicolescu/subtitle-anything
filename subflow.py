#!/usr/bin/env python3
"""Translate the subtitles of a video with the vocabulary of the project behind it.

One work folder per video. Five steps, each a command, each leaves a file:

    fetch      video or URL          -> captions.vtt, audio.m4a, whisper.json
    passages   two transcripts       -> passages.json (disagreements flagged)
    glossary   context + transcript  -> glossary.json
    translate  passages + glossary   -> passages.json gains the translation
    build      passages              -> two .srt files, CHECK-BY-EAR.md, a receipt

Standard library only. The outside tools are optional and named where used:
yt-dlp and ffmpeg (fetch), whisper (fetch), any language model (glossary, translate).
"""
import argparse
import difflib
import json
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
BATCH = 40         # passages per translation request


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

def cmd_fetch(a):
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    src = a.source
    is_url = re.match(r"https?://", src) is not None
    audio = work / "audio.m4a"
    if is_url:
        if not shutil.which("yt-dlp"):
            sys.exit("fetch from a URL needs yt-dlp")
        run(["yt-dlp", "-q", "--no-playlist", "--skip-download", "--write-auto-subs", "--write-subs",
             "--sub-langs", a.lang, "--sub-format", "vtt", "-o", str(work / "yt"), src])
        got = sorted(work.glob("yt*.vtt"))
        if got:
            got[0].replace(work / "captions.vtt")
            for extra in got[1:]:
                extra.unlink()
            print("captions.vtt: the platform's own captions")
        else:
            print("no captions on the platform for language", a.lang)
        if not audio.exists():
            run(["yt-dlp", "-q", "--no-playlist", "-f", "bestaudio[ext=m4a]/bestaudio", "-o", str(audio), src])
    else:
        if not shutil.which("ffmpeg"):
            sys.exit("fetch from a file needs ffmpeg")
        run(["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-c:a", "aac", str(audio)])
    if a.no_whisper:
        return
    if not shutil.which("whisper"):
        print("whisper is not installed: no second transcript. Put a whisper.json here by other means, "
              "or go on with the captions alone.")
        return
    run(["whisper", str(audio), "--model", a.whisper_model, "--language", a.lang,
         "--word_timestamps", "True", "--output_format", "json", "--output_dir", str(work),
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
        if norm(a) != norm(b):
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


def cmd_passages(a):
    work = Path(a.work)
    have_w, have_c = (work / "whisper.json").exists(), (work / "captions.vtt").exists()
    if not (have_w or have_c):
        sys.exit("no transcript in the work folder: run fetch first")
    main = whisper_words(work / "whisper.json") if have_w else vtt_words(work / "captions.vtt")
    other = vtt_words(work / "captions.vtt") if (have_w and have_c) else None
    passages = cut_passages(main)
    partner, diffs = align(main, other) if other is not None else (None, None)
    flagged = noted = 0
    for i, p in enumerate(passages, 1):
        first, last = p.pop("words")
        p["id"], p["target"], p["flag"], p["note"] = i, "", "", ""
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
    print(f"passages: {len(passages)} | basis: {basis} | flagged for the ear: {flagged} | "
          f"with a small difference to read: {noted}")
    if other is None:
        print("  with one transcript no passage can be flagged; a person who knows the language reads all of it")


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


def read_context(paths, limit):
    parts = []
    for p in paths or []:
        body = Path(p).read_text(encoding="utf-8", errors="replace")
        parts.append(f"### {Path(p).name}\n\n{body[:limit]}")
    return "\n\n".join(parts)


GLOSSARY_PROMPT = """You prepare the translation of a video's subtitles from {src} into {dst}.

Below are documents of the project behind the video, then the transcript of the video.
List the vocabulary that is specific to this video and this project: names of people,
places and works, titles, terms the project coined, and ordinary words that the project
uses in a fixed sense. Leave out common words that any translator renders well alone.
Keep only terms that occur in the transcript, or that a transcription could have misheard.

For each term decide the one form it takes in {dst}. If a context document already gives
a {dst} form, take that form and name the document as the origin. If none does, choose a
form and write the origin as "model's choice, to confirm". A name that stays as it is in
{dst} is still listed, with the same form on both sides.

Answer with one JSON array and nothing else. Each element:
  "source_pattern": a regular expression (Python) that finds the term in the {src}
                    transcript, with its inflected forms and likely mishearings
  "target":         the form in {dst}, as it reads in a dictionary
  "target_pattern": a regular expression that finds every inflected form of the target
                    in a {dst} sentence (for a language that does not inflect, the form itself)
  "origin":         the context document's name, or "model's choice, to confirm"

## Context documents

{context}

## Transcript

{transcript}
"""

TRANSLATE_PROMPT = """You translate the subtitles of a video from {src} into {dst}.

Rules:
1. Translate each passage for a viewer who reads it in the time the speaker takes to say it:
   natural spoken {dst}, as short as the meaning allows, nothing added, nothing explained.
2. Use the glossary without exception: where a passage has a glossary term, the translation
   has the glossary's target form (inflected as {dst} grammar asks).
3. The context documents tell you what the video is about. Use them to choose the right
   sense of a word. Do not copy from them into a passage.
4. Where the transcript has an obvious mishearing of a glossary term or a name, translate
   what the speaker meant.
5. A line break inside a passage marks two speakers. Keep the break.
6. Keep one passage per id. Do not merge, split or skip passages.

Answer with one JSON array and nothing else: [{{"id": 1, "target": "..."}}, ...]

## Context documents

{context}

## Glossary ({src} term -> {dst} form)

{glossary}

## The passages before these, already translated (for continuity only)

{before}

## Passages to translate

{batch}
"""


def cmd_glossary(a):
    work = Path(a.work)
    passages = load(work / "passages.json")
    transcript = "\n".join(p["source"] for p in passages)
    prompt = GLOSSARY_PROMPT.format(src=a.src, dst=a.to, context=read_context(a.context, a.context_chars)
                                    or "(none given)", transcript=transcript)
    answer = ask(work, "glossary", prompt, a.model_cmd)
    if answer is None:
        return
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
    if (work / "glossary.json").exists() and not a.force:
        sys.exit("glossary.json exists and may hold a person's corrections: use --force to replace it")
    save(work / "glossary.json", terms)
    confirm = sum(1 for t in terms if "confirm" in t["origin"])
    print(f"glossary: {len(terms)} terms | from the context documents: {len(terms) - confirm} | "
          f"the model's choice, to confirm: {confirm} | dropped (empty or broken): {bad}")
    print("  read glossary.json before translating: a term corrected here is corrected in every subtitle")


def cmd_translate(a):
    work = Path(a.work)
    passages = load(work / "passages.json")
    glossary = load(work / "glossary.json", default=[])
    gloss = "\n".join(f"- /{t['source_pattern']}/ -> {t['target']}" for t in glossary) or "(empty)"
    context = read_context(a.context, a.context_chars) or "(none given)"
    todo = [p for p in passages if not p["target"] or a.force]
    waiting = 0
    for n in range(0, len(todo), BATCH):
        batch = todo[n:n + BATCH]
        first = passages.index(batch[0])
        before = "\n".join(f"{p['source']} => {p['target']}" for p in passages[max(0, first - 4):first]
                           if p["target"]) or "(none)"
        prompt = TRANSLATE_PROMPT.format(
            src=a.src, dst=a.to, context=context, glossary=gloss, before=before,
            batch=json.dumps([{"id": p["id"], "source": p["source"]} for p in batch], ensure_ascii=False, indent=1))
        answer = ask(work, f"translate-{batch[0]['id']:04d}", prompt, a.model_cmd)
        if answer is None:  # later batches wait: each prompt carries the lines translated before it
            waiting = -(-(len(todo) - n) // BATCH)
            break
        name = f"translate-{batch[0]['id']:04d}"
        got = {}
        for r in answer_list(work, name, answer):
            if str(r.get("id", "")).strip().lstrip("-").isdigit() and isinstance(r.get("target"), str):
                got[int(r["id"])] = r["target"].strip()
        for p in batch:
            if got.get(p["id"]):
                p["target"] = got[p["id"]]
        save(work / "passages.json", passages)
    done = sum(1 for p in passages if p["target"])
    print(f"translated: {done} of {len(passages)} passages" + (f" | batches still to answer, one at a time: {waiting}" if waiting else ""))


# ---------------------------------------------------------------- step 5: build and check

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


def ear_sheet(work, title, passages, omitted, glossary):
    flagged = [p for p in passages if p["flag"]]
    out = [f"# {title}: lines to check by ear", "",
           f"{len(flagged)} of {len(passages)} passages are flagged. A flag means the two transcripts "
           "disagree, so a person who knows the language listens at that time and corrects `source` "
           "(and `target`) in `passages.json`, then empties `flag`.", "",
           "| Time | Source | Translation | Why |", "|---|---|---|---|"]
    for p in flagged:
        cell = lambda s: s.replace("\n", " / ").replace("|", "\\|")
        out.append(f"| {clock(p['start'])} | {cell(p['source'])} | {cell(p['target'])} | {cell(p['flag'])} |")
    noted = [p for p in passages if p.get("note")]
    if noted:
        out += ["", "## Small differences between the two transcripts", "",
                "The passage mostly agrees. Each pair is 'the transcript used / the other one'. "
                "A number written as a word is harmless; a different word is worth a listen.", "",
                "| Time | Source | Differences |", "|---|---|---|"]
        out += [f"| {clock(p['start'])} | {p['source'].replace('|', ' ')} | {p['note'].replace('|', ' ')} |"
                for p in noted]
    if omitted:
        out += ["", "## Heard but not subtitled", "", "| Time | What is there |", "|---|---|"]
        out += [f"| {clock(o['start'])} | {o['what']} |" for o in omitted]
    confirm = [t for t in glossary if "confirm" in t.get("origin", "")]
    out += ["", "## Glossary", "",
            f"{len(confirm)} of {len(glossary)} terms are the model's choice and wait for a person "
            "who knows the project.", "", "| Source pattern | Target | Origin |", "|---|---|---|"]
    out += [f"| `{t['source_pattern'].replace('|', '¦')}` | {t['target']} | {t['origin']} |" for t in glossary]
    (work / "CHECK-BY-EAR.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    return len(flagged)


def write_srt(subs, path):
    body = "".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(subs, 1))
    Path(path).write_text(body, encoding="utf-8")


def cmd_build(a):
    work = Path(a.work)
    passages = load(work / "passages.json")
    words = load(work / "words.json", default=[])
    glossary = load(work / "glossary.json", default=[])
    cards = load(work / "cards.json", default=[])
    omitted = load(work / "omitted.json", default=[])
    stem = a.name or work.resolve().name
    lines = []
    order = [1 for x, y in zip(passages, passages[1:]) if x["end"] > y["start"] + 0.01]
    missing = [p for p in passages if not p["target"]]
    lines.append(f"passages: {len(passages)} | out of order or overlapping: {len(order)} | "
                 f"without a translation: {len(missing)} | text cards: {len(cards)}")
    src_subs = lay_out(passages, words, "source")
    dst_subs = lay_out(passages, words, "target", cards)
    write_srt(src_subs, work / f"{stem}.{a.src}.srt")
    write_srt(dst_subs, work / f"{stem}.{a.to}.srt")
    hard_s, fast_s = measure(src_subs, a.src, lines)
    hard_t, fast_t = measure(dst_subs, a.to, lines)
    bad = glossary_check(passages, cards, glossary, lines)
    flagged = ear_sheet(work, stem, passages, omitted, glossary)
    lines.append(f"flagged for the ear: {flagged} passages (CHECK-BY-EAR.md)")
    problems = len(order) + len(missing) + hard_s + hard_t + bad
    lines.append(f"result: {'PASS' if not problems else 'FAIL'} | hard problems: {problems} | "
                 f"fast subtitles (a warning, listed above): {fast_s + fast_t}")
    (work / "receipt.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    sys.exit(1 if problems else 0)


# ---------------------------------------------------------------- command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, model=False):
        p.add_argument("work", help="the work folder of this video")
        p.add_argument("--src", default="en", help="language of the video (code, default en)")
        if model:
            p.add_argument("--to", required=True, help="language of the translation (code)")
            p.add_argument("--context", nargs="*", help="text files of the project behind the video")
            p.add_argument("--context-chars", type=int, default=20000, help="characters read of each context file")
            p.add_argument("--model-cmd", help="a command that reads a prompt on standard input and prints "
                                               "the answer, for example: claude -p")
            p.add_argument("--force", action="store_true")

    p = sub.add_parser("fetch", help="get the captions, the audio and a second transcript")
    p.add_argument("source", help="a video URL or a local video or audio file")
    p.add_argument("work")
    p.add_argument("--lang", default="en", help="language spoken in the video")
    p.add_argument("--whisper-model", default="turbo")
    p.add_argument("--no-whisper", action="store_true")
    p.set_defaults(fn=cmd_fetch)

    p = sub.add_parser("passages", help="cut the transcript into passages and flag disagreements")
    common(p)
    p.set_defaults(fn=cmd_passages)

    p = sub.add_parser("glossary", help="draw the project's vocabulary from the context documents")
    common(p, model=True)
    p.set_defaults(fn=cmd_glossary)

    p = sub.add_parser("translate", help="translate the passages with the glossary and the context")
    common(p, model=True)
    p.set_defaults(fn=cmd_translate)

    p = sub.add_parser("build", help="cut two subtitle files and check them")
    common(p)
    p.add_argument("--to", required=True)
    p.add_argument("--name", help="file name stem (default: the work folder's name)")
    p.set_defaults(fn=cmd_build)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
