"""Evaluate Ask Elaaj retrieval and gating against tests/ask_eval.json.

For every case the retriever runs exactly as the API runs it and the
evidence is compared with the expected passages:

  hit@3 / hit@all   an expected passage is among the first 3 / all shown
  gated             an unanswerable question produced no evidence
  first_rank        position of the first expected passage (lower is better)

With --model the composer runs too and the decision (answered, model_none)
and latency are recorded. With --verify the texts of the expected passages
are printed so the gold references can be checked by eye.

Run:  python scripts/ask_eval.py [--model] [--verify] [--only id,id] [--json out.json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.hadith import Hadith, HadithCollection, HadithText  # noqa: E402
from app.models.quran import Verse, VerseTranslation  # noqa: E402
from app.services.ask import (  # noqa: E402
    AskComposer,
    AskRetriever,
    GroundingFilter,
    LlmUnavailable,
    quote_sources,
)
from app.utils.hadith_numbers import number_parts  # noqa: E402

EVAL_FILE = Path(__file__).resolve().parents[1] / "tests" / "ask_eval.json"


def matches(expected: str, unit_key: str) -> bool:
    """quran:2:153 exact; hadith:<coll>:<n> matches any number of a grouped
    entry; tafsir:2:153 matches any language and a range containing it."""
    e = expected.split(":")
    u = unit_key.split(":")
    if e[0] == "quran" and u[0] == "tafsir":
        # The commentary on the expected ayah quotes it: counts as evidence.
        return matches(f"tafsir:{e[1]}:{e[2]}", unit_key)
    if e[0] != u[0]:
        return False
    if e[0] == "quran":
        return expected == unit_key
    if e[0] == "hadith":
        if e[1] != u[1]:
            return False
        wanted = e[2].replace(" ", "")
        parts = number_parts(":".join(u[2:]))
        # "2209" matches the variants "2209 a", "2209 b" of Sahih Muslim.
        return wanted in parts or any(re.fullmatch(rf"{re.escape(wanted)}[a-z]", p) for p in parts)
    # tafsir:<lang>:<surah>:<ayah>  or  tafsir:<lang>:<s>:<a>-<s>:<a>
    surah, ayah = int(e[1]), int(e[2])
    rng = ":".join(u[2:])
    if "-" in rng:
        first, last = rng.split("-")
        s1, a1 = (int(x) for x in first.split(":"))
        a2 = int(last.split(":")[-1])
        return s1 == surah and a1 <= ayah <= a2
    s1, a1 = (int(x) for x in rng.split(":"))
    return s1 == surah and a1 == ayah


def verify_gold(cases: list[dict]) -> None:
    with SessionLocal() as session:
        for case in cases:
            for key in case["expect"]:
                parts = key.split(":")
                text = "?"
                if parts[0] == "hadith":
                    row = session.execute(
                        select(HadithText.text)
                        .join(Hadith, Hadith.id == HadithText.hadith_id)
                        .join(HadithCollection, HadithCollection.id == Hadith.collection_id)
                        .where(HadithCollection.key == parts[1], HadithText.language_code == "en")
                        .where(Hadith.hadith_number.in_([parts[2], parts[2] + " a"]))
                    ).first()
                    text = row[0] if row else "(not in database)"
                elif parts[0] == "quran":
                    row = session.execute(
                        select(VerseTranslation.text)
                        .join(Verse, Verse.id == VerseTranslation.verse_id)
                        .where(Verse.verse_key == f"{parts[1]}:{parts[2]}")
                    ).first()
                    text = row[0] if row else "(not in database)"
                plain = " ".join(text.replace("<", " <").split())
                print(f"{case['id']:28} {key:26} {plain[:150]}")


async def run_model(question: str, evidence, lang: str) -> dict:
    composer = AskComposer()
    given = {e.n for e in evidence[: get_settings().ASK_MODEL_PASSAGES]}
    grounding = GroundingFilter(given, quote_sources(evidence))
    sentences = []
    t0 = time.perf_counter()
    first = None
    async for delta in composer.stream_tokens(composer.messages(question, evidence, lang)):
        if first is None:
            first = time.perf_counter() - t0
        sentences.extend(grounding.feed(delta))
    sentences.extend(grounding.finish())
    return {
        "decision": "model_none" if grounding.none or not sentences else "answered",
        "sentences": [s.text for s in sentences],
        "dropped": grounding.dropped,
        "unverified_quotes": grounding.unverified_quotes,
        "first_token_s": round(first or 0, 1),
        "model_s": round(time.perf_counter() - t0, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="store_true", help="also run the composer")
    parser.add_argument("--verify", action="store_true", help="print expected passages and exit")
    parser.add_argument("--only", default="", help="comma-separated case ids")
    parser.add_argument("--json", default="", help="write per-case results to this file")
    args = parser.parse_args()

    cases = json.loads(EVAL_FILE.read_text(encoding="utf-8"))["cases"]
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    if args.verify:
        verify_gold(cases)
        return

    results = []
    with SessionLocal() as session:
        retriever = AskRetriever(session)
        for case in cases:
            t0 = time.perf_counter()
            evidence, timings = retriever.retrieve(case["question"], case["lang"])
            elapsed = time.perf_counter() - t0
            keys = [e.unit_key for e in evidence]
            ranks = [i + 1 for i, k in enumerate(keys) if any(matches(x, k) for x in case["expect"])]
            answerable = bool(case["expect"])
            r = {
                "id": case["id"],
                "lang": case["lang"],
                "answerable": answerable,
                "evidence": keys,
                "scores": timings.get("scores", [])[:8],
                "first_rank": ranks[0] if ranks else None,
                "hit3": bool(ranks and ranks[0] <= 3),
                "hit_all": bool(ranks),
                "gated": not evidence,
                "retrieval_s": round(elapsed, 2),
            }
            if args.model and evidence:
                try:
                    r["model"] = asyncio.run(run_model(case["question"], evidence, case["lang"]))
                except LlmUnavailable as exc:
                    r["model"] = {"error": str(exc)}
            results.append(r)
            mark = ("HIT" if r["hit3"] else "hit" if r["hit_all"] else "MISS") if answerable else ("GATED" if r["gated"] else "LEAK")
            top = ", ".join(keys[:3])
            extra = ""
            if "model" in r and "decision" in r["model"]:
                m = r["model"]
                extra = f" | model {m['decision']} {len(m['sentences'])}s dropped {m['dropped']} {m['model_s']}s"
            print(f"{mark:5} {r['id']:28} rank {r['first_rank'] or '-':>2} {elapsed:4.1f}s  {top}{extra}")

    answerable = [r for r in results if r["answerable"]]
    unanswerable = [r for r in results if not r["answerable"]]
    print()
    print(f"answerable {len(answerable)}: hit@3 {sum(r['hit3'] for r in answerable)}  hit@all {sum(r['hit_all'] for r in answerable)}  "
          f"gated-wrongly {sum(r['gated'] for r in answerable)}")
    print(f"unanswerable {len(unanswerable)}: gated {sum(r['gated'] for r in unanswerable)}  leaked {sum(not r['gated'] for r in unanswerable)}")
    times = [r["retrieval_s"] for r in results]
    if times:
        print(f"retrieval median {statistics.median(times):.2f}s  max {max(times):.2f}s")
    if args.model:
        ms = [r["model"] for r in results if "model" in r and "model_s" in r["model"]]
        if ms:
            print(f"model: answered {sum(m['decision'] == 'answered' for m in ms)}  none {sum(m['decision'] == 'model_none' for m in ms)}  "
                  f"dropped sentences {sum(m['dropped'] for m in ms)}  unverified quotes {sum(m['unverified_quotes'] for m in ms)}  "
                  f"median {statistics.median(m['model_s'] for m in ms):.1f}s  first token median {statistics.median(m['first_token_s'] for m in ms):.1f}s")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
