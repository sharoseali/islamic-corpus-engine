"""Monthly sunnah.com refresh check: fetch again, compare, report. No writes.

sunnah.com asks integrators to cache its data and refresh it about once a
month. This script re-fetches the six collections into a new dated archive
snapshot (corpus/original/hadith/sunnah/<date>/, write-once as always) and
compares them with what the database holds:

  - hadith present in the API but not in the database (added upstream)
  - hadith in the database but no longer served (removed upstream)
  - Arabic or English text changed (compared after markup and diacritics
    are removed, so a cosmetic change is listed as "cosmetic")
  - grading changed
  - chapter heading changed

The report is written to corpus/manifests/sunnah_com/refresh-<date>.json
and summarised on the console. Nothing in the database changes: applying
a difference is a reviewed import, never an automatic overwrite.

Run:  python scripts/sunnah_refresh_report.py [--collections bukhari,muslim] [--snapshot YYYY-MM-DD]
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models.hadith import Hadith, HadithChapter, HadithCollection, HadithText  # noqa: E402
from app.pipelines.common.archive import CorpusArchive  # noqa: E402
from app.pipelines.hadith.sunnah_importer import (  # noqa: E402
    ARCHIVE_BASE,
    COLLECTIONS,
    PAGE_SIZE,
    PageUnavailable,
    SunnahClient,
    _plain_arabic,
    _plain_english,
)


def fetch_collection(client: SunnahClient, archive: CorpusArchive, key: str, snapshot: str) -> tuple[dict[str, dict], list[dict]]:
    """hadith number -> {ar, en, grades, chapter}; plus unavailable pages."""
    body, _, _ = client.get(f"/collections/{key}/books", {"limit": PAGE_SIZE, "page": 1})
    archive.store(f"{ARCHIVE_BASE}/{snapshot}/{key}/books.json", body)
    books = json.loads(body)["data"]
    items: dict[str, dict] = {}
    unavailable: list[dict] = []
    for b in books:
        number = b["bookNumber"]
        page = 1
        while True:
            try:
                body, _, _ = client.get(f"/collections/{key}/books/{number}/hadiths", {"limit": PAGE_SIZE, "page": page})
            except PageUnavailable:
                unavailable.append({"book": number, "page": page})
                break
            archive.store(f"{ARCHIVE_BASE}/{snapshot}/{key}/book-{number}/hadiths-p{page}.json", body)
            data = json.loads(body)
            for item in data.get("data", []):
                per_lang = {t.get("lang"): t for t in item.get("hadith", [])}
                items[str(item["hadithNumber"])] = {
                    "ar": _plain_arabic((per_lang.get("ar") or {}).get("body") or ""),
                    "en": _plain_english((per_lang.get("en") or {}).get("body") or ""),
                    "ar_raw": (per_lang.get("ar") or {}).get("body") or "",
                    "en_raw": (per_lang.get("en") or {}).get("body") or "",
                    "grades": sorted(
                        f"{g.get('graded_by') or ''}|{g.get('grade')}"
                        for t in per_lang.values() for g in (t.get("grades") or []) if (g.get("grade") or "").strip()
                    ),
                    "chapter": (per_lang.get("en") or {}).get("chapterTitle") or "",
                }
            if not data.get("next"):
                break
            page = int(data["next"])
    return items, unavailable


def database_collection(session, key: str) -> dict[str, dict]:
    coll = session.scalar(select(HadithCollection).where(HadithCollection.key == key))
    if coll is None:
        return {}
    out: dict[str, dict] = {}
    rows = session.execute(
        select(Hadith, HadithChapter.title)
        .outerjoin(HadithChapter, HadithChapter.id == Hadith.chapter_id)
        .where(Hadith.collection_id == coll.id)
    ).all()
    texts: dict[int, dict[str, str]] = {}
    for t in session.scalars(
        select(HadithText).where(HadithText.hadith_id.in_([h.id for h, _ in rows])).where(HadithText.alignment.is_(None))
    ):
        texts.setdefault(t.hadith_id, {})[t.language_code] = t.text
    for h, chapter_title in rows:
        tx = texts.get(h.id, {})
        out[h.hadith_number] = {
            "ar": _plain_arabic(tx.get("ar", "")),
            "en": _plain_english(tx.get("en", "")),
            "ar_raw": tx.get("ar", ""),
            "en_raw": tx.get("en", ""),
            "grades": sorted(f"{g.get('graded_by') or ''}|{g.get('grade')}" for g in (h.grades or [])),
            "chapter": chapter_title or "",
        }
    return out


def compare(key: str, upstream: dict[str, dict], held: dict[str, dict]) -> dict:
    report = {"added": sorted(set(upstream) - set(held)), "removed": sorted(set(held) - set(upstream)),
              "changed": [], "summary": Counter()}
    for number in sorted(set(upstream) & set(held)):
        u, h = upstream[number], held[number]
        kinds = []
        for lang in ("ar", "en"):
            if u[lang] != h[lang]:
                kinds.append(f"{lang}_text")
            elif u[f"{lang}_raw"] != h[f"{lang}_raw"]:
                kinds.append(f"{lang}_cosmetic")
        if u["grades"] != h["grades"]:
            kinds.append("grades")
        if u["chapter"] != h["chapter"]:
            kinds.append("chapter")
        if kinds:
            report["changed"].append({"hadith": number, "kinds": kinds})
            for k in kinds:
                report["summary"][k] += 1
    report["summary"] = dict(report["summary"])
    report["summary"]["added"] = len(report["added"])
    report["summary"]["removed"] = len(report["removed"])
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--collections", default=",".join(COLLECTIONS))
    parser.add_argument("--snapshot", default=date.today().isoformat())
    args = parser.parse_args()
    settings = get_settings()
    client = SunnahClient(settings.SUNNAH_API_KEY, settings.SUNNAH_API_BASE)
    archive = CorpusArchive(Path(settings.CORPUS_ROOT))
    full: dict = {"snapshot": args.snapshot, "collections": {}}
    with SessionLocal() as session:
        for key in [c.strip() for c in args.collections.split(",") if c.strip()]:
            upstream, unavailable = fetch_collection(client, archive, key, args.snapshot)
            held = database_collection(session, key)
            report = compare(key, upstream, held)
            report["unavailable_pages"] = unavailable
            report["upstream_count"] = len(upstream)
            report["held_count"] = len(held)
            full["collections"][key] = report
            print(f"{key:10} upstream {len(upstream):5} held {len(held):5}  {report['summary']}"
                  + (f"  unavailable pages {len(unavailable)}" if unavailable else ""))
    full["api_requests"] = client.requests
    out_dir = archive.manifests / "sunnah_com"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"refresh-{args.snapshot}.json"
    out.write_text(json.dumps(full, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"report written to {out}")


if __name__ == "__main__":
    main()
