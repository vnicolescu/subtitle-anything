# Review of next-shape-of-science

2 lines to listen to and 19 terms to confirm, out of 61 passages. Everything else passed the checks in `receipt.txt`.

## Confidence, before and after what you brought

```
first pass, no knowledge
▇▇▇▆▆▇▅▃▇▅
0:00  4:50

educated pass
▇▇▇▇▇▇▇▇▇▇
0:00  4:50
```

## Lines to listen to

Each time is a link that opens the video 5 seconds before the line.

| Item | Time | What is said | Translation | What to decide |
|---|---|---|---|---|
| **R03** · a line the supervising read questions | [1:46](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=101s) | New leaves arrive faster than anyone can check them. | Frunzele noi apar mai repede decât le poate verifica oricine. | "oricine" means "whoever/anybody at all" and gives the wrong sense here; the line should say that nobody can check them fast enough, which Romanian expresses with "cineva". Suggested: Frunzele noi apar mai repede decât le poate verifica cineva. |
| **R04** · a line the supervising read questions | [2:34](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=149s) | A claim that fails is refused. | O afirmație care pică e respinsă. | "pică" is colloquial exam slang that breaks the calm register and, next to the tree and leaf imagery, can be read as a claim that literally falls. Suggested: O afirmație care nu trece verificarea e respinsă. |

## Terms to confirm

| Item | In the video | Form in the translation | First heard |
|---|---|---|---|
| **G01** · the term "AI agents" | AI agents | agent AI | [0:02](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=0s) |
| **G02** · the term "claims" | claims | afirmație | [0:50](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=45s) |
| **G03** · the term "finding" | finding | constatare | [0:02](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=0s) |
| **G04** · the term "check" | check | verificare | [0:25](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=20s) |
| **G05** · the term "loop" | loop | buclă | [2:11](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=126s) |
| **G06** · the term "track record" | track record | istoric | [3:19](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=194s) |
| **G07** · the term "peer review" | peer review | evaluare colegială | [1:50](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=105s) |
| **G08** · the term "scientific papers" | scientific papers | articol | [0:25](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=20s) |
| **G09** · the term "judgment" | judgment | judecată | [1:58](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=113s) |
| **G10** · the term "weighed it" | weighed it | a cântări | [3:01](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=176s) |
| **G11** · the term "Experts in the field" | Experts in the field | expert în domeniu | [3:07](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=182s) |
| **G12** · the term "tree" | tree | copac | [1:32](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=87s) |
| **G13** · the term "leaf" | leaf | frunză | [1:36](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=91s) |
| **G14** · the term "forest" | forest | pădure | [4:20](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=255s) |
| **G15** · the term "mycelium" | mycelium | miceliu | [4:16](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=251s) |
| **G16** · the term "crystallizes" | crystallizes | a se cristaliza | [3:38](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=213s) |
| **G17** · the term "preprint servers" | preprint servers | server de preprinturi | [4:27](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=262s) |
| **G18** · the term "blockchains" | blockchains | blockchain | [4:27](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=262s) |
| **G19** · the term "re -socialized" | re -socialized | a face din nou socială | [4:46](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=281s) |

## How to answer

Open the links and talk it through, or write. Name an item by its code and by what it is, for example "R03, the line at 1:46". A person, or the model you work with, then gives each answer to the script:

| Your answer | Command |
|---|---|
| It is correct as it stands. | `python3 subflow.py resolve <work> R01` |
| These are the words that are said. | `python3 subflow.py resolve <work> R01 --said "the words"` |
| Nothing is said there. | `python3 subflow.py resolve <work> R01 --remove` |
| The suggested line is right. | `python3 subflow.py resolve <work> R01 --accept` |
| The line should read like this. | `python3 subflow.py resolve <work> R01 --line "the line"` |
| The term has this form. | `python3 subflow.py resolve <work> G01 --form "the form"` |
| Everything I did not name is correct. | `python3 subflow.py resolve <work> --rest` |

Then run `run` again. It translates the lines you corrected and builds the files. A resolved item leaves this page, and an item keeps its code. If you dictate your answers, say names and foreign words slowly: a dictation that switches languages mishears them.
