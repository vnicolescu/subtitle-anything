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
    return json.loads(prompt[prompt.index("## Passages to translate"):].split("\n", 1)[1])


if "This is a first pass" in prompt:
    out = []
    for p in batch():
        odd = re.search(r"moon bred", p["source"], re.I)
        out.append({"id": p["id"], "target": p["source"].upper(), "confidence": 0.4 if odd else 0.95,
                    "doubt": "'moon bred' is not a phrase I know; it may be a misheard name of a product" if odd else "",
                    "kind": "coined term" if odd else ""})
    print(json.dumps(out))
elif "Say what material would resolve" in prompt:
    ids = [int(i) for i in re.findall(r"^- id (\d+) ", prompt, re.M)]
    print("```json\n" + json.dumps([
        {"kind": "terms", "ask": "The bakery's own list of its breads, with their names in French if it has one.",
         "why": "One loaf has a name the transcript spells two ways.", "passages": ids[:1]},
        {"kind": "question", "ask": "Is anything said after 'by name', over the music?",
         "why": "One transcript has a closing line and the other has nothing there.", "passages": ids[1:]},
    ]) + "\n```")
elif "List the vocabulary" in prompt:
    print("Here is the list.\n```json\n" + json.dumps([
        {"source_pattern": r"\bmoon ?bread\b|\bmoon bred\b", "target": "PAIN DE LUNE",
         "target_pattern": r"PAINS? DE LUNE", "origin": "bakery-notes.md"},
        {"source_pattern": r"\bslow dough\b", "target": "PATE LENTE", "origin": "model's choice, to confirm"},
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
        out.append({"id": p["id"], "target": text, "confidence": 0.95, "doubt": ""})
    print(json.dumps(out))
