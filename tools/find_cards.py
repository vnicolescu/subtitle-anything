#!/usr/bin/env python3
"""Find text cards in a video: stretches of light text on a dark screen, with no speech to transcribe.

Usage: find_cards.py VIDEO OUTDIR

Prints the start and end of each stretch and saves three frames of it into OUTDIR,
so a person can read the card and type it into cards.json in the work folder:

    [{"start": 12.0, "end": 16.5, "source": "Three years earlier", "target": "Trei ani mai devreme"}]

`build` then shows each card's translation for the time the card is on screen.
Needs ffmpeg and numpy.
"""
import subprocess
import sys
from pathlib import Path

import numpy as np

W, H, FPS = 320, 180, 2          # a small grey frame, two a second, is enough to see a card


def main(video, outdir):
    Path(outdir).mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", video, "-vf", f"fps={FPS},scale={W}:{H},format=gray",
                          "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    rows = []
    while True:
        buf = p.stdout.read(W * H)
        if len(buf) < W * H:
            break
        f = np.frombuffer(buf, np.uint8)
        rows.append((len(rows) / FPS, (f < 40).mean(), (f > 170).mean(), ((f >= 40) & (f <= 170)).mean()))
    # a card: mostly dark, a little bright (the letters), almost nothing in between
    is_card = [dark > 0.80 and 0.002 < bright < 0.15 and mid < 0.12 for _, dark, bright, mid in rows]
    runs, start = [], None
    for k, c in enumerate(is_card + [False]):
        if c and start is None:
            start = k
        if not c and start is not None:
            if k - start >= 3:
                runs.append((start, k - 1))
            start = None
    merged = []
    for a, b in runs:  # two stretches under 1.5 s apart are one card
        if merged and (a - merged[-1][1]) / FPS < 1.5:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    print(f"{len(rows)} frames sampled, {len(merged)} card stretches")
    for n, (a, b) in enumerate(merged, 1):
        t0, t1 = rows[a][0], rows[b][0] + 1 / FPS
        print(f"card {n:02d}  {t0:7.1f} - {t1:7.1f}  ({t1 - t0:4.1f} s)")
        for tag, t in (("a", t0 + 0.6), ("m", (t0 + t1) / 2), ("z", t1 - 0.6)):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
                            "-vf", "scale=960:-1", f"{outdir}/card{n:02d}{tag}_{int(t):04d}.jpg"])


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
