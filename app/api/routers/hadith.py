"""Hadith endpoints: collections, books, hadith listing + detail."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.utils.hadith_numbers import display_number, first_number, lookup_key, number_parts
from app.models.hadith import Hadith, HadithBook, HadithChapter, HadithCollection, HadithText
from app.schemas.hadith import (
    HadithBookOut,
    HadithChapterOut,
    HadithCollectionOut,
    HadithDetailOut,
    HadithListItemOut,
    HadithTextOut,
)

router = APIRouter(prefix="/hadith", tags=["hadith"])

# Display order of the collections: the Sihah Sittah as usually listed.
CANONICAL_ORDER = ["bukhari", "muslim", "nasai", "abudawud", "tirmidhi", "ibnmajah"]

# Collections whose source of record is sunnah.com; their hadith have a
# canonical page there (https://sunnah.com/<collection>:<number>).
SUNNAH_COLLECTIONS = set(CANONICAL_ORDER)


def sunnah_url(collection_key: str, hadith_number: str) -> str | None:
    if collection_key not in SUNNAH_COLLECTIONS:
        return None
    return f"https://sunnah.com/{collection_key}:{first_number(hadith_number)}"


@router.get("/collections", response_model=list[HadithCollectionOut])
def list_collections(db: Session = Depends(get_db)) -> list[HadithCollectionOut]:
    collections = db.scalars(select(HadithCollection)).all()
    collections.sort(
        key=lambda c: (CANONICAL_ORDER.index(c.key) if c.key in CANONICAL_ORDER else 99, c.id)
    )
    out = []
    for c in collections:
        hadith_count = db.scalar(
            select(func.count(Hadith.id)).where(Hadith.collection_id == c.id)
        )
        book_count = db.scalar(
            select(func.count(HadithBook.id)).where(HadithBook.collection_id == c.id)
        )
        out.append(
            HadithCollectionOut(
                id=c.id,
                key=c.key,
                name=c.name,
                name_arabic=c.name_arabic,
                hadith_count=hadith_count or 0,
                book_count=book_count or 0,
            )
        )
    return out


@router.get("/collections/{key}/books", response_model=list[HadithBookOut])
def list_books(key: str, db: Session = Depends(get_db)) -> list[HadithBookOut]:
    collection = db.scalar(select(HadithCollection).where(HadithCollection.key == key))
    if collection is None:
        raise HTTPException(404, "Collection not found")
    books = db.scalars(
        select(HadithBook)
        .where(HadithBook.collection_id == collection.id)
        .order_by(HadithBook.number, HadithBook.source_number)
    ).all()
    out = []
    for b in books:
        count = db.scalar(
            select(func.count(Hadith.id)).where(Hadith.book_id == b.id)
        )
        out.append(
            HadithBookOut(
                id=b.id,
                number=b.number,
                source_number=b.source_number,
                name=b.name,
                name_arabic=b.name_arabic,
                name_urdu=b.name_urdu,
                hadith_count=count or 0,
            )
        )
    return out


@router.get(
    "/collections/{key}/books/{book_number}/hadiths",
    response_model=list[HadithListItemOut],
)
def list_hadiths_in_book(
    key: str,
    book_number: str,
    langs: str = Query("ar,ur,en"),
    db: Session = Depends(get_db),
) -> list[HadithListItemOut]:
    """`book_number` is the source identifier ("1", "35b", "introduction");
    a plain number also matches the book with that ordering number."""
    collection = db.scalar(select(HadithCollection).where(HadithCollection.key == key))
    if collection is None:
        raise HTTPException(404, "Collection not found")
    book = db.scalar(
        select(HadithBook).where(
            HadithBook.collection_id == collection.id,
            HadithBook.source_number == book_number.strip(),
        )
    )
    if book is None and book_number.strip().isdigit():
        book = db.scalar(
            select(HadithBook).where(
                HadithBook.collection_id == collection.id,
                HadithBook.number == int(book_number),
            ).order_by(HadithBook.source_number)
        )
    if book is None:
        raise HTTPException(404, "Book not found")

    wanted_langs = [x.strip() for x in langs.split(",") if x.strip()]
    hadiths = db.scalars(
        select(Hadith).where(Hadith.book_id == book.id).order_by(Hadith.position)
    ).all()
    return [_hadith_item(db, h, book, wanted_langs) for h in hadiths]


@router.get(
    "/collections/{key}/hadiths/{number}", response_model=HadithDetailOut
)
def get_hadith(
    key: str,
    number: str,
    langs: str = Query("ar,ur,en"),
    db: Session = Depends(get_db),
) -> HadithDetailOut:
    collection = db.scalar(select(HadithCollection).where(HadithCollection.key == key))
    if collection is None:
        raise HTTPException(404, "Collection not found")
    # Numbers are stored as served ("8 a", "958, 959, 960"); a URL carries
    # one number without spaces, which may be any number of a grouped entry.
    wanted = lookup_key(number)
    hadith = db.scalar(
        select(Hadith).where(
            Hadith.collection_id == collection.id,
            text(":wanted = ANY(string_to_array(replace(hadith_number, ' ', ''), ','))").bindparams(wanted=wanted),
        ).order_by(Hadith.position)
    )
    if hadith is None and wanted.isdigit():
        # Sahih Muslim numbers its variants "2209 a", "2209 b"; a bare
        # "2209" (as on sunnah.com) resolves to the first variant.
        hadith = db.scalar(
            select(Hadith).where(
                Hadith.collection_id == collection.id,
                text(
                    ":wanted = ANY(string_to_array("
                    "regexp_replace(replace(hadith_number, ' ', ''), '([0-9])[a-z](,|$)', '\\1\\2', 'g'), ','))"
                ).bindparams(wanted=wanted),
            ).order_by(Hadith.position)
        )
    if hadith is None:
        raise HTTPException(404, "Hadith not found")
    book = db.get(HadithBook, hadith.book_id) if hadith.book_id else None
    wanted = [x.strip() for x in langs.split(",") if x.strip()]
    item = _hadith_item(db, hadith, book, wanted)
    # Neighbours in the source's own order, for the reader's previous/next.
    prev_number = db.scalar(
        select(Hadith.hadith_number)
        .where(Hadith.collection_id == collection.id, Hadith.position < hadith.position)
        .order_by(Hadith.position.desc())
        .limit(1)
    )
    next_number = db.scalar(
        select(Hadith.hadith_number)
        .where(Hadith.collection_id == collection.id, Hadith.position > hadith.position)
        .order_by(Hadith.position.asc())
        .limit(1)
    )
    total = db.scalar(select(func.count()).select_from(Hadith).where(Hadith.collection_id == collection.id))
    return HadithDetailOut(
        **item.model_dump(),
        collection_key=collection.key,
        collection_name=collection.name,
        position=hadith.position,
        total=total,
        prev_number=display_number(prev_number) if prev_number else None,
        next_number=display_number(next_number) if next_number else None,
    )


def _hadith_item(
    db: Session, hadith: Hadith, book: HadithBook | None, langs: list[str]
) -> HadithListItemOut:
    texts = db.scalars(
        select(HadithText).where(
            HadithText.hadith_id == hadith.id,
            HadithText.language_code.in_(langs),
        )
    ).all()
    order = {lang: i for i, lang in enumerate(langs)}
    texts_sorted = sorted(texts, key=lambda t: order.get(t.language_code, 99))
    chapter = db.get(HadithChapter, hadith.chapter_id) if hadith.chapter_id else None
    collection_key = hadith.collection.key
    return HadithListItemOut(
        id=hadith.id,
        hadith_number=display_number(hadith.hadith_number),
        arabic_number=hadith.arabic_number,
        book_number=book.number if book else None,
        book_source_number=book.source_number if book else None,
        book_name=book.name if book else None,
        grades=hadith.grades,
        chapter=(
            HadithChapterOut(number=chapter.number, title=chapter.title, title_arabic=chapter.title_arabic)
            if chapter
            else None
        ),
        sunnah_url=sunnah_url(collection_key, hadith.hadith_number),
        texts=[
            HadithTextOut(
                language_code=t.language_code, text=t.text, urn=t.urn, alignment=t.alignment
            )
            for t in texts_sorted
        ],
    )
