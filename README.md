<p align="center">
  <img src="docs/readme/hero.png" alt="Subtitle Translation Flow in four steps: two transcripts of one video with a line that only one of them has, a first pass whose confidence falls in a few places and asks for what is missing, a glossary with one form for every term, and a review table where each row has a code, a link to its second and an answer." width="100%">
</p>

# Subtitle Translation Flow

Give it a YouTube link and a language. It translates the subtitles, finds the places where it does not know enough, and asks you for what would settle them. Then it translates again with what you brought and hands you a short table of the lines to listen to, each with a link to its second of the video.

```bash
python3 subflow.py run work --url https://youtu.be/IQMZWq-zUzs --to ro --model-cmd "claude -p"
```

The same command is run again after each stop. It reads the work folder and goes on from where it was.

A translator who knows nothing of a project gets most sentences right and the important words wrong. The names, the titles, the coined terms and the ordinary words that the makers use in a fixed sense are the part no model can guess. I first built this for a documentary whose makers had their own words for the things in it, and I knew which document to bring: a written statement that already gave most of those words in the other language. Someone else may not know what to bring. So the flow now works that out and asks. None of that film's text is in this repository.

## The flow

| | Step | What happens | What it leaves |
|---|---|---|---|
| 1 | Two transcripts | The captions come from YouTube: the ones a person typed if there are any, the automatic ones if not. A speech model writes a second transcript from the sound. The two are lined up word by word. | `passages.json`, with a flag where one transcript has a line the other lacks |
| 2 | First pass | A model translates every passage with no knowledge of the project and gives each line a confidence from 0 to 1, with the doubt in one sentence. | a first translation and a confidence for every passage |
| 3 | **Stop: what is missing** | From the doubts, a model writes what would settle them, and the script lays it out as a page. | `GAPS.md` |
| 4 | Glossary | From what you brought, a model lists the project's vocabulary and the one form each term takes in the other language. | `glossary.json` |
| 5 | Educated pass | The same passages are translated again, now with your documents, the glossary and the doubts of the first pass. | the translation |
| 6 | **Stop: the review** | The script cuts and times the subtitles, checks every glossary term in every line, and lists what a person still has to decide. | two `.srt` files, `receipt.txt`, `REVIEW.md` |

### The first stop: what is missing

`GAPS.md` opens with the confidence over the length of the video, one block for each stretch, at the lowest confidence in it:

```
▆▇▅▇▇▅▅▇▇▂
0:00  4:56
```

That is my five-minute film in `examples/next-shape-of-science`. The low block at the end is three lines that the speech model wrote over the closing music and nobody says.

Below the graph the page asks for material, sorted by kind. It leaves a kind out when nothing in the video calls for it.

| Kind | What it asks for |
|---|---|
| The subject | what the piece is about, in the words of its makers |
| The plot | the order of events or of the argument, where a line depends on what came before |
| The people | who speaks and who is named, with the spelling of each name |
| Their backgrounds | what a named person or place is known for, where a line alludes to it |
| Names, titles and coined words | the written form of each, and its form in the other language if one exists |
| Public material | a description, a statement, a press text, a programme note, a web page, an earlier translation |
| Documents that are not published | a script, a transcript the makers corrected, the author's notes |
| Direct questions | one question about one line that a person who knows the piece answers at once |

Every item has a code and says what it is, for example "C05 · Send the original English script, or a corrected transcript of the final 30 seconds". The code is for pointing. The name is what you read. On my film the first pass was unsure of 9 of 77 passages and the page asked for 12 things.

You answer in one of two ways. Put files into `work/context/`: any text file, in any language. Or talk: answer the items aloud, in any order, and save the dictation as `work/context/notes.md`. Then run the command again. With nothing to bring, run it with `--no-context`.

### The second stop: the review

`REVIEW.md` shows the confidence before and after your documents, and then two tables.

**Lines to listen to.** A line that one transcript has and the other lacks, a word the two transcripts hear differently, and a line the educated pass is still unsure of. Each row has a code, a link that opens the video five seconds before the line, the words as transcribed, the translation, and the one thing to decide.

**Terms to confirm.** Every glossary form that the model chose itself, with the place it is first heard. A name that stays as it is in the other language is not listed.

Open the links and talk it through, or write. Each answer is one command, which you or the assistant you work with can run:

| Your answer | Command |
|---|---|
| It is correct as it stands. | `python3 subflow.py resolve work R01` |
| These are the words that are said. | `python3 subflow.py resolve work R02 --said "the words"` |
| Nothing is said there. | `python3 subflow.py resolve work R04 --remove` |
| The term has this form. | `python3 subflow.py resolve work G03 --form "the form"` |
| Everything I did not name is correct. | `python3 subflow.py resolve work --rest` |

Run `run` again. It translates the lines you corrected and builds the files. An answered item leaves the page and every item keeps its code. Before you upload anything, `python3 subflow.py watch work` gets the video beside the subtitle file and tells you how to open both in VLC.

On my film the review had 6 lines and 9 terms. The 6 lines were the three invented ones and three mishearings ("Archive" for arXiv, "waited" for "weighed it", "publish" for "published"). `REVIEW.at-the-stop.md` in the example folder is the page as the script wrote it.

### The checks behind the receipt

`build` cuts each passage into subtitles of at most two lines of 42 characters, timed by the words, and measures them: line length, reading speed, overlaps. Then it goes through every passage where the source has a glossary term and looks for the term's form in the translation. For a language that inflects, the glossary holds a pattern for the forms. A translation that uses another word for a term fails the build, with the time and the line.

```
passages: 74 | out of order or overlapping: 0 | without a translation: 0 | text cards: 0
en: 78 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 0 | under 1 s: 0 | overlaps: 0
ro: 80 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 1 | under 1 s: 0 | overlaps: 0
    00:01:42,230  20.5 c/s  'Acum un agent AI poate trage o afirmație'
glossary: 14 terms, 14 occur in the video, 29 occurrences checked, 0 mismatches
unsure passages: 4 after the first pass, 0 after the educated pass
for a person (REVIEW.md): 0 lines to listen to, 8 terms to confirm
result: PASS | hard problems: 0 | fast subtitles (a warning, listed above): 1
```

## Quick start

The script needs Python 3 and nothing else. The outside tools are named where they are used:

- A link needs [yt-dlp](https://github.com/yt-dlp/yt-dlp).
- The second transcript needs the `whisper` command ([openai-whisper](https://github.com/openai/whisper)). Without it the flow runs on the captions alone and tells you that nothing was compared.
- The four model steps need a language model. Which one is your choice.

Try it without any of them. The folder `examples/bakery` holds an invented one-minute talk as two transcripts, and the tests carry a stand-in for the model:

```bash
git clone https://github.com/vnicolescu/subtitle-translation-flow.git
cd subtitle-translation-flow
cp -r examples/bakery work
python3 subflow.py run work --to fr --model-cmd "python3 tests/fake_model.py"
cp work/bakery-notes.md work/context/
python3 subflow.py run work
```

The first `run` stops at `work/GAPS.md`. The second stops at `work/REVIEW.md`. The stand-in does not translate. It writes the English in capital letters with the glossary's forms put in, so you can see every page and file the flow makes.

## The model step, two ways

Each request is written to `work/prompts/` as a plain text file before anything is sent, so you can read what the model is asked.

1. **A command.** `--model-cmd` names any command that reads a prompt on standard input and prints the answer, for example `--model-cmd "claude -p"` or a ten-line script around the API you use. The folder remembers it.
2. **A file.** Without `--model-cmd` the step stops and names the file where the answer goes. Paste the prompt into the assistant you use, or let a coding agent that works in the folder answer it, save the answer in that file and run the command again. A long video goes in batches of 40 passages, one batch at a time, because each request carries the lines done before it.

If a prompt changes, because you corrected the transcript or the glossary, the old answer is removed and the step asks again. Every step is also a command of its own (`fetch`, `passages`, `first`, `gaps`, `glossary`, `translate`, `build`), for when you want to repeat one.

## Text on screen

`tools/find_cards.py VIDEO OUTDIR` finds stretches of light text on a dark screen and saves three frames of each. It looks at the picture only, so a card with a voice over it is found too. Type what the frames show into `work/cards.json`, with the translation, and `build` puts it into the translated file for the time the card is on screen. It needs `ffmpeg` and `numpy`.

## The files of a work folder

```
work/
  flow.json         the link, the two languages, the model command
  captions.vtt      the platform's captions
  audio.m4a         the sound, for the second transcript
  whisper.json      the second transcript
  words.json        every word with its time
  passages.json     the one source: start, end, source, both translations, both confidences, flag, note
  gaps.json         what the first stop asks for        -> GAPS.md
  context/          what you bring: any text files
  glossary.json     source_pattern, target, target_pattern, origin
  review.json       the codes of the review items       -> REVIEW.md
  cards.json        optional: text on screen
  omitted.json      optional: what is heard and not subtitled, [{"start": 58, "what": "two people talk at once, far from the microphone"}]
  prompts/          every request and every answer
  <name>.<src>.srt  <name>.<to>.srt  receipt.txt
```

`passages.json` is the only place a line lives. The subtitle files are built from it each time and never edited by hand.

## What was verified, and what was not

- 22 tests pass (`python3 -m unittest discover -s tests`). They cover both caption formats, the comparison, the confidence, the links, the layout, the glossary check and the whole flow with its two stops and its answers on the bakery sample.
- The whole flow ran on one real video with a real model: the film in `examples/next-shape-of-science`, English to Romanian, through `claude -p` with a Sonnet model. Each of the two stops was reached in a little over a minute. The files in that folder are that run. I answered the six lines from the captions I had typed for the film, which is the only reason I could answer them without listening.
- Eight Romanian terms in that example still wait to be confirmed, and no Romanian speaker has read the result. Treat it as a sample of the files and pages, and do not treat it as a finished translation.
- The first pass and the page of missing material were written for someone who does not know what a translator needs. Nobody of that kind has used them yet.
- The confidence is the model's own figure, lowered by what the script measured. I did not measure how well the model's figure predicts its errors.
- Captions were fetched from the link for a video with typed captions. The reader for automatic captions was run on one real file of that kind (2,576 words, no repeated line), and not yet through `run` from a link.
- A link that yt-dlp reads from another platform, or a local video file, should work with the speech model alone. The review then shows times without links. This was tried once with a local file, before the two stops existed.
- `tools/find_cards.py` ran on one video and found six stretches. Nobody compared them with the video.
- A subtitle faster than 20 characters a second is a warning, and the build lists it and passes. Shortening it is the translator's work.

## Limits

- The comparison finds a line that one transcript has and the other does not. It cannot find a word that both transcripts get wrong. The first pass catches some of those by sense, and promises none.
- With one transcript only, nothing is flagged by comparison.
- The origin of a glossary term is what the model says it is. The script does not look the form up in your document. A form the model chose is listed for you to confirm.
- The glossary check proves that a term has its form. It does not prove that the sentence around it is right.
- Two speakers in one subtitle are written by hand: put a line break in the passage, with a dash before each speaker, and the passage is never split. Each of the two lines must then fit 42 characters, or the build fails and says so.
- An answer of the model that cannot be read is moved aside as `.bad.txt`, and the next run asks again.
- Other people's videos: the script reads captions and audio from a link to make subtitles. Whether you may publish those subtitles is between you and whoever owns the video.

## Licence

MIT. See [LICENSE](LICENSE).
