<p align="center">
  <img src="docs/readme/hero.png" alt="Subtitle Anything as a pipeline. In: a video, as a link or a file, and its context. Step 1: two transcripts of the sound, a speech model and the platform's captions, with one line that only one of them has. Step 2: a first pass whose confidence is low where the transcripts disagree and where the model is unsure, and which asks for what is missing. Step 3: the context becomes a brief and a glossary, derived by the model and confirmed by you. Step 4: the educated pass and a review table with a code, a time that opens the video, the line and your answer. Out: captions and subtitles as .srt files." width="100%">
</p>

# Subtitle Anything

Captions and subtitles for any video, in any language, made the way a translator works.

Automatic captions hear the words and know nothing of the piece. They do not know its subject, who speaks, or how its makers spell their own terms, and every name and coined word shows it. This flow starts where a translator starts. It finds what it does not know and asks you for it. It writes a brief and a glossary from what you bring, writes every line from that brief, and has its strongest model read the whole once more. Then it gives you a short table of the lines that still need a human ear, each with a link to its second of the video.

```bash
python3 subflow.py run work --video https://youtu.be/IQMZWq-zUzs --to ro --model-cmd "claude -p"
```

```bash
python3 subflow.py run work --video talk.mp4 --model-cmd "claude -p"
```

The first command translates. The second names no language, so it writes captions in the language spoken. Each run stops twice for you, and the same command goes on from where it stopped.

I built the first version to subtitle a documentary whose makers had their own words for the things in it. I knew which document to bring: a written statement that already gave most of those words in the other language. Someone else may not know what to bring, so the flow now works that out and asks. None of that film's text is in this repository.

## What goes in, what comes out

| | What | How |
|---|---|---|
| In | A video | `--video` takes a link that [yt-dlp](https://github.com/yt-dlp/yt-dlp) reads (YouTube, Vimeo and many other sites, or a direct link to a media file) or a file that `ffmpeg` reads (mp4, mov, mkv, webm, mp3, wav and the other common formats) |
| In | The language spoken | The speech model says which it heard. `--src` overrides it |
| In | Its context | Documents, notes, your spoken answers, as text files in `work/context/`. The first stop tells you what to bring |
| In, optional | Captions you already have | `--captions file.srt` or `.vtt`. They take the place of the platform's captions in the comparison |
| Out | Captions | `<name>.<language spoken>.srt`: the transcript with mishearings put right and names spelled as the project writes them |
| Out | Subtitles | `<name>.<language you name>.srt`, when you name one with `--to` |
| Out | The record | `brief.md`, `glossary.json`, `receipt.txt` and the two pages for you, `GAPS.md` and `REVIEW.md` |

## The flow

| | Step | What happens | What it leaves |
|---|---|---|---|
| 1 | Two transcripts | A speech model writes a transcript from the sound. From a platform come its captions: the ones a person typed if there are any, the automatic ones if not. The two are lined up word by word. | `passages.json`, with a flag where one transcript has a line the other lacks |
| 2 | First pass | A model does every passage with no knowledge of the project and gives each line a confidence from 0 to 1, with its doubt in one sentence. The script lowers the confidence where the transcripts disagree. | a first version and a confidence for every passage |
| 3 | **Stop: what is missing** | From the doubts, the lead model says what would settle them. The script lays it out as a page. | `GAPS.md` |
| 4 | Brief and glossary | From what you brought, the lead model writes a brief of about 300 words: what the piece is, who speaks and how, the line of the argument, the choices that must hold in every line. Then it lists the project's vocabulary, with one form for every term. | `brief.md`, `glossary.json` |
| 5 | Educated pass, supervising read | A model writes every line again from the brief, the glossary and your material. Then the lead model reads the whole once, as a viewer will, and names the lines that should change. | the captions, the translation, the lines in question |
| 6 | **Stop: the review** | The script cuts and times the subtitles, checks every glossary term in every line, and lists what a person still has to decide. | the `.srt` files, `receipt.txt`, `REVIEW.md` |

### The first stop: what is missing

`GAPS.md` opens with the confidence over the length of the video, one block for each stretch, at the lowest confidence in it. A low block is a place where the first pass did not know.

```
▇▇▅▅▆▇▅▃▇▂
0:00  4:53
```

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

Every item has a code and says what it is, for example "C03 · Please send the narration script or the makers' corrected transcript of the video". The code lets you point at an item. The name says what it is.

You answer in one of two ways. Put files into `work/context/`: any text file, in any language. Or talk: answer the items aloud, in any order, and save the dictation as `work/context/notes.md`. Then run the command again. With nothing to bring, run it with `--no-context`, and the brief is written from the transcript alone.

### The second stop: the review

`REVIEW.md` shows the confidence before and after what you brought, and then two tables.

**Lines to listen to.** A line that one transcript has and the other lacks. A word the two transcripts hear differently. A line the supervising read questions, with its reason and a suggested line. A line the educated pass is still unsure of. Each row has a code, the time, the words as transcribed, the result, and the one thing to decide. The time is a link that opens the video five seconds before the line: on YouTube and Vimeo, and for a local file that a browser plays. For other sources it is the time alone.

**Terms to confirm.** Every glossary form that the model chose itself, with the place it is first heard. A name that stays as it is in the other language is not listed.

Open the links and talk it through, or write. Each answer is one command, which you or the assistant you work with can run:

| Your answer | Command |
|---|---|
| It is correct as it stands. | `python3 subflow.py resolve work R01` |
| These are the words that are said. | `python3 subflow.py resolve work R02 --said "the words"` |
| Nothing is said there. | `python3 subflow.py resolve work R08 --remove` |
| The suggested line is right. | `python3 subflow.py resolve work R03 --accept` |
| The line should read like this. | `python3 subflow.py resolve work R04 --line "the line"` |
| The term has this form. | `python3 subflow.py resolve work G03 --form "the form"` |
| Everything I did not name is correct. | `python3 subflow.py resolve work --rest` |

Run `run` again. It writes the lines you corrected anew and builds the files. An answered item leaves the page and every item keeps its code. Before you upload anything, `python3 subflow.py watch work` puts the video beside the subtitle file and tells you how to open both in VLC.

### The checks behind the receipt

`build` cuts each passage into subtitles of at most two lines of 42 characters, timed by the words, and measures them: line length, reading speed, overlaps. Then it goes through every passage where the source has a glossary term and looks for the term's form in the result. For a language that inflects, the glossary holds a pattern for the forms. A line that uses another word for a term fails the build, with the time and the line.

```
passages: 61 | out of order or overlapping: 0 | without a translation: 0 | text cards: 0
en: 74 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 0 | under 1 s: 0 | overlaps: 0
ro: 76 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 2 | under 1 s: 0 | overlaps: 0
    00:00:36,817  22.1 c/s  'Nimeni nu le poate citi,\ndarămite înțelege.'
    00:00:43,100  21.6 c/s  'A desenat deja o hartă\na literaturii medicale.'
glossary: 24 terms, 24 occur in the video, 56 occurrences checked, 0 mismatches
unsure passages: 3 after the first pass, 0 after the educated pass
supervising read: done | lines it questions, still open: 0
for a person (REVIEW.md): 0 lines to listen to, 19 terms to confirm
result: PASS | hard problems: 0 | fast subtitles (a warning, listed above): 2
```

## Which model does what

The flow has three kinds of model work, and each can have its own model.

| Role | What it does | Option | What I use |
|---|---|---|---|
| Lead | Understands the whole: what is missing, the brief, the glossary, the supervising read. Four requests for a short video | `--lead-cmd` | The strongest model you have. Claude Fable, or its equal |
| Interpret | Writes every line of the educated pass, with the brief, the glossary and your material in each request | `--interpret-cmd` | A strong model. Claude Opus, or its equal |
| Bulk | The first pass, which needs no knowledge and only has to be honest about its doubts | `--bulk-cmd` | A fast, inexpensive model. Claude Sonnet, or its equal |

```bash
python3 subflow.py run work --video https://youtu.be/IQMZWq-zUzs --to ro \
  --lead-cmd "claude -p --model claude-fable-5-2" \
  --interpret-cmd "claude -p --model claude-opus-5-5" \
  --bulk-cmd "claude -p --model claude-sonnet-5-5"
```

`--model-cmd` serves every role that has no command of its own, so one model for everything works too. The split follows where the understanding is needed. The few requests that decide what the piece is go to the best model. The many requests that write lines get that understanding handed to them as a brief. The first pass needs no knowledge of the piece, so a small model does it.

If a coding agent runs the flow for you, let it be the lead as well. It can read `GAPS.md` with you, look for the public material itself, take your spoken answers and run the `resolve` commands.

Each request is written to `work/prompts/` as a plain text file before anything is sent, so you can read what a model is asked. A role with no command stops and names the file where its answer goes. Paste the prompt into the assistant you use, save the answer in that file and run the command again. A long video goes in batches of 40 passages, one at a time, because each request carries the lines done before it. If a prompt changes, because you corrected the transcript or the glossary, the old answer is removed and the step asks again.

## Quick start

The script needs Python 3 and nothing else. The outside tools are named where they are used:

- A link needs [yt-dlp](https://github.com/yt-dlp/yt-dlp). A file needs `ffmpeg`.
- The transcript from the sound needs the `whisper` command ([openai-whisper](https://github.com/openai/whisper)). Without it the flow runs on captions alone and tells you that nothing was compared.
- The model steps need a language model. Which one is your choice.

Try it without any of them. The folder `examples/bakery` holds an invented one-minute talk as two transcripts, and the tests carry a stand-in for the model:

```bash
git clone https://github.com/vnicolescu/subtitle-anything.git
cd subtitle-anything
cp -r examples/bakery work
python3 subflow.py run work --to fr --model-cmd "python3 tests/fake_model.py"
cp work/bakery-notes.md work/context/
python3 subflow.py run work
```

The first `run` stops at `work/GAPS.md`. The second stops at `work/REVIEW.md`. The stand-in does not translate. It writes the English in capital letters with the glossary's forms put in, so you can see every page and file the flow makes. Leave out `--to fr` and you get the caption route.

Every step is also a command of its own (`fetch`, `passages`, `first`, `gaps`, `brief`, `glossary`, `translate`, `supervise`, `build`), for when you want to repeat one.

## Text on screen

`tools/find_cards.py VIDEO OUTDIR` finds stretches of light text on a dark screen and saves three frames of each. It looks at the picture only, so a card with a voice over it is found too. Type what the frames show into `work/cards.json`, with the translation, and `build` puts it into the translated file for the time the card is on screen. It needs `ffmpeg` and `numpy`.

## The files of a work folder

```
work/
  flow.json         the video, the languages, the model commands
  audio.m4a         the sound
  whisper.json      the transcript from the sound
  captions.vtt      the platform's captions, or the ones you gave
  words.json        every word with its time
  passages.json     the one source: start, end, source, caption, target, both confidences, flag, note, concern
  gaps.json         what the first stop asks for        -> GAPS.md
  context/          what you bring: any text files
  brief.md          what the piece is, in about 300 words. Correct it by hand if it is wrong
  glossary.json     source_pattern, target, target_pattern, origin
  review.json       the codes of the review items       -> REVIEW.md
  cards.json        optional: text on screen
  omitted.json      optional: what is heard and not subtitled, [{"start": 58, "what": "two people talk at once, far from the microphone"}]
  prompts/          every request and every answer
  <name>.<language>.srt   receipt.txt
```

`passages.json` is the only place a line lives. The subtitle files are built from it each time and never edited by hand.

## What was verified, and what was not

The claim is the method: a brief, a glossary agreed with a person, a second reader, and a check by ear at the places a machine can point to. What a given result is worth depends on the models and on the person at the two stops.

- 28 tests pass (`python3 -m unittest discover -s tests`). They cover both caption formats, captions from an `.srt` file, the comparison, the confidence, the links, the three roles, the layout, the glossary check, and both routes end to end on the bakery sample with the two stops and every kind of answer.
- **A YouTube link, translated, three models.** The film in `examples/next-shape-of-science` is mine, five minutes, English to Romanian. The run got the link and no language. The speech model heard English, and the captions I had typed came from YouTube. Of 62 passages the first pass was unsure of 7, and the first stop asked for 9 things. I brought two documents. The brief then chose between the two hearings in three places ("in seconds", "weighed it", "start to count"), and my typed captions have the same words in all three. The supervising read questioned 2 of 62 lines and gave a reason and a suggested line for both: a pronoun that changes the sense, and a slang verb in a calm narration. The first stop took 4 minutes, most of them the speech model on a processor. The second took 3. The files in that folder are that run.
- Six items of that review were answered from my typed captions, without listening. That works only because a typed transcript existed. I read the two lines in question and took both suggestions with `--accept`. 19 Romanian terms still wait for my read. Treat the example as a sample of the files and pages. It is not a finished translation.
- **A local file, captions only.** A 150-second cut of a recorded talk as `.mkv`, no language named, no context: 16 passages, the language heard, a brief from the transcript alone, 24 subtitles, build PASS, 3 minutes. The other formats go through the same `ffmpeg` call and were not each run.
- **A direct link to a media file.** An `.mp3` served from my own machine was fetched and transcribed, and its language was heard. That run stopped there.
- No professional subtitler has judged a result yet. Nobody without translation experience has used the first stop yet.
- The confidence is the model's own figure, lowered by what the script measured. I did not measure how well the model's figure predicts its errors.
- Not tried: a link from a platform other than YouTube, and automatic captions through `run` from a link. The reader for automatic captions was run on one real file of that kind (2,576 words, no repeated line). The link to a second on Vimeo follows Vimeo's own form and was not opened.
- In translation mode the captions in the language spoken are written by the model in the same request as the translation. In the example they differ from the transcript in 6 of 61 passages, all of them punctuation, capitals or spacing. The glossary check covers the translation only.
- `tools/find_cards.py` ran on one video and found six stretches. Nobody compared them with the video.
- A subtitle faster than 20 characters a second is a warning. The build lists it and passes. Shortening it is the translator's work.

## Limits

- The comparison finds a line that one transcript has and the other does not. It cannot find a word that both transcripts get wrong. The first pass, the brief and the supervising read can catch some of those by sense. None of them is certain to.
- With one transcript only, nothing is flagged by comparison.
- The origin of a glossary term is what the model says it is. The script does not look the form up in your document. A form the model chose is listed for you to confirm.
- The glossary check proves that a term has its form. It does not prove that the sentence around it is right.
- The supervising read is one model's reading. It is told to leave taste alone, and it can still be wrong. Its lines are questions for you, and the build never applies one by itself.
- A long video is read by the supervising model in parts of 150 passages, so a contradiction between two distant parts can escape it.
- Two speakers in one subtitle are written by hand: put a line break in the passage, with a dash before each speaker, and the passage is never split. Each of the two lines must then fit 42 characters, or the build fails and says so.
- An answer of a model that cannot be read is moved aside as `.bad.txt`, and the next run asks again.
- Other people's videos: the script reads captions and sound from a link to make subtitles. Whether you may publish those subtitles is between you and whoever owns the video.

## Licence

MIT. See [LICENSE](LICENSE).
