"""Ask Elaaj from the command line: retrieval, gate and composed answer.

Debugging and quality tool for the pipeline in app.services.ask. Prints the
evidence the reader would see (unit, reranker score, citation) and the
verified sentences of the summary with timings.

Run:  python scripts/ask_cli.py "دل کی بے چینی کے لیے دعا" --lang ur
      python scripts/ask_cli.py "what did the Prophet say about anger" --lang en --no-model
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.services.ask import (  # noqa: E402
    AskComposer,
    AskRetriever,
    GroundingFilter,
    LlmUnavailable,
    _text_for,
    detect_language,
    quote_sources,
)


async def compose(question: str, evidence, lang: str) -> tuple[list, int, bool, dict]:
    composer = AskComposer()
    given = {e.n for e in evidence[: get_settings().ASK_MODEL_PASSAGES]}
    grounding = GroundingFilter(given, quote_sources(evidence))
    sentences = []
    t0 = time.perf_counter()
    first = None
    raw = []
    async for delta in composer.stream_tokens(composer.messages(question, evidence, lang)):
        raw.append(delta)
        if first is None:
            first = time.perf_counter() - t0
        for s in grounding.feed(delta):
            sentences.append(s)
            print(f"   > {s.text}")
    for s in grounding.finish():
        sentences.append(s)
        print(f"   > {s.text}")
    return sentences, grounding.dropped, grounding.none, {
        "first_token_s": round(first or 0, 1),
        "model_s": round(time.perf_counter() - t0, 1),
        "raw": "".join(raw),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--lang", default="ur", choices=["ur", "en", "ar", "tr"])
    parser.add_argument("--no-model", action="store_true", help="retrieval and gate only")
    parser.add_argument("--raw", action="store_true", help="print the model's raw output too")
    args = parser.parse_args()

    settings = get_settings()
    q_lang = detect_language(args.question, args.lang)
    print(f"question language: {q_lang}; answer language: {args.lang}")
    with SessionLocal() as session:
        evidence, timings = AskRetriever(session).retrieve(args.question, args.lang)
    print(f"retrieval {dict((k, v) for k, v in timings.items() if k != 'scores')}")
    print("scores:", " ".join(f"{k}={v}" for k, v in timings.get("scores", [])))
    if not evidence:
        print("NOT FOUND: no evidence above the floor")
        return
    for e in evidence:
        print(f"[{e.n}] {e.score:+.2f} {e.kind:6} {e.citation}  ({e.match})")
        print("     " + _text_for(e, args.lang, 160))
    if args.no_model or not settings.LLM_BASE_URL:
        print("(model skipped)" if args.no_model else "(LLM_BASE_URL not set: evidence only)")
        return
    try:
        sentences, dropped, none, t = asyncio.run(compose(args.question, evidence, args.lang))
    except LlmUnavailable as exc:
        print(f"model unavailable: {exc}")
        return
    if none:
        print("MODEL: RELEVANT none -> not found")
    print(f"sentences kept {len(sentences)}, dropped {dropped}; first token {t['first_token_s']} s, total {t['model_s']} s")
    if args.raw:
        print("--- raw ---")
        print(t["raw"])


if __name__ == "__main__":
    main()
