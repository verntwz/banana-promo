"""Quick pre-demo check: is the model reachable, and do the main routes work?

Run: uv run python -m eval.smoke   (Windows: scripts\\check-demo.ps1)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config, llm  # noqa: E402

QUESTIONS = [
    ("sql", "How many units of BananaBuds did we sell on KiwiMall last month?"),
    ("graph", "Which products may lose sales if we discount the BananaPhone 8 Lite?"),
    ("rag", "What is the maximum discount allowed for phones?"),
    ("rag", "What is Peel & Co's penalty for breaking the minimum advertised price?"),
    (
        "multi",
        "Which vendors sell on both marketplaces, and what penalties do their agreements set?",
    ),
]


def main() -> int:
    print(f"LLM: {llm.describe()}")
    if not config.db_path().exists():
        print("No data. Run the setup first.")
        return 1
    if llm.available():
        t0 = time.time()
        try:
            reply = llm.complete(
                "Reply with the word OK.", "You are a test.", max_tokens=10, purpose="smoke"
            )
        except Exception as e:  # noqa: BLE001
            print(f"FAIL  the model server did not answer: {e}")
            return 1
        print(f"OK    model answered in {time.time() - t0:.1f}s: {reply.strip()[:40]!r}")
    else:
        print("NOTE  no LLM configured: testing offline mode")
    from copilot.answer import ask

    failures = 0
    for expected, q in QUESTIONS:
        t0 = time.time()
        try:
            a = ask(q, role="manager")
        except Exception as e:  # noqa: BLE001
            print(f"FAIL  {q}\n      error: {e}")
            failures += 1
            continue
        secs = time.time() - t0
        modes = {s.mode for s in a.sql} | {g.mode for g in a.graph}
        ok = "I do not know" not in a.answer and a.answer.strip() != "" and a.route == expected
        flag = "OK  " if ok else "WARN"
        failures += 0 if ok else 1
        extra = (
            f" (used fallback: {', '.join(sorted(m for m in modes if m == 'fallback'))})"
            if "fallback" in modes
            else ""
        )
        print(f"{flag}  [{a.route:5} expected {expected:5}] {secs:4.1f}s  {q}{extra}")
        print("      " + a.answer.strip().replace("\n", " ")[:160])
    print(
        "\nAll good."
        if failures == 0
        else f"\n{failures} question(s) need a look. The app still works; answers may be weaker."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
