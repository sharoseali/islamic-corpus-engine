"""Ask Elaaj: grounded answers from the stored corpus, open source, CPU.

The pipeline for one question:

  1. retrieve   hybrid search over all three content languages at once;
                hits are grouped by canonical unit (an ayah, a hadith, a
                tafsir passage) so a match in any language surfaces the unit
                with every text we hold for it.
  2. rerank     a cross-encoder scores the top units against the question
                in the reader's language; units below ASK_MIN_SCORE drop.
  3. gate       no unit left: the answer is "not found in our corpus". No
                model is called, nothing is invented.
  4. evidence   the verbatim passages with reference, grading and source
                go to the reader at once.
  5. compose    a small open-source language model (llama.cpp server)
                receives the numbered passages in the reader's language and
                writes a short answer, one citation marker per sentence. It
                is streamed sentence by sentence; a sentence that cites no
                passage we gave is dropped; "RELEVANT: none" means the model
                found nothing that answers, and the "not found" message is
                shown instead.

The model never writes Quran or hadith text: the passages shown come from
the database. Whatever the model writes that cannot be tied to a passage
never reaches the reader.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.hadith import Hadith, HadithBook, HadithChapter, HadithCollection, HadithText
from app.models.quran import Chapter, TranslationResource, Verse, VerseTranslation
from app.models.tafsir import TafsirEdition, TafsirEntry
from app.services import embeddings
from app.services.search import SearchHit, SearchService
from app.utils.hadith_numbers import display_number, first_number

log = logging.getLogger(__name__)

CONTENT_LANGS = ["ar", "ur", "en"]
_HTML_TAG = re.compile(r"<[^>]+>")
_EDITORIAL_NOTE = re.compile(r"\[\[.*?\]\]", re.S)
_ARABIC_SCRIPT = re.compile(r"[؀-ۿ]")
_URDU_LETTERS = re.compile(r"[ٹڈڑںھہۃیےۓ]")
_MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
# A sentence: text up to a terminator, then any citation markers that
# follow the terminator, provided more text follows (so we know it ended).
# The lookahead refuses "[" so a marker that is still arriving ("[1" of
# "[1]") is never cut off from its sentence.
_SENTENCE = re.compile(r"^(?P<s>.+?[.!?؟۔]+(?:\s*\[\d+(?:\s*,\s*\d+)*\])*)(?=\s+[^\s\[])", re.S)
_RELEVANT = re.compile(r"^\s*RELEVANT\s*:\s*(.*)$", re.I)
# Quoted spans the model may write: «...», "...", “...”, ‘...’
_QUOTE = re.compile(r"[«\"“‘]([^»\"”’]{12,})[»\"”’]")
_DIACRITICS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640\u200f\u200e]")
_QUOTE_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ۃ": "ہ", "ك": "ک", "ي": "ی"})


def quote_key(text: str) -> str:
    """Comparison form for a quotation: markup, diacritics, punctuation and
    letter-form differences removed, so an exact quote matches its source
    whether or not the model kept the vowel marks."""
    text = _HTML_TAG.sub(" ", text)
    text = _DIACRITICS.sub("", text).translate(_QUOTE_LETTERS).lower()
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())

LANGUAGE_NAMES = {"en": "English", "ur": "Urdu", "ar": "Arabic", "tr": "Turkish"}


# --------------------------------------------------------------------------- #
# Evidence
# --------------------------------------------------------------------------- #


@dataclass
class Evidence:
    n: int  # citation number shown to the reader and the model
    kind: str  # "quran" | "hadith" | "tafsir"
    unit_key: str  # "quran:2:153", "hadith:bukhari:5641", "tafsir:ur:2:153"
    citation: str  # English reference, e.g. "Sahih al-Bukhari 5641"
    texts: dict[str, str]  # language -> verbatim text (HTML as stored)
    ref: dict = field(default_factory=dict)
    score: float = 0.0  # reranker score
    match: str = ""  # strongest match kind among the grouped hits
    snippet: str | None = None  # passage-sized excerpt (tafsir), display text


def _plain(text: str) -> str:
    """Display text -> what a model reads: markup, editorial notes and
    vowel marks removed (vocalised Arabic costs the reranker a token per
    character and drags its scores down; the stored text is untouched)."""
    from app.services.embedding_indexer import clean_for_embedding

    return clean_for_embedding(text)


def detect_language(text: str, ui_lang: str) -> str:
    """Language the question is written in: Arabic script with Urdu-only
    letters is Urdu; other Arabic script is Arabic unless the reader's
    language is Urdu; Latin script is the reader's language (en or tr)."""
    if _ARABIC_SCRIPT.search(text):
        if _URDU_LETTERS.search(text):
            return "ur"
        return "ur" if ui_lang == "ur" else "ar"
    return ui_lang if ui_lang in ("en", "tr") else "en"


def _unit_key(hit: SearchHit) -> tuple[str, str]:
    if hit.doc_type in ("quran_verse", "quran_translation"):
        vk = str(hit.ref.get("verse_key"))
        return "quran", f"quran:{vk}"
    if hit.doc_type == "hadith_text":
        return "hadith", f"hadith:{hit.collection_key}:{hit.ref.get('hadith_number')}"
    vk = str(hit.ref.get("verse_key"))
    keys = hit.ref.get("verse_keys")
    if keys:
        vk = f"{keys[0]}-{keys[-1]}"
    return "tafsir", f"tafsir:{hit.language_code}:{vk}"


def _text_for(ev: Evidence, lang: str, limit: int) -> str:
    """The passage in the requested language when we hold it, else English,
    else whatever is held; markup and vowel marks removed; cut to `limit`
    characters. Tafsir units carry only the matched passage (snippet)."""
    if ev.kind == "tafsir" and ev.snippet:
        text = ev.snippet
    else:
        order = [lang, "en", "ur", "ar"] if lang != "ar" else ["ar", "en", "ur"]
        text = next((ev.texts[l] for l in order if ev.texts.get(l)), "")
    text = _plain(text)
    return text[:limit] + ("…" if len(text) > limit else "")


def _rerank_text(ev: Evidence, lang: str, limit: int) -> str:
    """What the cross-encoder scores: the passage in the question's language
    when we hold it (an Urdu question against the Urdu text of the hadith),
    else English. Vowel marks are removed first: on the same hadith the
    reranker scored the vocalised Arabic -5.9 and the plain Arabic -1.5.
    The reader never sees this text."""
    strategy = get_settings().ASK_RERANK_LANG
    if strategy == "en":
        return _text_for(ev, "en", limit)
    return _text_for(ev, lang, limit)


# --------------------------------------------------------------------------- #
# Retrieval
# --------------------------------------------------------------------------- #


class AskRetriever:
    def __init__(self, session: Session):
        self.session = session
        self.settings = get_settings()

    def retrieve(self, question: str, answer_lang: str) -> tuple[list[Evidence], dict]:
        question_lang = detect_language(question, answer_lang)
        t0 = time.perf_counter()
        svc = SearchService(self.session)
        # One hybrid search per kind of text, so that the long and numerous
        # tafsir passages cannot crowd the hadith and the ayat out of the
        # candidate list before the reranker has seen them.
        hits: list[SearchHit] = []
        for doc_types, limit in (
            (["hadith_text"], self.settings.ASK_CANDIDATES_HADITH),
            (["quran_verse", "quran_translation"], self.settings.ASK_CANDIDATES_QURAN),
            (["tafsir_entry"], self.settings.ASK_CANDIDATES_TAFSIR),
        ):
            try:
                hits.extend(
                    svc.search(question, CONTENT_LANGS, doc_types=doc_types, limit=limit, mode="hybrid", rerank=False)
                )
            except Exception:  # one failing stage must not hide the others
                log.exception("retrieval stage failed for %s", doc_types)
                self.session.rollback()
        groups: dict[str, list[SearchHit]] = {}
        order: list[str] = []
        kinds: dict[str, str] = {}
        for h in hits:
            kind, key = _unit_key(h)
            if key not in groups:
                groups[key] = []
                order.append(key)
                kinds[key] = kind
            groups[key].append(h)
        # Interleave the kinds in their own rank order, with a nudge for
        # units found in several languages.
        by_kind: dict[str, list[str]] = {}
        for key in order:
            by_kind.setdefault(kinds[key], []).append(key)
        for keys in by_kind.values():
            position = {k: i for i, k in enumerate(keys)}
            keys.sort(key=lambda k: position[k] - 2 * (len({h.language_code for h in groups[k]}) - 1))
        ranked = [k for k in SearchService._interleave([by_kind.get("hadith", []), by_kind.get("quran", []), by_kind.get("tafsir", [])])]
        # Ayat as units of their own: the verse-centric search (roots,
        # themes, translations) finds the ayah a question is about even when
        # long tafsir and hadith passages crowd the passage-level ranking.
        verse_keys = self._verse_candidates(question, answer_lang)
        for vk in verse_keys:
            key = f"quran:{vk}"
            if key not in kinds:
                kinds[key] = "quran"
                groups[key] = []
        head, tail = ranked[:4], ranked[4:]
        merged = head + [f"quran:{vk}" for vk in verse_keys if f"quran:{vk}" not in head] + [k for k in tail if k not in verse_keys]
        seen: set[str] = set()
        candidates = [k for k in merged if not (k in seen or seen.add(k))][: self.settings.ASK_RERANK_CANDIDATES]
        evidence = [self._load(kinds[k], k, groups[k]) for k in candidates]
        evidence = [e for e in evidence if e is not None]
        t1 = time.perf_counter()

        rerank_ms = 0.0
        scored: list[tuple[str, float]] = []
        if len(evidence) > 1:
            passages = [_rerank_text(e, question_lang, self.settings.ASK_RERANK_CHARS) for e in evidence]
            try:
                scores = embeddings.rerank(question, passages)
                for e, s in zip(evidence, scores):
                    e.score = s
                evidence.sort(key=lambda e: -e.score)
                rerank_ms = (time.perf_counter() - t1) * 1000
                scored = [(e.unit_key, round(e.score, 2)) for e in evidence]
                floor = self.settings.ASK_MIN_SCORE
                if evidence:
                    floor = max(floor, evidence[0].score - self.settings.ASK_SCORE_MARGIN)
                evidence = [e for e in evidence if e.score >= floor]
            except embeddings.SemanticUnavailable as exc:
                log.warning("reranker unavailable, keeping fused order: %s", exc)
            except Exception:  # a reranker fault must not break the answer
                log.exception("reranker failed, keeping fused order")
        evidence = self._diversify(evidence)[: self.settings.ASK_EVIDENCE]
        for i, e in enumerate(evidence, start=1):
            e.n = i
        timings = {
            "retrieval_ms": round((t1 - t0) * 1000),
            "rerank_ms": round(rerank_ms),
            "candidates": len(candidates),
            "scores": scored,
        }
        return evidence, timings

    def _verse_candidates(self, question: str, answer_lang: str) -> list[str]:
        """Verse keys from the verse-centric Quran search, best first."""
        try:
            from app.services.verse_search import quran_verse_search

            langs = ["ar", "ur", "en"]
            result = quran_verse_search(
                self.session, question, langs,
                translation_language=None, order="relevance",
                limit=self.settings.ASK_VERSE_CANDIDATES, mode="hybrid",
            )
            return [item.verse_key for item in result.items]
        except Exception:  # never let the extra stage break retrieval
            log.exception("verse stage failed")
            self.session.rollback()
            return []

    def _diversify(self, evidence: list[Evidence]) -> list[Evidence]:
        """Keep the score order but cap tafsir passages (three languages of
        one commentary say the same thing) and show one narration of a
        hadith that a collection gives in several variants (Muslim 2209 a,
        b, c, d): the rest move to the end of the list."""
        out: list[Evidence] = []
        rest: list[Evidence] = []
        tafsir = 0
        seen_bases: set[str] = set()
        for e in evidence:
            if e.kind == "tafsir":
                if tafsir >= self.settings.ASK_MAX_TAFSIR:
                    rest.append(e)
                    continue
                tafsir += 1
            elif e.kind == "hadith":
                base = f"{e.ref.get('collection')}:{re.sub(r'[a-z]$', '', first_number(e.ref.get('hadith_number', '')))}"
                if base in seen_bases:
                    rest.append(e)
                    continue
                seen_bases.add(base)
            out.append(e)
        return out + rest

    # -- loaders: full verbatim texts of one unit ---------------------------- #

    def _load(self, kind: str, key: str, hits: list[SearchHit]) -> Evidence | None:
        kinds_order = ["fulltext", "partial", "semantic", "fuzzy"]
        match = (
            sorted({h.match for h in hits}, key=lambda m: kinds_order.index(m) if m in kinds_order else 9)[0]
            if hits else "verse"
        )
        if kind == "quran":
            return self._load_verse(key, hits, match)
        if kind == "hadith":
            return self._load_hadith(key, hits, match)
        return self._load_tafsir(key, hits, match)

    def _load_verse(self, key: str, hits: list[SearchHit], match: str) -> Evidence | None:
        verse_key = key.split(":", 1)[1]
        row = self.session.execute(
            select(Verse, Chapter).join(Chapter, Chapter.id == Verse.chapter_id).where(Verse.verse_key == verse_key)
        ).first()
        if row is None:
            return None
        verse, chapter = row
        texts = {"ar": verse.text_uthmani}
        resources: dict[str, str] = {}
        for tr, res in self.session.execute(
            select(VerseTranslation, TranslationResource)
            .join(TranslationResource, TranslationResource.id == VerseTranslation.resource_id)
            .where(VerseTranslation.verse_id == verse.id)
        ):
            if res.language_code not in texts:
                texts[res.language_code] = tr.text
                resources[res.language_code] = res.name
        return Evidence(
            n=0, kind="quran", unit_key=key, citation=f"Quran {verse_key}", texts=texts, match=match,
            ref={
                "verse_key": verse_key,
                "chapter_id": chapter.id,
                "verse_number": verse.verse_number,
                "chapter_name_simple": chapter.name_simple,
                "chapter_name_arabic": chapter.name_arabic,
                "translations": resources,
            },
        )

    def _load_hadith(self, key: str, hits: list[SearchHit], match: str) -> Evidence | None:
        _, coll_key, number = key.split(":", 2)
        row = self.session.execute(
            select(Hadith, HadithCollection)
            .join(HadithCollection, HadithCollection.id == Hadith.collection_id)
            .where(HadithCollection.key == coll_key, Hadith.hadith_number == number)
            .order_by(Hadith.position)
        ).first()
        if row is None:
            return None
        hadith, coll = row
        texts = {
            t.language_code: t.text
            for t in self.session.scalars(select(HadithText).where(HadithText.hadith_id == hadith.id))
        }
        book = self.session.get(HadithBook, hadith.book_id) if hadith.book_id else None
        chapter = self.session.get(HadithChapter, hadith.chapter_id) if hadith.chapter_id else None
        shown = display_number(hadith.hadith_number)
        return Evidence(
            n=0, kind="hadith", unit_key=key, citation=f"{coll.name} {shown}", texts=texts, match=match,
            ref={
                "collection": coll_key,
                "collection_name": coll.name,
                "collection_name_arabic": coll.name_arabic,
                "hadith_number": shown,
                "book_number": book.number if book else None,
                "book_source_number": book.source_number if book else None,
                "book_name": book.name if book else None,
                "book_name_arabic": book.name_arabic if book else None,
                "chapter": (
                    {"number": chapter.number, "title": chapter.title, "title_arabic": chapter.title_arabic}
                    if chapter else None
                ),
                "grades": hadith.grades,
                "sunnah_url": f"https://sunnah.com/{coll_key}:{first_number(hadith.hadith_number)}",
            },
        )

    def _load_tafsir(self, key: str, hits: list[SearchHit], match: str) -> Evidence | None:
        best = hits[0]
        entry = self.session.get(TafsirEntry, best.source_row_id)
        if entry is None:
            return None
        edition = self.session.get(TafsirEdition, entry.edition_id)
        verse = self.session.get(Verse, entry.verse_id)
        verse_key = verse.verse_key if verse else str(best.ref.get("verse_key"))
        keys = best.ref.get("verse_keys") or [verse_key]
        return Evidence(
            n=0, kind="tafsir", unit_key=key, citation=best.citation,
            texts={best.language_code: entry.text}, match=match,
            snippet=best.snippet or _plain(entry.text)[:1200],
            ref={
                "verse_key": verse_key,
                "verse_keys": keys,
                "chapter_id": verse.chapter_id if verse else None,
                "edition": edition.name if edition else None,
                "language_code": best.language_code,
            },
        )


# --------------------------------------------------------------------------- #
# Composer (llama.cpp server, OpenAI-compatible API)
# --------------------------------------------------------------------------- #


class LlmUnavailable(RuntimeError):
    pass


SYSTEM_PROMPT = """You are Elaaj, a careful assistant inside an Islamic reference library. You receive numbered passages from the Quran, the hadith collections and Tafsir Ibn Kathir, then a reader's question.

Rules you never break:
1. Answer only from the passages. Add no knowledge, no ruling, no story and no reference that is not in them.
2. Write in {language}. Write 2 to 4 short sentences.
3. Every sentence ends with the number of the passage it rests on, like [2] or [1][3].
4. Do not quote the Arabic text and do not put any words inside quotation marks; the reader sees the passages themselves. Say in your own words what a passage teaches or recommends.
5. Do not mention passages that do not answer the question.
6. Do not give medical or legal advice beyond what the passages say. Do not address the reader as a scholar would with a fatwa.

Output format, exactly:
First line: RELEVANT: followed by the numbers of the passages that answer the question, separated by commas, or the word none.
Then the sentences. If the first line is "RELEVANT: none", write nothing else."""


def _passage_block(evidence: list[Evidence], lang: str, chars: int) -> str:
    """Passages for the model. English is used whenever we hold it: it costs
    a third of the tokens of Urdu or Arabic on a CPU, and the model writes
    the answer in the reader's language regardless. The reader always sees
    the passages in their own language; this text is for the model only."""
    lines = []
    for e in evidence:
        head = e.citation
        if e.kind == "hadith":
            grades = e.ref.get("grades") or []
            g = next((x for x in grades if x.get("lang") == "en"), grades[0] if grades else None)
            if g:
                head += f" (graded {g.get('grade')}" + (f" by {g.get('graded_by')}" if g.get("graded_by") else "") + ")"
            chapter = (e.ref.get("chapter") or {}).get("title")
            if chapter:
                head += f", chapter: {chapter}"
        lines.append(f"[{e.n}] {head}\n{_text_for(e, 'en', chars)}")
    return "\n\n".join(lines)


class AskComposer:
    def __init__(self):
        self.settings = get_settings()

    @property
    def enabled(self) -> bool:
        return bool(self.settings.LLM_BASE_URL)

    def messages(self, question: str, evidence: list[Evidence], lang: str) -> list[dict]:
        shown = evidence[: self.settings.ASK_MODEL_PASSAGES]
        language = LANGUAGE_NAMES.get(lang, "English")
        return [
            {"role": "system", "content": SYSTEM_PROMPT.replace("{language}", language)},
            {
                "role": "user",
                "content": (
                    f"Passages:\n\n{_passage_block(shown, lang, self.settings.ASK_PASSAGE_CHARS)}\n\n"
                    f"Question: {question.strip()}\n\nAnswer in {language}."
                ),
            },
        ]

    async def stream_tokens(self, messages: list[dict]) -> AsyncIterator[str]:
        """Raw text deltas from the model server."""
        if not self.enabled:
            raise LlmUnavailable("LLM_BASE_URL is not set")
        body = {
            "model": self.settings.LLM_MODEL,
            "messages": messages,
            "max_tokens": self.settings.LLM_MAX_TOKENS,
            "temperature": 0.15,
            "top_p": 0.9,
            "stream": True,
            # Qwen3 hybrid models would otherwise think out loud until the
            # token budget is gone; instruct models ignore the flag.
            "chat_template_kwargs": {"enable_thinking": False},
        }
        url = self.settings.LLM_BASE_URL.rstrip("/") + "/v1/chat/completions"
        timeout = httpx.Timeout(self.settings.LLM_TIMEOUT_S, connect=10.0)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream("POST", url, json=body) as response:
                    if response.status_code != 200:
                        detail = (await response.aread())[:200]
                        raise LlmUnavailable(f"model server returned {response.status_code}: {detail!r}")
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            chunk = json.loads(payload)
                        except ValueError:
                            continue
                        for choice in chunk.get("choices", []):
                            delta = (choice.get("delta") or {}).get("content")
                            if delta:
                                yield delta
        except httpx.HTTPError as exc:
            raise LlmUnavailable(f"model server unreachable: {exc}") from exc


# --------------------------------------------------------------------------- #
# Sentence buffer with citation verification
# --------------------------------------------------------------------------- #


@dataclass
class VerifiedSentence:
    text: str
    cites: list[int]


class GroundingFilter:
    """Turns the model's token stream into verified sentences.

    The first line ("RELEVANT: 1, 3" or "RELEVANT: none") selects which
    passages may be cited. Each later sentence must carry at least one
    marker that points to a selected passage we actually gave the model;
    markers to anything else are removed and a sentence left without a
    valid marker is dropped and counted.
    """

    def __init__(self, allowed_numbers: set[int], sources: dict[int, str] | None = None):
        self.given = set(allowed_numbers)
        # n -> comparison form of every text of that passage, for quotes.
        self.sources = sources or {}
        self.unverified_quotes = 0
        self.allowed: set[int] | None = None  # None until the first line is read
        self.none = False
        self.header_done = False
        self.buffer = ""
        self.dropped = 0
        self.cited: set[int] = set()

    def feed(self, delta: str) -> list[VerifiedSentence]:
        self.buffer += delta
        out: list[VerifiedSentence] = []
        if not self.header_done:
            if "\n" not in self.buffer:
                # Tolerate a model that skips the header: once the buffer
                # clearly is prose, treat every given passage as allowed.
                if len(self.buffer) > 24 and not self.buffer.lstrip().upper().startswith("RELEVANT"):
                    self.allowed = set(self.given)
                    self.header_done = True
                else:
                    return out
            else:
                first, rest = self.buffer.split("\n", 1)
                self._read_header(first)
                self.buffer = rest
                self.header_done = True
        if self.none:
            self.buffer = ""
            return out
        while True:
            m = _SENTENCE.match(self.buffer.lstrip())
            if not m:
                break
            sentence = m.group("s")
            self.buffer = self.buffer.lstrip()[len(sentence):]
            verified = self._verify(sentence)
            if verified:
                out.append(verified)
        return out

    def finish(self) -> list[VerifiedSentence]:
        if not self.header_done and self.buffer.strip():
            first, _, rest = self.buffer.partition("\n")
            if first.strip().upper().startswith("RELEVANT"):
                self._read_header(first)
                self.buffer = rest
            else:
                self.allowed = set(self.given)
            self.header_done = True
        if self.none:
            return []
        rest = self.buffer.strip()
        self.buffer = ""
        if not rest:
            return []
        verified = self._verify(rest)
        return [verified] if verified else []

    def _read_header(self, line: str) -> None:
        m = _RELEVANT.match(line)
        if not m:
            self.allowed = set(self.given)
            return
        value = m.group(1).strip().lower()
        if value.startswith("none") or not value:
            self.none = True
            self.allowed = set()
            return
        numbers = {int(x) for x in re.findall(r"\d+", value)}
        self.allowed = numbers & self.given or set(self.given)

    def _verify(self, sentence: str) -> VerifiedSentence | None:
        allowed = self.allowed if self.allowed is not None else self.given
        cites: list[int] = []

        def keep(m: re.Match) -> str:
            nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
            good = [n for n in nums if n in allowed]
            for n in good:
                if n not in cites:
                    cites.append(n)
            return "".join(f"[{n}]" for n in good)

        text = _MARKER.sub(keep, sentence).strip()
        text = re.sub(r"\s+", " ", text)
        if not cites or not re.search(r"\w", text.replace("[", " ")):
            self.dropped += 1
            return None
        # A sentence that opens a quotation and never closes it (or the
        # tail of a quotation the splitter cut through) cannot be checked.
        if sum(text.count(ch) for ch in "«»\"“”") % 2 == 1:
            self.unverified_quotes += 1
            self.dropped += 1
            return None
        # A quotation must occur, word for word, in a passage the sentence
        # cites. Anything else is the model's own wording in quote marks.
        if self.sources:
            for quoted in _QUOTE.findall(text):
                key = quote_key(quoted)
                if len(key) < 8:
                    continue
                if not any(key in self.sources.get(n, "") for n in cites):
                    self.unverified_quotes += 1
                    self.dropped += 1
                    return None
        self.cited.update(cites)
        return VerifiedSentence(text=text, cites=cites)


# --------------------------------------------------------------------------- #
# Serialisation
# --------------------------------------------------------------------------- #


def evidence_payload(e: Evidence) -> dict:
    return asdict(e)


def quote_sources(evidence: list[Evidence]) -> dict[int, str]:
    """n -> comparison form of all texts of the passage (see quote_key)."""
    out: dict[int, str] = {}
    for e in evidence:
        parts = list(e.texts.values())
        if e.snippet:
            parts.append(e.snippet)
        out[e.n] = " ".join(quote_key(t) for t in parts)
    return out
