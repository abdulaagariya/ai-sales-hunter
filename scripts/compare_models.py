"""Side-by-side quality/speed comparison of local models on realistic sales tasks.

Usage:
    .venv\\Scripts\\python scripts\\compare_models.py qwen2.5:7b qwen3:8b [--runs 2]
Writes a UTF-8 Markdown report to docs/model_comparison.md (no customer data used:
the recipient is a fictional business).
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.ai import AIError, OllamaClient, script_matches  # noqa: E402

FACTS = (
    "Facts (use only these, invent nothing):\n"
    "- Sender company: Demo Electronics, Dubai, UAE.\n"
    "- Sender: Demo Sales Team.\n"
    "- Offer: supplies consumer electronics (laptops, smartphones, accessories) to businesses "
    "across the UAE.\n"
    "- Recipient: Al Noor Mobile Phones, a mobile phone shop in Deira, Dubai.\n"
    "- Goal: ask whether they are open to a short conversation about a wholesale partnership.\n"
    "- Do not mention prices, discounts, stock levels, delivery times or brand authorisations."
)
SYSTEM = ("You are a professional B2B sales writer. Write natural, polite, concise business "
          "messages. Keep company names exactly as given. Never add facts that were not given.")

TASKS = [
    ("intro_en", "en", "Write a WhatsApp introduction message of 2-3 sentences.\n" + FACTS),
    ("intro_ar", "ar", "Write a WhatsApp introduction message of 2-3 sentences.\n" + FACTS),
    ("intro_hi", "hi", "Write a WhatsApp introduction message of 2-3 sentences.\n" + FACTS),
    ("followup_hi", "hi", "Write a short, polite follow-up WhatsApp message (2 sentences) to a "
                          "business that has not replied yet. End by saying they can reply STOP "
                          "to opt out.\n" + FACTS),
    ("permission_ar", "ar", "Write a 2-sentence WhatsApp message asking permission to send "
                            "business information later. Do not include any offer details "
                            "yet.\n" + FACTS),
]

# Spellings a correct reply should contain, per language.
EXPECT = {
    "en": [r"Demo Electronics", r"Dubai|Deira"],
    "ar": [r"Demo Electronics|إنفينيتي ?زون|انفينيتي ?زون", r"دبي|ديرة"],
    "hi": [r"Demo Electronics|इन्फिनिटी ?ज़?ोन", r"दुबई|डेरा|देइरा|दीरा"],
}
FORBIDDEN = [r"AED|درهم|दिरहम", r"\d+\s?%", r"\[[^\]]{1,30}\]"]  # prices, discounts, placeholders


def check(text: str, lang: str) -> list[str]:
    issues = []
    if not script_matches(text, lang):
        issues.append("wrong script")
    for pat in EXPECT[lang]:
        if not re.search(pat, text, re.I):
            issues.append(f"missing/misspelled: /{pat}/")
    for pat in FORBIDDEN:
        if re.search(pat, text):
            issues.append(f"forbidden content: /{pat}/")
    return issues


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("models", nargs="+")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--out", default=str(ROOT / "docs" / "model_comparison.md"))
    args = ap.parse_args()

    rows, samples = [], []
    with OllamaClient() as client:
        for model in args.models:
            client.chat("Say OK.", model=model, max_tokens=5)  # warm-up / load into memory
            for name, lang, prompt in TASKS:
                for run in range(args.runs):
                    try:
                        res = client.chat(prompt, model=model, system=SYSTEM, language=lang,
                                          temperature=0.3, max_tokens=300)
                    except AIError as exc:
                        rows.append((model, name, run, None, ["ERROR " + str(exc)]))
                        continue
                    if res.model != model:
                        raise SystemExit(f"{model} is not installed (got {res.model})")
                    issues = check(res.text, lang)
                    rows.append((model, name, run, res.duration_ms, issues))
                    samples.append((model, name, run, res.duration_ms, res.text, issues))
                    print(f"{model:12} {name:14} run{run} {res.duration_ms:6} ms  "
                          f"{'OK' if not issues else '; '.join(issues)}")

    lines = [f"# Local model comparison ({date.today().isoformat()})", "",
             "Same prompts, temperature 0.3, thinking disabled for Qwen3. Automatic checks: "
             "correct script, company and place names present and correctly spelled, no "
             "prices, discounts or placeholders. **Human review notes are added below the "
             "samples.**", "", "## Summary", "",
             "| Model | Tasks passing checks | Avg time (ms) |", "|---|---|---|"]
    for model in args.models:
        mine = [r for r in rows if r[0] == model]
        ok = sum(1 for r in mine if not r[4])
        times = [r[3] for r in mine if r[3]]
        lines.append(f"| `{model}` | {ok}/{len(mine)} | {sum(times) // max(len(times), 1)} |")
    lines += ["", "## Samples", ""]
    for model, name, run, ms, text, issues in samples:
        lines += [f"### `{model}` · {name} · run {run} · {ms} ms",
                  f"Checks: {'all passed' if not issues else '; '.join(issues)}", "",
                  "> " + text.replace("\n", "\n> "), ""]
    Path(args.out).write_text("\n".join(lines), encoding="utf-8")
    print(f"\nReport: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
