"""Hadith models (schema: hadith).

Designed around sunnah.com's structure (collection -> book/kitab -> hadith)
so the official sunnah.com API import can slot in without schema changes.
Interim data comes from a pinned mirror; every row carries provenance and
nothing is invented - numbers and texts are stored exactly as served.

Numbering notes:
- `hadith_number`  - the source's primary number exactly as served
  (sunnah.com: Bukhari 1 to 7563, Muslim "8 a", "8 b", ...; the interim
  mirror: its own sequence). Text, because of the letter and decimal variants.
- `arabic_number`  - a secondary numbering when the source gives one
  (mirror Muslim: Abd al-Baqi number with variant decimals). Nullable.
- `position`       - 1-based order of the entry in the source; the
  guaranteed-unique key within a collection.
- `chapter_id`     - the bab (chapter heading) the hadith sits under, when
  the source provides chapters (sunnah.com does, the mirror does not).

Texts carry `urn` (sunnah.com's per-language identifier) and `alignment`,
which records how a text from a second source was attached to the row
(Urdu from the mirror: "number" when the numbering coincided and the Arabic
texts matched, "text" when the match was found by Arabic text). Official
texts have no alignment value.
"""

from sqlalchemy import (
    BigInteger,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import SCHEMA_HADITH, SCHEMA_METADATA, Base


class HadithCollection(Base):
    """A hadith book/collection (e.g. Sahih al-Bukhari)."""

    __tablename__ = "collections"
    __table_args__ = {"schema": SCHEMA_HADITH}

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)  # "bukhari"
    name: Mapped[str] = mapped_column(String(255))  # as served by source
    name_arabic: Mapped[str | None] = mapped_column(String(255))
    author: Mapped[str | None] = mapped_column(String(255))
    author_arabic: Mapped[str | None] = mapped_column(String(255))
    raw_artifact_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA_METADATA}.raw_artifacts.id")
    )

    books: Mapped[list["HadithBook"]] = relationship(back_populates="collection")
    chapters: Mapped[list["HadithChapter"]] = relationship(back_populates="collection")
    hadiths: Mapped[list["Hadith"]] = relationship(back_populates="collection")


class HadithBook(Base):
    """A book (kitab) within a collection, e.g. 'The Book of Faith'."""

    __tablename__ = "books"
    __table_args__ = (
        UniqueConstraint("collection_id", "source_number", name="collection_book_source"),
        {"schema": SCHEMA_HADITH},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey(f"{SCHEMA_HADITH}.collections.id")
    )
    # Ordering number (0 = introduction); "35b" shares 35 with book 35.
    number: Mapped[int] = mapped_column(SmallInteger)
    # The source's own identifier, verbatim: "1", "35b", "introduction".
    # Used in URLs and when asking the source for the book again.
    source_number: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(512))  # English, as served
    name_arabic: Mapped[str | None] = mapped_column(String(512))
    name_urdu: Mapped[str | None] = mapped_column(String(512))
    raw_artifact_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA_METADATA}.raw_artifacts.id")
    )

    collection: Mapped[HadithCollection] = relationship(back_populates="books")
    chapters: Mapped[list["HadithChapter"]] = relationship(back_populates="book")
    hadiths: Mapped[list["Hadith"]] = relationship(back_populates="book")


class HadithChapter(Base):
    """A chapter heading (bab) inside a book, e.g. 'What to say when in
    distress'. Headings are strong topical signals and are indexed for
    search, but shown only as the heading they are."""

    __tablename__ = "chapters"
    __table_args__ = (
        UniqueConstraint("book_id", "source_id", name="book_chapter_source"),
        {"schema": SCHEMA_HADITH},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey(f"{SCHEMA_HADITH}.collections.id")
    )
    book_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA_HADITH}.books.id"), index=True)
    source_id: Mapped[str] = mapped_column(String(16))  # sunnah.com chapterId, "1.10"
    number: Mapped[int | None] = mapped_column(Integer)  # chapterNumber when numeric
    title: Mapped[str | None] = mapped_column(Text)  # English, as served
    title_arabic: Mapped[str | None] = mapped_column(Text)
    raw_artifact_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA_METADATA}.raw_artifacts.id")
    )

    collection: Mapped[HadithCollection] = relationship(back_populates="chapters")
    book: Mapped[HadithBook] = relationship(back_populates="chapters")
    hadiths: Mapped[list["Hadith"]] = relationship(back_populates="chapter")


class Hadith(Base):
    """One hadith entry (structure only - texts live in hadith_texts)."""

    __tablename__ = "hadiths"
    __table_args__ = (
        UniqueConstraint("collection_id", "position", name="collection_position"),
        {"schema": SCHEMA_HADITH},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    collection_id: Mapped[int] = mapped_column(
        SmallInteger, ForeignKey(f"{SCHEMA_HADITH}.collections.id")
    )
    book_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{SCHEMA_HADITH}.books.id"), index=True
    )
    chapter_id: Mapped[int | None] = mapped_column(
        ForeignKey(f"{SCHEMA_HADITH}.chapters.id"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)  # 1-based order in source
    hadith_number: Mapped[str] = mapped_column(String(64), index=True)
    arabic_number: Mapped[str | None] = mapped_column(String(32), index=True)
    hadith_in_book: Mapped[int | None] = mapped_column(Integer)
    grades: Mapped[list | None] = mapped_column(JSONB)  # source gradings, verbatim

    collection: Mapped[HadithCollection] = relationship(back_populates="hadiths")
    book: Mapped[HadithBook | None] = relationship(back_populates="hadiths")
    chapter: Mapped[HadithChapter | None] = relationship(back_populates="hadiths")
    texts: Mapped[list["HadithText"]] = relationship(back_populates="hadith")


class HadithText(Base):
    """The text of one hadith in one language, verbatim from the source."""

    __tablename__ = "hadith_texts"
    __table_args__ = (
        UniqueConstraint("hadith_id", "language_code", name="hadith_language"),
        {"schema": SCHEMA_HADITH},
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    hadith_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA_HADITH}.hadiths.id")
    )
    language_code: Mapped[str] = mapped_column(String(8))  # "ar", "ur", "en"
    text: Mapped[str] = mapped_column(Text)
    urn: Mapped[int | None] = mapped_column(BigInteger)  # sunnah.com URN
    # How a text from a second source was attached: "number" | "text" | None.
    alignment: Mapped[str | None] = mapped_column(String(16))
    raw_artifact_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{SCHEMA_METADATA}.raw_artifacts.id")
    )

    hadith: Mapped[Hadith] = relationship(back_populates="texts")
