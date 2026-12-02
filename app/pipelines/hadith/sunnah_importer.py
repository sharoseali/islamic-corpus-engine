"""Official hadith importer: sunnah.com API -> corpus -> DB.

sunnah.com is the source of record for the six canonical collections:
Arabic text, English translation, gradings, books (kutub) and chapter
headings (abwab), each row with its sunnah.com URN. The API serves Arabic
and English only, so Urdu is attached from the pinned fawazahmed0 mirror:
an Urdu text is accepted for an official hadith only when the mirror's
Arabic text of the same hadith matches the official Arabic text (the
numbering alone is never trusted). How each Urdu text was attached is
recorded on the row (`alignment`), and every unmatched one is counted.

Every API response is archived byte for byte under
corpus/original/hadith/sunnah/<snapshot>/ with its SHA-256 before anything
is loaded. A snapshot is the date of the fetch, so a monthly re-fetch (as
sunnah.com asks) lands beside the earlier one and is diffed, never merged
silently.

Collections previously loaded from the mirror (Bukhari, Muslim) are
replaced by the official rows in the same transaction; the run manifest
carries a cross-check of the mirror texts against the official ones.

Limits honoured: 5 requests per second, 5,000 per day. The key is read
from SUNNAH_API_KEY (.env on the import machine) and never leaves it.

Run:  python -m app.pipelines.hadith.sunnah_importer [--collections a,b]
                                                     [--snapshot YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date

import httpx
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.models.hadith import Hadith, HadithBook, HadithChapter, HadithCollection, HadithText
from app.models.provenance import ImportRun, RawArtifact, Source
from app.pipelines.common.importer import BaseImporter
from app.pipelines.hadith.importer import CDN_BASE as MIRROR_CDN
from app.pipelines.hadith.importer import PINNED_COMMIT as MIRROR_COMMIT
from app.services.text_normalize import normalize_arabic
from app.utils.hadith_numbers import number_parts

log = logging.getLogger(__name__)

# The six canonical collections, in the order they are usually listed.
COLLECTIONS = ("bukhari", "muslim", "nasai", "abudawud", "tirmidhi", "ibnmajah")

PAGE_SIZE = 100  # the API caps a page at 100 items
MIN_INTERVAL = 0.34  # seconds between requests (limit: 5 per second; 429s seen at 4.5)
DAILY_BUDGET = 4800  # requests per run (limit: 5,000 per day), with margin

ARCHIVE_BASE = "hadith/sunnah"
MIRROR_ARCHIVE_BASE = "hadith/fawazahmed0"
BATCH_SIZE = 500

# Urdu attachment thresholds: word-set similarity of the normalised Arabic
# texts. A pair found through the numbering needs less (the numbering is
# evidence too); a pair found only by text must stand on its own.
NUMBER_MATCH_SIMILARITY = 0.45
TEXT_MATCH_SIMILARITY = 0.60
# Cross-check: below this similarity a mirror text is reported as differing.
CROSSCHECK_SAME = 0.90
CROSSCHECK_EXAMPLES = 40

_HTML_TAG = re.compile(r"<[^>]+>")
_NUMBER = re.compile(r"^(\d+)([a-zA-Z]?)$")


# --------------------------------------------------------------------------- #
# API client
# --------------------------------------------------------------------------- #


class PageUnavailable(RuntimeError):
    """The API keeps returning an error document for this request (a
    server-side fault in sunnah.com's data for that page or record)."""


class SunnahClient:
    """Rate limited, retrying client for api.sunnah.com."""

    def __init__(self, api_key: str, base_url: str):
        if not api_key:
            raise RuntimeError("SUNNAH_API_KEY is not set (put it in .env on this machine)")
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"X-API-Key": api_key, "Accept": "application/json"},
            timeout=60.0,
        )
        self._last = 0.0
        self.requests = 0

    def get(self, path: str, params: dict | None = None) -> tuple[bytes, int, str]:
        """GET -> (body bytes, status, full url). Retries on 429 and 5xx."""
        if self.requests >= DAILY_BUDGET:
            raise RuntimeError(
                f"request budget of {DAILY_BUDGET} for one run reached; continue tomorrow"
            )
        error_documents = 0
        for attempt in range(6):
            wait = self._last + MIN_INTERVAL - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            try:
                response = self._http.get(path, params=params)
            except httpx.TransportError as exc:
                log.warning("transport error on %s (%s), retrying", path, exc)
                time.sleep(2.0 * (attempt + 1))
                continue
            if response.status_code == 429 or response.status_code >= 500:
                log.warning("HTTP %s on %s, retrying", response.status_code, path)
                time.sleep(3.0 * (attempt + 1))
                continue
            response.raise_for_status()
            # The API has returned HTTP 200 with an error document in the
            # body ({"error": {"code": 500, ...}}); never archive those.
            try:
                payload = json.loads(response.content)
            except ValueError:
                payload = None
            if not isinstance(payload, dict) or "error" in payload:
                error_documents += 1
                if error_documents >= 2:
                    raise PageUnavailable(f"{path} {params}: {response.content[:120]!r}")
                log.warning("error document on %s, retrying once: %s", path, response.content[:120])
                time.sleep(2.0)
                continue
            return response.content, response.status_code, str(response.url)
        raise RuntimeError(f"giving up on {path} after repeated failures")


# --------------------------------------------------------------------------- #
# Mirror editions (Urdu source, Arabic for verification)
# --------------------------------------------------------------------------- #


def _plain_arabic(text: str) -> str:
    return normalize_arabic(_HTML_TAG.sub(" ", text or ""))


def _similarity(a_words: frozenset[str], b_words: frozenset[str]) -> float:
    if not a_words or not b_words:
        return 0.0
    return len(a_words & b_words) / len(a_words | b_words)


@dataclass
class MirrorEntry:
    index: int
    hadith_number: str
    arabic_number: str | None
    arabic_words: frozenset[str]
    arabic_plain: str
    urdu: str
    english_plain: str


@dataclass
class MirrorCollection:
    key: str
    entries: list[MirrorEntry]
    urdu_artifact: RawArtifact
    arabic_artifact: RawArtifact
    by_number: dict[str, list[MirrorEntry]] = field(default_factory=dict)
    by_arabic_number: dict[str, list[MirrorEntry]] = field(default_factory=dict)
    trigrams: dict[tuple[str, str, str], list[int]] = field(default_factory=dict)

    def build_indexes(self) -> None:
        by_number: dict[str, list[MirrorEntry]] = defaultdict(list)
        by_arabic: dict[str, list[MirrorEntry]] = defaultdict(list)
        trigrams: dict[tuple[str, str, str], list[int]] = defaultdict(list)
        for e in self.entries:
            by_number[e.hadith_number].append(e)
            if e.arabic_number:
                by_arabic[e.arabic_number].append(e)
            words = e.arabic_plain.split()
            seen: set[tuple[str, str, str]] = set()
            for i in range(len(words) - 2):
                tri = (words[i], words[i + 1], words[i + 2])
                if tri not in seen:
                    seen.add(tri)
                    trigrams[tri].append(e.index)
        self.by_number = dict(by_number)
        self.by_arabic_number = dict(by_arabic)
        self.trigrams = dict(trigrams)

    def candidates_by_number(self, base: str, letter: str) -> list[MirrorEntry]:
        """Mirror entries whose numbering can denote the official number."""
        out: list[MirrorEntry] = []
        if letter:
            # Muslim: official "8 a" is the mirror's Abd al-Baqi "8.01".
            variant = f"{base}.{ord(letter.lower()) - ord('a') + 1:02d}"
            out += self.by_arabic_number.get(variant, [])
        else:
            out += self.by_arabic_number.get(base, [])
            out += self.by_number.get(base, [])
        unique: list[MirrorEntry] = []
        for e in out:
            if e not in unique:
                unique.append(e)
        return unique

    def candidates_by_text(self, words_in_order: list[str], limit: int = 3) -> list[MirrorEntry]:
        """Mirror entries sharing the most word trigrams with the text."""
        counts: Counter[int] = Counter()
        for i in range(len(words_in_order) - 2):
            tri = (words_in_order[i], words_in_order[i + 1], words_in_order[i + 2])
            for idx in self.trigrams.get(tri, ()):
                counts[idx] += 1
        return [self.entries[idx] for idx, _ in counts.most_common(limit)]


# --------------------------------------------------------------------------- #
# Importer
# --------------------------------------------------------------------------- #


@dataclass
class _Official:
    """One hadith as served by sunnah.com, before it becomes rows."""

    position: int
    book: HadithBook
    chapter: HadithChapter | None
    hadith_number: str
    grades: list[dict] | None
    texts: dict[str, tuple[str, int | None]]  # lang -> (body, urn)
    artifact: RawArtifact
    arabic_words: frozenset[str] = frozenset()
    arabic_plain: str = ""
    english_plain: str = ""


class SunnahImporter(BaseImporter):
    source_key = "sunnah_com"
    source_name = "sunnah.com API (official)"
    source_base_url = "https://api.sunnah.com"
    source_license = (
        "Served by sunnah.com through its API for use with attribution; the "
        "Arabic texts are the classical collections, the English translations "
        "and gradings are those published on sunnah.com."
    )
    source_attribution = "Hadith texts, translations and gradings from sunnah.com (api.sunnah.com)."
    importer_name = "hadith.sunnah"
    importer_version = "1.0.0"

    def __init__(
        self,
        session,
        corpus_root="corpus",
        *,
        collections: tuple[str, ...] = COLLECTIONS,
        snapshot: str | None = None,
        replace_mirror: bool = True,
    ):
        super().__init__(session, corpus_root)
        settings = get_settings()
        self.client = SunnahClient(settings.SUNNAH_API_KEY, settings.SUNNAH_API_BASE)
        self._mirror_http = httpx.Client(timeout=120.0, follow_redirects=True)
        self.collections = tuple(collections)
        self.snapshot = snapshot or date.today().isoformat()
        self.replace_mirror = replace_mirror
        self._unavailable: dict[str, list[dict]] = {}

    # ------------------------------------------------------------------ #

    def execute(self) -> dict:
        stats: dict = {
            "snapshot": self.snapshot,
            "mirror_commit": MIRROR_COMMIT,
            "collections": {},
        }
        for key in self.collections:
            self._prepare_slot(key, stats)
            mirror = self._load_mirror(key)
            stats["collections"][key] = self._import_collection(key, mirror)
            self.session.flush()
            log.info("%s done: %s", key, json.dumps(stats["collections"][key]["counts"]))
        stats["api_requests"] = self.client.requests
        if self._unavailable:
            stats["unavailable_records"] = self._unavailable
        return stats

    # -- existing data -------------------------------------------------- #

    def _prepare_slot(self, key: str, stats: dict) -> None:
        """Refuse to touch an official collection; replace a mirror one."""
        existing = self.session.scalar(select(HadithCollection).where(HadithCollection.key == key))
        if existing is None:
            return
        origin = self.session.execute(
            select(Source.key)
            .join(ImportRun, ImportRun.source_id == Source.id)
            .join(RawArtifact, RawArtifact.import_run_id == ImportRun.id)
            .where(RawArtifact.id == existing.raw_artifact_id)
        ).scalar_one()
        if origin == self.source_key:
            raise RuntimeError(
                f"Collection '{key}' is already the official sunnah.com import "
                f"(collection id {existing.id}). A refresh is a reviewed operation; "
                "use the refresh report instead of re-importing."
            )
        if not self.replace_mirror:
            raise RuntimeError(
                f"Collection '{key}' exists from source '{origin}'; run with "
                "replace_mirror=True to replace it with the official rows."
            )
        hadith_ids = select(Hadith.id).where(Hadith.collection_id == existing.id)
        removed_texts = self.session.execute(
            delete(HadithText).where(HadithText.hadith_id.in_(hadith_ids))
        ).rowcount
        removed = self.session.execute(delete(Hadith).where(Hadith.collection_id == existing.id)).rowcount
        self.session.execute(delete(HadithChapter).where(HadithChapter.collection_id == existing.id))
        self.session.execute(delete(HadithBook).where(HadithBook.collection_id == existing.id))
        self.session.execute(delete(HadithCollection).where(HadithCollection.id == existing.id))
        self.session.flush()
        stats.setdefault("replaced", {})[key] = {
            "previous_source": origin,
            "hadiths_removed": removed,
            "texts_removed": removed_texts,
        }
        log.info("%s: replaced %d rows from '%s'", key, removed, origin)

    # -- mirror ----------------------------------------------------------- #

    def _fetch_mirror_edition(self, key: str, prefix: str) -> tuple[dict, RawArtifact]:
        edition = f"{prefix}-{key}"
        url = f"{MIRROR_CDN}/editions/{edition}.min.json"
        response = self._mirror_http.get(url)
        response.raise_for_status()
        artifact = self.archive_bytes(
            f"{MIRROR_ARCHIVE_BASE}/{edition}.min.json",
            response.content,
            endpoint=url,
            http_status=response.status_code,
        )
        return json.loads(response.content), artifact

    def _load_mirror(self, key: str) -> MirrorCollection:
        ara, ara_artifact = self._fetch_mirror_edition(key, "ara")
        urd, urd_artifact = self._fetch_mirror_edition(key, "urd")
        eng, _ = self._fetch_mirror_edition(key, "eng")
        # Entries numbered 0 are prefaces (the Urdu Muslim edition carries the
        # translator's preface as entry 0), not hadith.
        ar_list, ur_list, en_list = (
            [h for h in ed["hadiths"] if str(h.get("hadithnumber")) != "0"]
            for ed in (ara, urd, eng)
        )
        if not (len(ar_list) == len(ur_list) == len(en_list)):
            raise ValueError(
                f"{key}: mirror editions differ in length "
                f"(ar {len(ar_list)}, ur {len(ur_list)}, en {len(en_list)})"
            )
        entries: list[MirrorEntry] = []
        for i, (a, u, e) in enumerate(zip(ar_list, ur_list, en_list)):
            if str(a.get("hadithnumber")) != str(u.get("hadithnumber")):
                raise ValueError(f"{key}: mirror ar/ur editions not aligned at index {i}")
            plain = _plain_arabic(a.get("text") or "")
            entries.append(
                MirrorEntry(
                    index=i,
                    hadith_number=_mirror_number(a.get("hadithnumber")),
                    arabic_number=_mirror_number(a.get("arabicnumber")) if a.get("arabicnumber") is not None else None,
                    arabic_words=frozenset(plain.split()),
                    arabic_plain=plain,
                    urdu=(u.get("text") or "").strip(),
                    english_plain=_plain_english(e.get("text") or ""),
                )
            )
        mirror = MirrorCollection(key, entries, urd_artifact, ara_artifact)
        mirror.build_indexes()
        return mirror

    # -- official --------------------------------------------------------- #

    def _api(self, key: str, relative: str, path: str, params: dict | None = None) -> tuple[dict, RawArtifact]:
        body, status, url = self.client.get(path, params)
        artifact = self.archive_bytes(
            f"{ARCHIVE_BASE}/{self.snapshot}/{key}/{relative}",
            body,
            endpoint=url,
            request_params=params,
            http_status=status,
        )
        return json.loads(body), artifact

    def _import_collection(self, key: str, mirror: MirrorCollection) -> dict:
        meta, meta_artifact = self._api(key, "collection.json", f"/collections/{key}")
        titles = {c.get("lang"): c for c in meta.get("collection", [])}
        collection = HadithCollection(
            key=key,
            name=(titles.get("en") or {}).get("title") or key,
            name_arabic=(titles.get("ar") or {}).get("title"),
            raw_artifact_id=meta_artifact.id,
        )
        self.session.add(collection)
        self.session.flush()

        # Books, in the order the API lists them (all pages).
        books_data: list[dict] = []
        page = 1
        while True:
            relative = "books.json" if page == 1 else f"books-p{page}.json"
            data, books_artifact = self._api(
                key, relative, f"/collections/{key}/books", {"limit": PAGE_SIZE, "page": page}
            )
            books_data.extend(data.get("data", []))
            if not data.get("next"):
                break
            page = int(data["next"])

        officials: list[_Official] = []
        counts = Counter()
        position = 0
        for b in books_data:
            book_number = _book_number(b["bookNumber"])
            names = {x.get("lang"): x.get("name") for x in b.get("book", [])}
            book = HadithBook(
                collection_id=collection.id,
                number=book_number,
                source_number=str(b["bookNumber"]).strip(),
                name=names.get("en"),
                name_arabic=names.get("ar"),
                raw_artifact_id=books_artifact.id,
            )
            self.session.add(book)
            self.session.flush()
            counts["books"] += 1

            chapters: dict[str, HadithChapter] = {}
            for item, artifact in self._book_items(key, b, counts):
                position += 1
                per_lang = {t.get("lang"): t for t in item.get("hadith", [])}
                chapter = self._chapter(collection, book, item, per_lang, chapters, artifact)
                grades = [
                    {"graded_by": g.get("graded_by") or None, "grade": g.get("grade"), "lang": lang}
                    for lang, t in per_lang.items()
                    for g in (t.get("grades") or [])
                    if (g.get("grade") or "").strip()
                ]
                texts: dict[str, tuple[str, int | None]] = {}
                for lang in ("ar", "en"):
                    t = per_lang.get(lang)
                    body = (t or {}).get("body") or ""
                    if body.strip():
                        texts[lang] = (body, t.get("urn"))
                    else:
                        counts[f"missing_{lang}"] += 1
                off = _Official(
                    position=position,
                    book=book,
                    chapter=chapter,
                    hadith_number=str(item.get("hadithNumber")),
                    grades=grades or None,
                    texts=texts,
                    artifact=artifact,
                )
                if "ar" in texts:
                    off.arabic_plain = _plain_arabic(texts["ar"][0])
                    off.arabic_words = frozenset(off.arabic_plain.split())
                if "en" in texts:
                    off.english_plain = _plain_english(texts["en"][0])
                officials.append(off)
            counts["chapters"] += len(chapters)

        counts["hadiths"] = len(officials)
        counts["graded"] = sum(1 for o in officials if o.grades)
        available = int(meta.get("totalAvailableHadith") or 0)
        if available and counts["hadiths"] + counts["unavailable_records"] != available:
            raise RuntimeError(
                f"{key}: the API lists {available} available hadith but {counts['hadiths']} "
                f"were fetched and {counts['unavailable_records']} are unavailable; "
                "refusing a partial import"
            )
        if counts["unavailable_records"]:
            log.warning("%s: %d records unavailable from the API (server-side errors): %s",
                        key, counts["unavailable_records"], self._unavailable.get(key))
        counts["api_total_available"] = int(meta.get("totalAvailableHadith") or 0)

        # Urdu from the mirror, verified against the official Arabic.
        alignment = self._align_urdu(officials, mirror)
        crosscheck = self._crosscheck(key, officials, alignment["pairs"], mirror)

        # Rows.
        inserted_texts = Counter()
        for off in officials:
            hadith = Hadith(
                collection_id=collection.id,
                book_id=off.book.id,
                chapter_id=off.chapter.id if off.chapter else None,
                position=off.position,
                hadith_number=off.hadith_number,
                arabic_number=None,
                hadith_in_book=None,
                grades=off.grades,
            )
            self.session.add(hadith)
            for lang, (body, urn) in off.texts.items():
                self.session.add(
                    HadithText(
                        hadith=hadith, language_code=lang, text=body, urn=urn,
                        raw_artifact_id=off.artifact.id,
                    )
                )
                inserted_texts[lang] += 1
            pair = alignment["pairs"].get(off.position)
            if pair is not None:
                entry, how = pair
                if entry.urdu:
                    self.session.add(
                        HadithText(
                            hadith=hadith, language_code="ur", text=entry.urdu,
                            alignment=how, raw_artifact_id=mirror.urdu_artifact.id,
                        )
                    )
                    inserted_texts["ur"] += 1
                else:
                    counts["urdu_empty_in_mirror"] += 1
            if off.position % BATCH_SIZE == 0:
                self.session.flush()
        self.session.flush()
        counts["texts_inserted"] = dict(inserted_texts)

        return {
            "counts": dict(counts),
            "urdu_alignment": alignment["stats"],
            "crosscheck": crosscheck,
        }

    def _book_items(self, key: str, book: dict, counts: Counter):
        """Yield (item, artifact) for every hadith of a book, in API order.

        Pages of 100 normally. When the API cannot serve a page (sunnah.com
        returns an error document for a few records, whatever the page
        size), the book is walked one record per page instead and each
        record the API cannot serve is counted as unavailable, never
        guessed from another source."""
        number = book["bookNumber"]
        path = f"/collections/{key}/books/{number}/hadiths"
        page = 1
        collected: list[tuple[dict, RawArtifact]] = []
        try:
            while True:
                data, artifact = self._api(
                    key, f"book-{number}/hadiths-p{page}.json", path, {"limit": PAGE_SIZE, "page": page}
                )
                collected.extend((item, artifact) for item in data.get("data", []))
                if not data.get("next"):
                    break
                page = int(data["next"])
            yield from collected
            return
        except PageUnavailable as exc:
            log.warning("%s book %s: page %d unavailable (%s); walking the book record by record",
                        key, number, page, exc)
        expected = int(book.get("numberOfHadith") or 0)
        for single in range(1, expected + 1):
            try:
                data, artifact = self._api(
                    key, f"book-{number}/record-{single}.json", path, {"limit": 1, "page": single}
                )
            except PageUnavailable:
                counts["unavailable_records"] += 1
                self._unavailable.setdefault(key, []).append({"book": number, "record": single})
                continue
            for item in data.get("data", []):
                yield item, artifact

    def _chapter(self, collection, book, item, per_lang, chapters, artifact) -> HadithChapter | None:
        source_id = str(item.get("chapterId") or "").strip()
        if not source_id:
            return None
        chapter = chapters.get(source_id)
        if chapter is None:
            number_raw = (per_lang.get("en") or per_lang.get("ar") or {}).get("chapterNumber")
            try:
                number = int(str(number_raw).strip()) if number_raw not in (None, "") else None
            except ValueError:
                number = None
            chapter = HadithChapter(
                collection_id=collection.id,
                book_id=book.id,
                source_id=source_id,
                number=number,
                title=(per_lang.get("en") or {}).get("chapterTitle") or None,
                title_arabic=(per_lang.get("ar") or {}).get("chapterTitle") or None,
                raw_artifact_id=artifact.id,
            )
            self.session.add(chapter)
            self.session.flush()
            chapters[source_id] = chapter
        return chapter

    # -- Urdu alignment --------------------------------------------------- #

    @staticmethod
    def _align_urdu(officials: list[_Official], mirror: MirrorCollection) -> dict:
        """For every official hadith pick the mirror entry (or entries, for a
        grouped number such as "958, 959, 960") whose Arabic matches."""
        pairs: dict[int, tuple[MirrorEntry, str]] = {}
        stats = Counter()
        used: Counter[int] = Counter()
        for off in officials:
            if not off.arabic_words:
                stats["no_official_arabic"] += 1
                continue
            # 1. by numbering, verified by the Arabic text
            chosen: list[MirrorEntry] = []
            for part in number_parts(off.hadith_number):
                m = _NUMBER.match(part)
                if not m:
                    continue
                best: tuple[float, MirrorEntry] | None = None
                for cand in mirror.candidates_by_number(m.group(1), m.group(2)):
                    sim = _similarity(off.arabic_words, cand.arabic_words)
                    if best is None or sim > best[0]:
                        best = (sim, cand)
                if best is not None:
                    chosen.append(best[1])
            if chosen:
                merged = _merge_entries(chosen)
                sim = _similarity(off.arabic_words, merged.arabic_words)
                if sim >= NUMBER_MATCH_SIMILARITY:
                    pairs[off.position] = (merged, "number")
                    for e in chosen:
                        used[e.index] += 1
                    stats["by_number"] += 1
                    if len(chosen) > 1:
                        stats["grouped_numbers"] += 1
                    continue
                stats["number_candidate_rejected"] += 1
            # 2. by Arabic text alone
            best = None
            for cand in mirror.candidates_by_text(off.arabic_plain.split()):
                sim = _similarity(off.arabic_words, cand.arabic_words)
                if best is None or sim > best[0]:
                    best = (sim, cand)
            if best is not None and best[0] >= TEXT_MATCH_SIMILARITY:
                pairs[off.position] = (best[1], "text")
                used[best[1].index] += 1
                stats["by_text"] += 1
            else:
                stats["unmatched"] += 1
        stats["mirror_entries_used_twice_or_more"] = sum(1 for n in used.values() if n > 1)
        stats["mirror_entries_total"] = len(mirror.entries)
        return {"pairs": pairs, "stats": dict(stats)}

    @staticmethod
    def _crosscheck(key: str, officials: list[_Official], pairs: dict, mirror: MirrorCollection) -> dict:
        """How far the mirror texts (previously served) are from the official
        ones, for the aligned pairs. Arabic for every collection, English for
        the two collections whose English the mirror had provided to users."""
        report: dict = {"arabic": Counter(), "english": Counter(), "examples": []}
        check_english = key in ("bukhari", "muslim")
        for off in officials:
            pair = pairs.get(off.position)
            if pair is None:
                continue
            entry, _ = pair
            sim_ar = _similarity(off.arabic_words, entry.arabic_words)
            bucket = "same" if sim_ar >= CROSSCHECK_SAME else "differs"
            report["arabic"][bucket] += 1
            example = None
            if bucket == "differs":
                example = {"hadith": off.hadith_number, "mirror": entry.hadith_number, "arabic_similarity": round(sim_ar, 3)}
            if check_english and off.english_plain and entry.english_plain:
                a, b = frozenset(off.english_plain.split()), frozenset(entry.english_plain.split())
                sim_en = _similarity(a, b)
                bucket_en = "same" if sim_en >= CROSSCHECK_SAME else "differs"
                report["english"][bucket_en] += 1
                if bucket_en == "differs":
                    example = example or {"hadith": off.hadith_number, "mirror": entry.hadith_number}
                    example["english_similarity"] = round(sim_en, 3)
            if example and len(report["examples"]) < CROSSCHECK_EXAMPLES:
                report["examples"].append(example)
        report["arabic"] = dict(report["arabic"])
        report["english"] = dict(report["english"])
        return report


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #


def _merge_entries(entries: list[MirrorEntry]) -> MirrorEntry:
    """One virtual mirror entry for a grouped official entry: texts joined
    in number order, each kept verbatim."""
    if len(entries) == 1:
        return entries[0]
    plain = " ".join(e.arabic_plain for e in entries)
    return MirrorEntry(
        index=entries[0].index,
        hadith_number=", ".join(e.hadith_number for e in entries),
        arabic_number=None,
        arabic_words=frozenset(plain.split()),
        arabic_plain=plain,
        urdu="\n\n".join(e.urdu for e in entries if e.urdu),
        english_plain=" ".join(e.english_plain for e in entries),
    )


def _mirror_number(value) -> str:
    """Mirror numbers come as int or float; '8.1' means variant 01 -> '8.01'
    is kept as written in the mirror ('8.01' strings), ints lose no digits."""
    if isinstance(value, float):
        text = repr(value)
        return text[:-2] if text.endswith(".0") else text
    return str(value)


def _plain_english(text: str) -> str:
    return " ".join(_HTML_TAG.sub(" ", text).lower().split())


def _book_number(raw) -> int:
    """Ordering number of a book: "introduction" is 0, "35b" sorts with 35.
    The verbatim identifier is kept separately (books.source_number)."""
    text = str(raw).strip().lower()
    if text == "introduction":
        return 0  # project convention: book 0 = introduction
    m = re.match(r"^(\d+)[a-z]?$", text)
    if m:
        return int(m.group(1))
    raise ValueError(f"unexpected book number {raw!r}")


def _main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--collections", default=",".join(COLLECTIONS),
                        help="comma-separated collection keys (default: the six canonical)")
    parser.add_argument("--snapshot", default=None, help="archive snapshot label, default today")
    parser.add_argument("--no-replace", action="store_true",
                        help="refuse to replace collections loaded from the mirror")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    from app.db.session import SessionLocal

    collections = tuple(c.strip() for c in args.collections.split(",") if c.strip())
    with SessionLocal() as session:
        importer = SunnahImporter(
            session, collections=collections, snapshot=args.snapshot,
            replace_mirror=not args.no_replace,
        )
        run = importer.run_import()
        print(f"Import run {run.id}: {run.status}")
        print(json.dumps(run.stats, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    _main(sys.argv[1:])
