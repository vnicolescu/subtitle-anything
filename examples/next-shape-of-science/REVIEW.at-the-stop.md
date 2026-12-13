# Review of next-shape-of-science

6 lines to listen to and 9 terms to confirm, out of 77 passages. Everything else passed the checks in `receipt.txt`.

## Confidence, before and after the project's documents

```
first pass, no documents
▆▇▅▇▇▅▅▇▇▂
0:00  4:56

educated pass
▇▇▅██▆▅▇▇▂
0:00  4:56
```

## Lines to listen to

Each time is a link that opens the video 5 seconds before the line.

| Item | Time | What is said | Translation | What to decide |
|---|---|---|---|---|
| **R01** · a word that the two transcripts hear differently: 'publish' / 'published' | [1:19](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=74s) | What if we publish something smaller than a paper? | Dar dacă publicăm ceva mai mic decât o lucrare? | Listen. Which of the two is said? |
| **R02** · a word that the two transcripts hear differently: 'waited' / 'weighed it' | [3:01](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=176s) | Only when people have waited does it join what we know. | Abia după ce oamenii au așteptat, intră în ce știm. | Listen. Which of the two is said? |
| **R03** · a word that the two transcripts hear differently: 'Archive,' / 'arXiv,' | [4:32](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=267s) | Preprint servers like Archive, blockchains, which keep records that nobody owns. | Servere de preprinturi precum arXiv, blockchain-uri, care țin evidențe fără proprietar. | Listen. Which of the two is said? |
| **R04** · a line that one transcript has and the other does not | [4:46](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=281s) | What would science become? | Ce ar deveni știința? | Listen. Is this said? Correct the words, or remove the passage. |
| **R05** · a line that one transcript has and the other does not | [4:50](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=285s) | Open within the field? | Deschisă în interiorul domeniului? | Listen. Is this said? Correct the words, or remove the passage. |
| **R06** · a line that one transcript has and the other does not | [4:55](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=290s) | We are trying to disability. | Încercăm să dezabilităm. | Listen. Is this said? Correct the words, or remove the passage. |

## Terms to confirm

| Item | In the video | Form in the translation | First heard |
|---|---|---|---|
| **G01** · the term "Archive" | Archive | arXiv | [4:32](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=267s) |
| **G02** · the term "re -socialized" | re -socialized | a resocializa | [4:47](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=282s) |
| **G03** · the term "claims" | claims | afirmație | [1:02](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=57s) |
| **G04** · the term "loop" | loop | buclă | [2:11](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=126s) |
| **G05** · the term "track record" | track record | istoric de performanță | [3:19](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=194s) |
| **G06** · the term "peer review" | peer review | evaluare inter pares | [1:50](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=105s) |
| **G07** · the term "mycelium" | mycelium | miceliu | [4:16](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=251s) |
| **G08** · the term "crystallizes" | crystallizes | a cristaliza | [3:38](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=213s) |
| **G09** · the term "blockchains" | blockchains | blockchain | [4:32](https://www.youtube.com/watch?v=IQMZWq-zUzs&t=267s) |

## How to answer

Open the links and talk it through, or write. Name an item by its code and by what it is, for example "R01, the line at 1:19". A person, or the model you work with, then gives each answer to the script:

| Your answer | Command |
|---|---|
| It is correct as it stands. | `python3 subflow.py resolve <work> R01` |
| These are the words that are said. | `python3 subflow.py resolve <work> R01 --said "the words"` |
| Nothing is said there. | `python3 subflow.py resolve <work> R01 --remove` |
| The term has this form. | `python3 subflow.py resolve <work> G01 --form "the form"` |
| Everything I did not name is correct. | `python3 subflow.py resolve <work> --rest` |

Then run `run` again. It translates the lines you corrected and builds the files. A resolved item leaves this page, and an item keeps its code. If you dictate your answers, say names and foreign words slowly: a dictation that switches languages mishears them.
