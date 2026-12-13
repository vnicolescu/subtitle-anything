#!/usr/bin/env python3
"""A stand-in for a language model, for the tests. Reads a prompt, prints an answer.

It "translates" by upper-casing the passage and swapping in the glossary's target
forms, so the tests can check the plumbing without a model or a network.
"""
import json
import re
import sys

prompt = sys.stdin.read()


def batch():
    return json.loads(prompt[prompt.index("\n## Passages\n"):].split("\n", 2)[2])


if "This is a first pass" in prompt:
    out = []
    for p in batch():
        odd = re.search(r"moon bred", p["source"], re.I)
        out.append({"id": p["id"], "target": p["source"].upper(), "confidence": 0.4 if odd else 0.95,
                    "doubt": "'moon bred' is not a phrase I know; it may be a misheard name of a product" if odd else "",
                    "kind": "coined term" if odd else ""})
    print(json.dumps(out))
elif "write the sheet of the piece" in prompt:
    slow = [int(i) for i in re.findall(r"^\[(\d+)\] .*slow dough", prompt, re.M | re.I)]
    told = "bakery-notes.md" in prompt  # the person gave the bakery's notes
    print("```json\n" + json.dumps([
        {"kind": "coined term", "name": "moon bread", "heard_as": "moon bred",
         "known": "The round sourdough loaf baked once a night." if told else "",
         "source": "bakery-notes.md" if told else "the transcript only", "passages": 2,  # one number, not a list
         "open": "" if told else "the written form of the loaf's name", "look_up": True},
        {"kind": "coined term", "name": "slow dough", "heard_as": "",
         "known": "Dough that rests for forty hours in the cold room." if told else "",
         "source": "bakery-notes.md" if told else "the transcript only", "passages": slow,
         "open": "its French name, which nothing here gives", "look_up": False},
    ]) + "\n```")
elif "You do the research" in prompt:
    if "--no-web" in sys.argv:
        print(json.dumps([{"searched": 0}]))
    elif "--garbage" in sys.argv:
        print("I could not search today, sorry.")
    else:
        print(json.dumps([{"searched": "2 searches, 3 pages opened"},
                          {"entry": "E01", "finding": "The bakery's site lists a loaf called moon bread.",
                           "form": "moon bread", "settles": True, "source": "https://example.org/bakery/breads"},
                          {"entry": "E02", "finding": "A guess with no page behind it.", "source": ""}]))
elif "Now it may ask the person, once" in prompt:
    out = []
    if "The person already answered:" not in prompt:
        out.append({"type": "question", "ask": "Does the bakery have a French name for 'slow dough'? Is 'pâte lente' right?",
                    "why": "The term comes twice and nothing gives its French form.", "entry": "E02",
                    "passages": [int(i) for i in re.findall(r"id (\d+) at", (re.search(r"^- E02 .*$", prompt, re.M) or [""])[0])]})
    if "still open: the written form" in prompt:
        out.append({"type": "question", "ask": "How does the bakery write the name of the loaf heard as 'moon bred'?",
                    "why": "The transcript spells it two ways.", "entry": "E01", "passages": []})
    if "Documents the person gave: 0" in prompt:
        out.append({"type": "document", "ask": "The bakery's own list of its breads, with their French names.",
                    "why": "It gives the form of every loaf at once.", "entry": "", "passages": []})
    if "--only-documents" in sys.argv:
        out = [q for q in out if q["type"] == "document"]
    print(json.dumps(out))
elif "Write the brief the team works from" in prompt:
    print("What it is\nA baker talks about the bread of one small bakery.\n\nFor the work\nKeep the names of the breads.")
elif "You supervise a team" in prompt:
    ids = [int(i) for i in re.findall(r"^\[(\d+)\] ", prompt, re.M)]
    print(json.dumps([{"id": ids[1], "concern": "The line is too long for its two seconds.",
                       "suggestion": "A SHORTER LINE"}]))
elif "List the vocabulary" in prompt:
    print("Here is the list.\n```json\n" + json.dumps([
        {"source_pattern": r"\bmoon ?bread\b|\bmoon bred\b", "target": "PAIN DE LUNE",
         "target_pattern": r"PAINS? DE LUNE", "origin": "bakery-notes.md", "kind": "coined"},
        {"source_pattern": r"\bslow dough\b", "target": "PATE LENTE", "kind": "common",
         "origin": "the person's answer" if "The person's own answers" in prompt else "model's choice, to confirm"},
    ]) + "\n```")
else:
    glossary = re.findall(r"^- /(.+)/ -> (.+)$", prompt, re.M)
    out = []
    for p in batch():
        text = p["source"]
        for pattern, target in glossary:
            text = re.sub(pattern, target, text, flags=re.I)
        text = text.upper()
        if "--break-glossary" in sys.argv:
            text = text.replace("PAIN DE LUNE", "PAIN LUNAIRE")
        row = {"id": p["id"], "target": text, "confidence": 0.95, "doubt": ""}
        if '"caption"' in prompt:
            row["caption"] = p["source"].replace("moon bred", "moon bread")
        out.append(row)
    print(json.dumps(out))
