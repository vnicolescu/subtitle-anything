<p align="center">
  <img src="docs/readme/hero.png" alt="Subtitle Anything as a pipeline. In: a video, as a link or a file, and your documents if you have any. Step 1: two transcripts of the sound, a speech model and the platform's captions, with one line that only one of them has. Step 2: a first pass whose confidence is low where the transcripts disagree and where the model is unsure. The flow reads the documents, searches the web and asks the rest as a few questions. Step 3: what it learned becomes a brief and a glossary, derived by the model and confirmed by you. Step 4: the educated pass and a review table with a code, a time that opens the video, the line and your answer. Out: captions and subtitles as .srt files." width="100%">
</p>

# Subtitle Anything

Captions and subtitles for any video, in any language, made the way a translator works.

Automatic captions hear the words and know nothing of the piece. They do not know its subject, who speaks, or how its makers spell their own terms, and every name and coined word shows it. A translator starts somewhere else: with what the piece is about. This flow does the same, and it does the reading itself. It reads the documents you have, the video's own page and the public web. It asks you only what it could not find, in at most seven direct questions. Then it writes a brief and a glossary, writes every line from them, and has its strongest model read the whole once more. At the end you get a short table of the lines that still need a human ear, each with a link to its second of the video.

You give a video and name a language. The rest is optional.

**In Claude Code, as a plugin.** Install it once, then ask in plain words.

```
/plugin install subtitle-anything --marketplace vnicolescu/subtitle-anything
```

```
Subtitle this in Romanian: https://youtu.be/IQMZWq-zUzs
```

**As a script,** with any language model that runs from a command line.

```bash
python3 subflow.py run work --video https://youtu.be/IQMZWq-zUzs --to ro --docs notes/ --model-cmd "claude -p"
```

```bash
python3 subflow.py run work --video talk.mp4 --model-cmd "claude -p"
```

The first command translates, and it reads the documents in `notes/` first. The second names no language and gives no documents, so it writes captions in the language spoken from what it finds by itself. `claude -p` is Claude Code's command that reads a request and prints the answer. Any command that does the same works in its place.

With a model command, a run stops at most twice for you, and the same command goes on from where it stopped.

I built the first version to subtitle a documentary whose makers had their own words for the things in it. I knew which document to bring. Someone else may not know, and should not have to: the flow now finds what it can and asks for the rest. None of that film's text is in this repository.

## What you do, and what the flow does

| You | The flow |
|---|---|
| Give a video and name a language | Gets the sound, the platform's captions and the video's own page. Writes a transcript from the sound and compares the two |
| Give documents, if you have any | Reads them and writes the sheet of the piece: the people, the names, the terms, the line of the argument, each with where it comes from |
| | Searches the public web for what the sheet leaves open, and notes the page behind each finding |
| Answer a few questions, each in a line | Writes the brief and the glossary, then every line, then reads the whole once more |
| Listen to the few lines in doubt | Builds the files and checks them |

## What goes in, what comes out

| | What | How |
|---|---|---|
| In | A video | `--video` takes a link that [yt-dlp](https://github.com/yt-dlp/yt-dlp) reads (YouTube, Vimeo and many other sites, or a direct link to a media file) or a file that `ffmpeg` reads (mp4, mov, mkv, webm, mp3, wav and the other common formats) |
| In | The language spoken | The speech model says which it heard. `--src` overrides it |
| In, optional | Documents about the piece | `--docs` takes files and folders: notes, a script, a press text, a programme note. Text, Markdown, `.docx` and `.html` are read as they are, `.pdf` with `pdftotext`. With none, the flow works from the video's page and the web |
| In, optional | Captions you already have | `--captions file.srt` or `.vtt`. They take the place of the platform's captions in the comparison |
| Out | Captions | `<name>.<language spoken>.srt`: the transcript with mishearings put right and names spelled as the project writes them |
| Out | Subtitles | `<name>.<language you name>.srt`, when you name one with `--to` |
| Out | The record | `found/sheet.md`, `found/research.md`, `brief.md`, `glossary.json`, `receipt.txt` and the two pages for you, `QUESTIONS.md` and `REVIEW.md` |

## The flow

| | Step | What happens | What it leaves |
|---|---|---|---|
| 1 | Two transcripts | A speech model writes a transcript from the sound. From a platform come its captions: the ones a person typed if there are any, the automatic ones if not. The two are lined up word by word and cut into passages, one sentence or clause each. | `passages.json`, with a flag where one transcript has a line the other lacks |
| 2 | First pass | A model does every passage with no knowledge of the piece and gives each line a confidence from 0 to 1, with its doubt in one sentence. The script lowers the confidence where the transcripts disagree. | a first version and a confidence for every passage |
| 3 | The sheet | The lead model reads your documents, the video's page, the transcript and the doubts. It lists what the lines depend on, and for each thing what is known, from where, and what is still open. It chooses the kinds of thing for this piece: a person, a coined term, a reference, a figure, a doubtful line. | `found/sheet.md` |
| 4 | Research | A model with a web search looks up the open entries that public material can settle. Each finding names the page it comes from. A finding with no page is dropped. | `found/research.md` |
| 5 | **Stop, if anything is open: a few questions** | The lead model writes at most seven questions that only you can answer. If you gave few documents, it also names up to three that would help most. | `QUESTIONS.md` |
| 6 | Brief and glossary | From all of it, the lead model writes a brief of about 300 words: what the piece is, who speaks and how, the line of the argument, the choices that must hold in every line. Then it lists the vocabulary of the piece, with one form for every term. | `brief.md`, `glossary.json` |
| 7 | Educated pass, supervising read | A model writes every line again from the brief, the glossary and the material. Then the lead model reads the whole once, as a viewer will, and names the lines that should change. | the captions, the translation, the lines in question |
| 8 | **Stop: the review** | The script cuts and times the subtitles, checks every glossary term in every line, and lists what a person still has to decide. | the `.srt` files, `receipt.txt`, `REVIEW.md` |

### The first stop: a few questions

The flow asks last, after it has read and searched. `QUESTIONS.md` opens with what it did, and then asks.

```
Before it asks, the flow read 2 documents of yours, read the video's own page,
searched the web (9 searches, 12 findings). It knows 25 things about the piece.
6 questions are left for you.
```

This is the page of the example before I answered it, kept as `QUESTIONS.at-the-stop.md`. The `QUESTIONS.md` beside it is the same page afterwards, with each answer under its question.

A question is about one thing, offers the likely answer, and gives the time of its line as a link:

> **Q03 · For "loop" (the small checking programs, from about 2:00 onward), do you want the Romanian "buclă" or the English word "loop" kept?**

Under each question is its command, ready to paste:

```bash
python3 subflow.py answer work Q03 "buclă"
```

Answer what you know and skip the rest. Your answers go first in everything the models read after that, and they overrule every other source. Below the questions the page shows the sheet, so you can see what the flow believes. If an entry is wrong, correct it the same way, with the entry's code: `python3 subflow.py answer work E21 "the name is arXiv"`.

What the flow does to keep the list short:

- A word that the two transcripts hear differently is not asked when a person typed the captions. Their word is the likely one. If the finished line takes it, the review lists the place under "Settled without you". If it does not, the line is one to listen to.
- A thing that a document, the video's page or a web page settles is not asked.
- Whether a line is spoken at all is not asked here. The review asks it, with a link to the second.
- What you answered is kept apart from the questions. If you bring documents later and the flow asks anew, it does not ask the same thing again.
- When you gave few documents, the page names the ones worth finding, exactly: "the narration script", and never "background material".
- With nothing left to ask, the run does not stop here at all.

Then run the same command again. To go on without answering, add `--no-questions`. To bring more documents at this point, run with `--docs` again and the flow reads everything anew before it asks. Answers and documents count until the brief is written. After that the flow says that it no longer reads them, and you change a line or a term in the review.

The search sends names from your video to a search engine. For a piece that is not public yet, turn it off with `--research-cmd none`. What the flow finds on the web is not checked by a person. It is marked as found in every request, apart from your documents and your answers, and `found/research.md` lists each finding with its page.

### The second stop: the review

`REVIEW.md` shows the confidence before and after the flow knew the piece, and then what is left for you.

**Lines to listen to.** A line that one transcript has and the other lacks. A word the two transcripts hear differently, with the hearing the line now follows. A line the supervising read questions, with its reason and a suggested line. A line the educated pass is still unsure of. Each row has a code, the time, the words as transcribed, the result, and the one thing to decide. If you answered a question about that line at the first stop, your answer stands beside it. The time is a link that opens the video five seconds before the line: on YouTube and Vimeo, and for a local file that a browser plays. For other sources it is the time alone.

**Terms to confirm.** Every glossary form that the model chose itself, in the order the terms are heard. Names and coined words come first, then ordinary words that the piece uses in a fixed sense. If a list reads right, one command under it confirms the whole list. A name that stays as it is in the other language is not listed.

**A line without its glossary form.** If a line you corrected or accepted lacks the form of a glossary term, the checks fail, and the line is listed with the form it needs.

**Settled without you.** The places where the speech model and typed captions differ and the line took the captions' word. Nothing is asked. They are listed so that you can look.

Open the links and talk it through, or write. Each answer is one command. The page prints them with your folder and your codes, so you can paste them:

| Your answer | Command |
|---|---|
| It is correct as it stands. | `python3 subflow.py resolve work R01` |
| These are the words that are said. | `python3 subflow.py resolve work R02 --said "the words"` |
| Nothing is said there. | `python3 subflow.py resolve work R08 --remove` |
| The suggested line is right. | `python3 subflow.py resolve work R03 --accept` |
| The line should read like this. | `python3 subflow.py resolve work R04 --line "the line"` |
| The term has this form. | `python3 subflow.py resolve work G03 --form "the form"` |
| Everything I did not name is correct. | `python3 subflow.py resolve work --rest` |

Run `run` again. It writes the lines you corrected anew and builds the files. An answered item leaves the page and every item keeps its code. When one answer also closes a second item about the same line, the command says so. Before you upload anything, `python3 subflow.py watch work` puts the video beside the subtitle file and tells you how to open both in VLC.

### The checks behind the receipt

`build` cuts each passage into subtitles of at most two lines of 42 characters, timed by the words, and measures them: line length, reading speed, overlaps. Then it goes through every passage where the source has a glossary term and looks for the term's form in the result. For a language that inflects, the glossary holds a pattern for the forms. A line that uses another word for a term fails the build, with the time and the line.

```
passages: 61 | out of order or overlapping: 0 | without a translation: 0 | text cards: 0
en: 74 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 0 | under 1 s: 0 | overlaps: 0
ro: 76 subtitles | lines over 42 chars: 0 | over two lines: 0 | faster than 20 chars/s: 2 | under 1 s: 0 | overlaps: 0
    00:00:36,428  21.4 c/s  'Nimeni nu le poate citi,\ndarămite să le înțeleagă.'
    00:00:43,100  21.6 c/s  'A desenat deja o hartă\na literaturii medicale.'
glossary: 24 terms, 24 occur in the video, 49 occurrences checked, 0 mismatches
unsure passages: 6 after the first pass, 5 after the educated pass
supervising read: done | lines it questions, still open: 0
word differences settled by the captions a person typed: 5
for a person (REVIEW.md): 0 lines to listen to, 0 terms to confirm
checks: PASS | hard problems: 0 | fast subtitles (a warning, listed above): 2
```

"checks: PASS" means that the files are well formed and every glossary term has its form. The items for a person are counted on the line above it and are still open.

## Which model does what

The flow has three kinds of model work, and each can have its own model. The research is a fourth request, and by default the lead model does it.

| Role | What it does | Option | What I use |
|---|---|---|---|
| Lead | Understands the whole: the sheet, the questions, the brief, the glossary, the supervising read. Five requests for a short video | `--lead-cmd` | The strongest model you have. Claude Fable, or its equal |
| Research | Searches the web for what the sheet leaves open. One request | `--research-cmd` | The lead model, with a web search allowed |
| Interpret | Writes every line of the educated pass, with the brief, the glossary and your material in each request | `--interpret-cmd` | A strong model. Claude Opus, or its equal |
| Bulk | The first pass, which needs no knowledge and only has to be honest about its doubts | `--bulk-cmd` | A fast, inexpensive model. Claude Sonnet, or its equal |

```bash
python3 subflow.py run work --video https://youtu.be/IQMZWq-zUzs --to ro \
  --lead-cmd "claude -p --model claude-fable-5-2" \
  --interpret-cmd "claude -p --model claude-opus-5-5" \
  --bulk-cmd "claude -p --model claude-sonnet-5-5"
```

`--model-cmd` serves every role that has no command of its own, so one model for everything works too. The split follows where the understanding is needed. The few requests that decide what the piece is go to the best model. The many requests that write lines get that understanding handed to them as a brief. The first pass needs no knowledge of the piece, so a small model does it.

The research needs a model that can search the web. If the lead command starts with `claude`, the flow adds the permission to search and to open pages, and nothing else. For another model, give a command that can search with `--research-cmd`. With `--research-cmd none` the step is skipped. A model that reports no searches is not believed: its findings are left out, and the questions page says that the web was not searched.

Each request is written to `work/prompts/` as a plain text file before anything is sent, so you can read what a model is asked. A role with no command stops and names the file where its answer goes. So the flow also runs with no model command at all, and says so in its first lines. Paste the prompt into the assistant you use, save the answer in that file and run the command again. A long video goes in batches of 40 passages, one at a time, because each request carries the lines done before it. If a prompt changes, because you corrected the transcript or the glossary, the old answer is removed and the step asks again.

## In Claude Code, as a plugin

The repository is also a Claude Code plugin with one skill. The skill tells Claude how to run the flow for you: it runs the script, does the reading, asks you the few questions in the chat, records your answers, and walks you through the review with the links.

```
/plugin install subtitle-anything --marketplace vnicolescu/subtitle-anything
```

On a Claude Code older than 2.1.275, use the two steps: `/plugin marketplace add vnicolescu/subtitle-anything`, then `/plugin install subtitle-anything@subtitle-anything`.

Then ask for what you want, with the video and the language:

```
Subtitle ~/Movies/talk.mp4 in French. The press kit is in ~/Documents/talk-press.
```

Claude asks only for what is missing. It checks the outside tools first and tells you if one has to be installed. It cannot hear the video, so the lines to listen to stay yours: it gives you each one with its link and takes your answer in plain words.

The script and the skill are the same flow. The plugin adds no step and hides none: every file below is written to the work folder either way.

## Quick start, with the script

The script needs Python 3 and nothing else. The outside tools are named where they are used, and one command says which you have:

```bash
python3 subflow.py check
```

- A link needs [yt-dlp](https://github.com/yt-dlp/yt-dlp). A file needs `ffmpeg`.
- The transcript from the sound needs the `whisper` command ([openai-whisper](https://github.com/openai/whisper)). Without it the flow runs on captions alone and tells you that nothing was compared.
- The model steps need a language model. Which one is your choice.

Try it without any of them. The folder `examples/bakery` holds an invented one-minute talk as two transcripts, with one page of notes, and the tests carry a stand-in for the model:

```bash
git clone https://github.com/vnicolescu/subtitle-anything.git
cd subtitle-anything
cp -r examples/bakery work
python3 subflow.py run work --to fr --docs examples/bakery/bakery-notes.md --model-cmd "python3 tests/fake_model.py"
python3 subflow.py answer work Q01 "Yes, pâte lente."
python3 subflow.py run work
```

The first `run` stops with one question, in `work/QUESTIONS.md`: the notes give the French name of one bread and not of the other term. The second stops at `work/REVIEW.md`, with three lines to listen to and no term to confirm, because one form comes from the notes and one from your answer. The stand-in does not translate. It writes the English in capital letters with the glossary's forms put in, so you can see every page and file the flow makes. Leave out `--to fr` and you get the caption route. Add `--research-cmd "python3 tests/fake_model.py"` and leave out `--docs`, and you see the research step with an invented finding.

Every step is also a command of its own (`fetch`, `passages`, `first`, `sheet`, `research`, `questions`, `brief`, `glossary`, `translate`, `supervise`, `build`), for when you want to repeat one. With `--force`, the steps `brief`, `glossary`, `translate` and `supervise` replace what they wrote.

## The words used here

| Word | What it means |
|---|---|
| Passage | One sentence or clause of the transcript, with its start and its end. The flow works passage by passage and cuts subtitles from passages at the end |
| Flag | A mark on a passage that one transcript has and the other lacks. A person listens to it |
| First pass | Every passage done once by a model that knows nothing of the piece. Its doubts show where knowledge is missing |
| Sheet | The list of what the lines depend on, with what is known and what is open |
| Brief | What the piece is, in about 300 words. Every later request carries it |
| Educated pass | Every passage written again, with the brief, the glossary and the material in hand |
| Supervising read | One read of the whole result by the lead model, as a viewer will see it |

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
  context/          your documents, as text, and answers.md with what you answered
  answers.json      your answers, kept apart from the questions
  found/            what the flow found: video-page.md, sheet.md, research.md
  sheet.json        the sheet of the piece
  research.json     the findings of the search, each with its page
  questions.json    what the first stop asks            -> QUESTIONS.md
  brief.md          what the piece is, in about 300 words. Correct it by hand if it is wrong
  glossary.json     source_pattern, target, target_pattern, origin, kind
  review.json       the codes of the review items       -> REVIEW.md
  cards.json        optional: text on screen
  video.mp4         optional: the video beside the subtitles, written by `watch`
  omitted.json      optional: what is heard and not subtitled, [{"start": 58, "what": "two people talk at once, far from the microphone"}]
  prompts/          every request and every answer
  <name>.<language>.srt   receipt.txt
```

`passages.json` is the only place a line lives. The subtitle files are built from it each time and never edited by hand.

## What was verified, and what was not

The claim is the method: learn the piece before writing a line, ask a person only what nothing else settles, agree a glossary, read the whole a second time, and check by ear at the places a machine can point to. What a given result is worth depends on the models and on the person at the two stops.

- 41 tests pass (`python3 -m unittest discover -s tests`). They cover both caption formats, captions from an `.srt` file, the comparison, the confidence, the links, the three roles, documents as `.docx` and `.html`, the research with a search, without one and with an answer that cannot be read, the questions and their answers, answers that outlive new documents, the check of every origin, the layout, the glossary check, commands given out of order, and both routes end to end on the bakery sample with every kind of answer.
- A second reader, a model that had not seen the work, tried to break the flow with the stand-in model: wrong codes, commands out of order, documents given twice or late, a research command that fails or prints nonsense. It found seven faults. Each is fixed and has a test. It did not use real models or the network.
- **A YouTube link, translated, three models, two documents.** The film in `examples/next-shape-of-science` is mine, five minutes, English to Romanian. The run got the link, the language and two of my documents. The speech model heard English, and the captions I had typed came from YouTube. The sheet has 25 entries, 14 of them with something open, 4 of those marked for a search. The research made 9 searches and kept 12 findings. Every finding names its page. Two entries were settled by it: one reference, and "peer review", which got the form "evaluare colegială" with the Romanian Wikipedia page as its origin. Six questions were left for me, all about my own choice of a Romanian word or about what I meant by a line. The first stop took 8 minutes: about 3 for the speech model on a processor, 3 for the search, and the rest for the first pass, the sheet and the questions. The second took 3.
- **The example holds my answers.** The first run went on with `--no-questions`. It ended with 3 lines to listen to and 17 terms to confirm, and the four Romanian forms that the questions ask about were the model's choice. A day later I answered the six questions. The models wrote the brief, the glossary and every line again. In the review I wrote one line myself, removed a "Thank you" that only the speech model had heard, and asked for the word that academics use for "papers". When I saw my answers in their lines, I changed two more. The example is that state: 61 passages, 76 Romanian subtitles, nothing open, checks PASS. Of the 61 lines, 36 differ from the first run.
- **Two of those lines were written by hand.** After the flow says that nothing is open, it has no command that changes a line. I wrote my last two lines into `passages.json` and `glossary.json` myself and ran `build` again.
- **I have not read the whole Romanian file yet.** I read the lines that the review showed me and the lines I changed. Two subtitles are faster than 20 characters a second.
- **Typed captions did what a person would have done.** In five places the speech model and my typed captions differ ("waited" and "weighed it", "Archive" and "arXiv"). The educated pass took the captions' word in all five, and the review lists them without asking. Before the questions step was told that a person typed the captions, it asked three things that those captions answer.
- **The plugin, on a local audio file, no documents.** With the plugin loaded from this folder, I asked Claude Code in one sentence to subtitle a 39-second clip in German. It ran the flow and showed four questions in the chat, each with its code and what it is about, in under two minutes. The research did not run: nothing on that sheet was marked for a search. I then skipped the questions by hand and ran the second half: 5 passages, 8 subtitles, checks PASS, one line to listen to. In that run the lead model named its own brief as the origin of four forms. The script now checks every origin against the documents, the answers and the opened pages, and a form with no real source is listed for you to confirm.
- **The plugin files.** `claude plugin validate` passes, with one note that no icon is set. The install from a marketplace was run from a local copy of this folder, in a separate configuration folder. The install line with the GitHub address was not run. Nobody has used the plugin through a whole review in a conversation yet.
- **A local video file and a direct link,** run before the first half was rewritten: a 150-second `.mkv`, captions only, to the end, and an `.mp3` served from my own machine, fetched and transcribed. The other formats go through the same `ffmpeg` call and were not each run.
- No professional subtitler has judged a result yet. Nobody but me has answered the questions of the first stop yet.
- Nobody compared the web findings of the example with their pages by hand. The script only checks that each has a page.
- The confidence is the model's own figure, lowered by what the script measured. I did not measure how well the model's figure predicts its errors.
- Not tried: a link from a platform other than YouTube, automatic captions through `run` from a link, and a research command other than Claude. A `.pdf` was read once, a one-page file I made for the test. The reader for automatic captions was run on one real file of that kind (2,576 words, no repeated line). The link to a second on Vimeo follows Vimeo's own form and was not opened.
- In translation mode the captions in the language spoken are written by the model in the same request as the translation. In the example they differ from the speech model's transcript in 11 of 61 passages: 5 are the word differences above, 1 is a hyphen, and 5 are punctuation or capitals. The glossary check covers the translation only.
- `tools/find_cards.py` ran on one video and found six stretches. Nobody compared them with the video.
- A subtitle faster than 20 characters a second is a warning. The build lists it and passes. Shortening it is the translator's work.

## Limits

- The comparison finds a line that one transcript has and the other does not. It cannot find a word that both transcripts get wrong. The sheet, the brief and the supervising read can catch some of those by sense. None of them is certain to.
- With one transcript only, nothing is flagged by comparison.
- Typed captions are trusted over the speech model where the finished line agrees with them. Captions that a person shortened or reworded on purpose would win the same way. The review lists every such place. Captions you give with `--captions` count as typed by a person, unless the file carries the word timing of automatic captions.
- The search finds what is public. A wrong page, or a namesake of a person, can enter the sheet. Each finding carries its page, your documents and answers overrule it, and nothing from the web is applied without passing through the brief and the glossary, which you can read.
- The script checks that the origin of a glossary form names a source that is there. It does not look the form up inside that source.
- The glossary check proves that a term has its form. It does not prove that the sentence around it is right.
- The supervising read is one model's reading. It is told to leave taste alone, and it can still be wrong. Its lines are questions for you, and the build never applies one by itself.
- A long video is read by the supervising model in parts of 150 passages, so a contradiction between two distant parts can escape it.
- Two speakers in one subtitle are written by hand: put a line break in the passage, with a dash before each speaker, and the passage is never split. Each of the two lines must then fit 42 characters, or the build fails and says so.
- An answer of a model that cannot be read is moved aside as `.bad.txt`, and the next run asks again.
- The plugin is for Claude Code, where Claude can run the script and the outside tools on your computer. I did not try the skill in the Claude chat apps.
- Other people's videos: the script reads captions and sound from a link to make subtitles. Whether you may publish those subtitles is between you and whoever owns the video.

## Licence

MIT. See [LICENSE](LICENSE).
