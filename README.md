<p align="center">
  <img src="docs/readme/hero.png" alt="Subtitle Translation Flow: two transcripts of the same speech with one line that only one of them has, a glossary that gives each term one form, and a subtitle built from both." width="100%">
</p>

# Subtitle Translation Flow

One Python script that translates the subtitles of a video with the vocabulary of the project behind it, and then checks its own work. You give it the video and the documents of the project: a statement, a README, a plan, a paper. It gives back two subtitle files, a list of the lines a person should listen to, and a receipt.

```bash
python3 subflow.py fetch https://youtu.be/IQMZWq-zUzs work --lang en
python3 subflow.py passages work
python3 subflow.py glossary work --to ro --context project/README.md project/PLAN.md
python3 subflow.py translate work --to ro --context project/README.md project/PLAN.md
python3 subflow.py build work --to ro
```

The last command prints the receipt. This is the one for a five-minute film of mine, English to Romanian (the files are in `examples/next-shape-of-science`):

```
passages: 74 | out of order or overlapping: 0 | without a translation: 0 | text cards: 0
en: 78 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 0 | under 1 s: 0 | overlaps: 0
ro: 82 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 0 | under 1 s: 0 | overlaps: 0
glossary: 17 terms, 17 occur in the video, 39 occurrences checked, 0 mismatches
flagged for the ear: 0 passages (CHECK-BY-EAR.md)
result: PASS | hard problems: 0 | fast subtitles (a warning, listed above): 0
```

I made it to subtitle a documentary whose makers had their own words for the things in it. The project had a written statement that already gave most of those words in the other language. So the statement became a glossary, the glossary went into every translation request, and a script checked afterwards that every term came out the same way every time. None of that film's text is in this repository.

## What it does, step by step

Each step is one command and leaves its files in the work folder. You can open them, correct them by hand and run the next step.

| Step | What it reads | What it leaves |
|---|---|---|
| `fetch` | a video URL or a local file | `captions.vtt` (the platform's captions, when there are any), `audio.m4a`, `whisper.json` (a second transcript with a time for every word) |
| `passages` | the two transcripts | `passages.json`: the speech cut into sentences, with a flag where the two transcripts disagree. Also `words.json`, the time of every word |
| `glossary` | the project's documents and the transcript | `glossary.json`: each term of the project, the one form it takes in the other language, and where that form comes from |
| `translate` | the passages, the glossary, the documents | `passages.json` gains a translation for each passage |
| `build` | the passages and the glossary | two `.srt` files, `CHECK-BY-EAR.md`, `receipt.txt` |

**Two transcripts.** A speech model invents lines over music and mishears coined words. Automatic captions make other mistakes. `passages` lines the two up word by word over the whole video. A passage where they share under 75 % of the words is flagged. A passage where they differ by a word or two is listed with the two readings side by side. On my film, Whisper wrote three lines at the end that nobody says ("We are trying to disability." is one), and all three were flagged. The list of small differences had 11 rows: three real mishearings ("Archive" for arXiv, "waited" for "weighed it", "publish" for "published") and eight numbers or spellings.

**The glossary.** The request asks a model for the vocabulary that is specific to this video: names, titles, coined terms, ordinary words used in a fixed sense. Where a project document already gives the form in the other language, that form is taken and the document is named. Where none does, the model chooses and the term is marked "to confirm". Read `glossary.json` before you translate. A term corrected there is corrected in every subtitle.

**The check.** `build` cuts each passage into subtitles of at most two lines of 42 characters, timed by the words, and measures them: line length, reading speed, overlaps. Then it goes through every passage where the source has a glossary term and looks for the term's form in the translation. For a language that inflects, the glossary holds a pattern for the forms (`afirma[țt]i\w*` finds "afirmație", "afirmații", "afirmației"). A translation that uses another word for a term fails the build, with the time and the line.

**The ear.** `CHECK-BY-EAR.md` lists the flagged passages, the small differences and the glossary terms that wait for someone who knows the project. A person who knows the language listens at those times and corrects `passages.json`. The script cannot do this part, and it says how much of it is left.

## Quick start

The script needs Python 3 and nothing else. The outside tools are named where they are used:

- `fetch` from a URL needs [yt-dlp](https://github.com/yt-dlp/yt-dlp). From a local file it needs `ffmpeg`.
- The second transcript needs the `whisper` command ([openai-whisper](https://github.com/openai/whisper)). Without it the flow runs on the captions alone and tells you that nothing was compared.
- `glossary` and `translate` need a language model. Which one is your choice.

Try it without any of them. The folder `examples/bakery` holds an invented one-minute talk as two transcripts, and the tests carry a stand-in for the model:

```bash
git clone https://github.com/vnicolescu/subtitle-translation-flow.git
cd subtitle-translation-flow
cp -r examples/bakery work
python3 subflow.py passages work
python3 subflow.py glossary work --to fr --context work/bakery-notes.md --model-cmd "python3 tests/fake_model.py"
python3 subflow.py translate work --to fr --context work/bakery-notes.md --model-cmd "python3 tests/fake_model.py"
python3 subflow.py build work --to fr
```

The stand-in does not translate. It writes the English in capital letters with the glossary's forms put in, so you can see every file the flow makes, and one flagged line that the speech model invented over the closing music.

## The model step, two ways

Each request is written to `work/prompts/` as a plain text file before anything is sent, so you can read what the model is asked.

1. **A command.** `--model-cmd` names any command that reads a prompt on standard input and prints the answer, for example `--model-cmd "claude -p"` or a ten-line script around the API you use.
2. **A file.** Without `--model-cmd` the step stops and names the file where the answer goes. Paste the prompt into the assistant you use, or let a coding agent that works in the folder answer it, save the answer in that file and run the step again. A long video is translated in batches of 40 passages, one batch at a time, because each request carries the lines translated before it.

If a prompt changes, because you corrected the transcript or the glossary, the old answer is removed and the step asks again.

## Text on screen

`tools/find_cards.py VIDEO OUTDIR` finds stretches of light text on a dark screen and saves three frames of each. It looks at the picture only, so a card with a voice over it is found too. Type what the frames show into `work/cards.json`, with the translation, and `build` puts it into the translated file for the time the card is on screen. It needs `ffmpeg` and `numpy`.

## The files of a work folder

```
work/
  captions.vtt      the platform's captions
  audio.m4a         the sound, for the second transcript
  whisper.json      the second transcript
  words.json        every word with its time (from the transcript used)
  passages.json     the one source: start, end, source, target, flag, note
  glossary.json     source_pattern, target, target_pattern, origin
  cards.json        optional: text on screen
  omitted.json      optional: what is heard and not subtitled, [{"start": 58, "what": "a few words off microphone"}]
  prompts/          every request and every answer
  <name>.<src>.srt  <name>.<to>.srt  CHECK-BY-EAR.md  receipt.txt
```

`passages.json` is the only place a line is corrected. The subtitle files are built from it each time and never edited by hand.

## What was verified, and what was not

- 18 tests pass (`python3 -m unittest discover -s tests`). They cover both caption formats, the comparison, the layout, the glossary check and the whole flow on the bakery sample.
- The flow ran end to end on one real video, the film in `examples/next-shape-of-science`: fetched from YouTube, transcribed with Whisper's `turbo` model, compared with the captions I had typed for it. The file `CHECK-BY-EAR.before-the-ear.md` there is the sheet as the script first wrote it.
- A second run used a local video file and Whisper alone, with no captions to compare: the first 16 passages of a talk, English to German, 9 glossary terms, 15 occurrences checked. In unscripted speech a passage often ends in the middle of a sentence, at a pause. The translation follows that cut.
- The reader for automatic captions was run on one real file of that kind (2,576 words, no repeated line).
- In that example the glossary and the Romanian were written by a model through the file route, and 15 of the 17 glossary terms are the model's choice. No Romanian speaker has read the result yet. Treat it as a sample of the files, not as a finished translation.
- `--model-cmd` was run once with a real model (`claude -p`, a Sonnet model) on the same film: 14 glossary terms, 74 of 74 passages translated in two requests, build PASS. The glossary step took 21 seconds and the translation 45.
- In that run the model named a project document as the origin of 6 terms. The documents are in English and give no Romanian form, so those origins are wrong: the Romanian forms were the model's choice. Read the origin column as a claim and check it.
- `fetch` was tried on YouTube only.
- `tools/find_cards.py` ran on one video and found six stretches. Nobody compared them with the video.
- A subtitle faster than 20 characters a second is a warning, and the build lists it and passes. Shortening it is the translator's work. A one-word line with no silence around it can stay under one second; the receipt counts those.

## Limits

- The comparison finds a line that one transcript has and the other does not. It cannot find a word that both transcripts get wrong.
- With one transcript only, nothing is flagged. Someone reads all of it.
- The origin of a glossary term is what the model says it is. The script does not look the form up in the document.
- The glossary check proves that a term has its form. It does not prove that the sentence around it is right.
- Two speakers in one subtitle are written by hand: put a line break in the passage, with a dash before each speaker, and the passage is never split. Each of the two lines must then fit 42 characters, or the build fails and says so.
- An answer of the model that cannot be read is moved aside as `.bad.txt`, and the next run asks again.
- Other people's videos: the script reads captions and audio from a URL to make subtitles. Whether you may publish those subtitles is between you and whoever owns the video.

## Licence

MIT. See [LICENSE](LICENSE).
