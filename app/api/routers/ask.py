"""Ask Elaaj endpoint: grounded answers streamed as server-sent events.

POST /api/v1/ask            {question, lang}  -> text/event-stream
POST /api/v1/ask/feedback   {id, vote, note?} -> {ok}

Event stream (one JSON object per `data:` line):
  meta       question, detected language, answer language
  evidence   the verbatim passages (numbered) with references and gradings
  status     "composing" | "queued" | "evidence_only" | "summary_withheld"
  sentence   one verified sentence of the summary with its citations
  not_found  reason: "no_evidence" | "model_none"
  done       timings, log id, dropped sentence count
  error      message (the evidence already sent stays valid)
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.provenance import AskLog
from app.services.ask import (
    AskComposer,
    AskRetriever,
    Evidence,
    GroundingFilter,
    LlmUnavailable,
    detect_language,
    evidence_payload,
    quote_sources,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/ask", tags=["ask"])

# The model server has one slot and the CPU is shared: one composition at
# a time, the next reader is told they are queued.
_compose_lock = asyncio.Semaphore(1)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=600)
    lang: str = Field("ur", pattern="^(ar|ur|en|tr)$")


class FeedbackRequest(BaseModel):
    id: int
    vote: int = Field(..., ge=-1, le=1)
    note: str | None = Field(None, max_length=1000)


def _sse(event: dict) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"


def _retrieve(question: str, answer_lang: str) -> tuple[list[Evidence], dict]:
    with SessionLocal() as session:
        return AskRetriever(session).retrieve(question, answer_lang)


def _write_log(entry: dict) -> int | None:
    try:
        with SessionLocal() as session:
            row = AskLog(**entry)
            session.add(row)
            session.commit()
            return row.id
    except Exception:  # logging must never break an answer
        log.exception("ask log write failed")
        return None


@router.post("")
async def ask(body: AskRequest) -> StreamingResponse:
    settings = get_settings()
    question = " ".join(body.question.split())
    question_lang = detect_language(question, body.lang)
    answer_lang = body.lang
    started = time.perf_counter()

    async def stream():
        timings: dict = {}
        decision = "error"
        answer_sentences: list[str] = []
        evidence: list[Evidence] = []
        dropped = 0
        try:
            yield _sse({"type": "meta", "question": question, "question_language": question_lang, "answer_language": answer_lang})
            evidence, timings = await run_in_threadpool(_retrieve, question, answer_lang)
            yield _sse({"type": "evidence", "items": [evidence_payload(e) for e in evidence]})
            if not evidence:
                decision = "not_found"
                yield _sse({"type": "not_found", "reason": "no_evidence"})
                return

            composer = AskComposer()
            if not composer.enabled:
                decision = "evidence_only"
                yield _sse({"type": "status", "stage": "evidence_only"})
                return

            if _compose_lock.locked():
                yield _sse({"type": "status", "stage": "queued"})
            async with _compose_lock:
                yield _sse({"type": "status", "stage": "composing"})
                t0 = time.perf_counter()
                given = {e.n for e in evidence[: settings.ASK_MODEL_PASSAGES]}
                grounding = GroundingFilter(given, quote_sources(evidence))
                first_token_ms: float | None = None
                try:
                    async for delta in composer.stream_tokens(composer.messages(question, evidence, answer_lang)):
                        if first_token_ms is None:
                            first_token_ms = (time.perf_counter() - t0) * 1000
                        for sentence in grounding.feed(delta):
                            answer_sentences.append(sentence.text)
                            yield _sse({"type": "sentence", "text": sentence.text, "cites": sentence.cites})
                    for sentence in grounding.finish():
                        answer_sentences.append(sentence.text)
                        yield _sse({"type": "sentence", "text": sentence.text, "cites": sentence.cites})
                except LlmUnavailable as exc:
                    log.warning("ask: model unavailable: %s", exc)
                    decision = "evidence_only"
                    yield _sse({"type": "status", "stage": "evidence_only", "detail": "model_unavailable"})
                    return
                timings["model_ms"] = round((time.perf_counter() - t0) * 1000)
                timings["first_token_ms"] = round(first_token_ms) if first_token_ms is not None else None
                dropped = grounding.dropped
                timings["unverified_quotes"] = grounding.unverified_quotes
                if grounding.none:
                    decision = "model_none"
                    yield _sse({"type": "not_found", "reason": "model_none"})
                elif not answer_sentences:
                    # The model chose passages but every sentence failed the
                    # citation or quotation check: show the passages alone.
                    decision = "summary_withheld"
                    yield _sse({"type": "status", "stage": "summary_withheld", "dropped": dropped})
                else:
                    decision = "answered"
                    for e in evidence:
                        e.ref["cited"] = e.n in grounding.cited
        except Exception:
            log.exception("ask failed")
            yield _sse({"type": "error", "message": "The answer could not be completed."})
        finally:
            timings["total_ms"] = round((time.perf_counter() - started) * 1000)
            log_id = await run_in_threadpool(
                _write_log,
                {
                    "ui_language": body.lang,
                    "question_language": question_lang,
                    "question": question,
                    "decision": decision,
                    "evidence": [
                        {"unit_key": e.unit_key, "score": round(e.score, 3), "cited": bool(e.ref.get("cited"))}
                        for e in evidence
                    ],
                    "answer": "\n".join(answer_sentences) or None,
                    "dropped_sentences": dropped,
                    "timings": timings,
                    "model": settings.LLM_MODEL if settings.LLM_BASE_URL else None,
                },
            )
            yield _sse({"type": "done", "decision": decision, "timings": timings, "dropped_sentences": dropped, "id": log_id})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/feedback")
def feedback(body: FeedbackRequest, db: Session = Depends(get_db)) -> dict:
    row = db.get(AskLog, body.id)
    if row is None:
        raise HTTPException(404, "Unknown answer id")
    row.feedback = body.vote
    if body.note:
        row.feedback_note = body.note.strip()[:1000]
    db.commit()
    return {"ok": True}
