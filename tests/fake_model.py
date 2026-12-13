#!/usr/bin/env python3
"""A stand-in for a language model, for the tests. Reads a prompt, prints an answer.

It "translates" by upper-casing the passage and swapping in the glossary's target
forms, so the tests can check the plumbing without a model or a network.
"""
import json
import re
import sys

prompt = sys.stdin.read()
if "List the vocabulary" in prompt:
    print("Here is the list.\n```json\n" + json.dumps([
        {"source_pattern": r"\bmoon ?bread\b|\bmoon bred\b", "target": "PAIN DE LUNE",
         "target_pattern": r"PAINS? DE LUNE", "origin": "bakery-notes.md"},
        {"source_pattern": r"\bslow dough\b", "target": "PATE LENTE", "origin": "model's choice, to confirm"},
    ]) + "\n```")
else:
    glossary = re.findall(r"^- /(.+)/ -> (.+)$", prompt, re.M)
    batch = json.loads(prompt[prompt.index("## Passages to translate"):].split("\n", 1)[1])
    out = []
    for p in batch:
        text = p["source"]
        for pattern, target in glossary:
            text = re.sub(pattern, target, text, flags=re.I)
        out.append({"id": p["id"], "target": text.upper() if "--break-glossary" not in sys.argv
                    else re.sub("PAIN DE LUNE", "pain lunaire", text)})
    print(json.dumps(out))
