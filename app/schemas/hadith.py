"""Hadith API response schemas."""

from pydantic import BaseModel


class HadithCollectionOut(BaseModel):
    id: int
    key: str
    name: str
    name_arabic: str | None
    hadith_count: int
    book_count: int


class HadithBookOut(BaseModel):
    id: int
    number: int
    source_number: str  # verbatim source identifier, used in URLs
    name: str | None
    name_arabic: str | None
    name_urdu: str | None
    hadith_count: int


class HadithChapterOut(BaseModel):
    number: int | None
    title: str | None
    title_arabic: str | None


class HadithTextOut(BaseModel):
    language_code: str
    text: str
    # sunnah.com URN of this text (official texts), None for mirror texts.
    urn: int | None = None
    # "number" | "text" when the text was attached from a second source
    # (Urdu from the mirror), None for texts of the source of record.
    alignment: str | None = None


class HadithListItemOut(BaseModel):
    id: int
    hadith_number: str
    arabic_number: str | None
    book_number: int | None
    book_source_number: str | None = None
    book_name: str | None
    grades: list | None
    chapter: HadithChapterOut | None = None
    # Canonical reference page on sunnah.com, e.g. https://sunnah.com/muslim:8a
    sunnah_url: str | None = None
    texts: list[HadithTextOut] = []


class HadithDetailOut(HadithListItemOut):
    collection_key: str
    collection_name: str
    # Reading order inside the collection, for previous/next navigation.
    position: int | None = None
    total: int | None = None
    prev_number: str | None = None
    next_number: str | None = None
