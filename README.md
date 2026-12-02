# Elaaj bi Dua · علاج بالدعاء

**Healing through supplication, grounded in authentic sources.**

Elaaj bi Dua is a non-commercial Islamic knowledge platform. Its long-term
purpose is to help scholars (ulama) and seekers find the remedies and duas
that the Quran and the Sunnah teach for the difficulties and illnesses people
face, drawn only from authenticated primary sources and always shown with a
full reference back to the origin.

That end goal depends on one foundation above all others: a corpus that is
authentic to the letter. Before any analysis, recommendation, or "cure"
feature can be trusted, the underlying text of the Quran, the Hadith, and the
Tafsir must be preserved exactly as transmitted, with verifiable provenance.
Building that trustworthy corpus is the first step, and it is the part that is
complete today.

## Authenticity principles

Every part of the system is held to four rules:

1. **Source fidelity.** Original text is stored exactly as published by the
   source. It is never edited, "corrected", or normalized in place.
2. **Complete provenance.** Every verse, hadith, and commentary records the
   source it came from, the exact bytes fetched, a SHA-256 checksum, and when
   it was imported. Any datum can be traced back to its origin.
3. **Deterministic imports.** Re-running an importer on the same source
   produces the same result. Changed upstream content is flagged for review,
   never applied silently.
4. **Separation of concerns.** Original corpus data, derived search data, and
   application data are kept apart. Search and display are rebuilt from the
   canonical text; they never become the source of truth.

## What is built so far

The authentic corpus and the platform to read and search it are in place.

**Corpus (stored verbatim, checksummed, with full provenance):**

- **The Quran**, all 114 surahs and 6,236 ayat in the Uthmani script, from the
  Quran Foundation API (quran.com), with English (Saheeh International), Urdu
  (Fatah Muhammad Jalandhari) and Turkish (Diyanet) translations aligned ayah
  by ayah.
- **Quranic morphology**: every one of the 77,432 words of the Quran with its
  root, lemma and stem (the Quranic Arabic Corpus, via QUL), aligned word by
  word to our text, plus 2,098 ayah themes in English.
- **The six canonical hadith collections (Sihah Sittah)**: Sahih al-Bukhari,
  Sahih Muslim, Sunan an-Nasa'i, Sunan Abi Dawud, Jami at-Tirmidhi and Sunan
  Ibn Majah, from the official sunnah.com API: Arabic with full chains of
  narration, English, the grading of every hadith as published (Al-Albani,
  Darussalam, or the Sahih status of the two Sahih collections), books
  (kutub) and chapter headings (abwab). Urdu translations come from a pinned
  public mirror and are attached to a hadith only after its Arabic text was
  matched against the official Arabic; every text records which source it
  came from and how it was matched.
- **Tafsir Ibn Kathir**, complete for all 6,236 ayat, in Arabic, Urdu, and
  English, from the Quranic Universal Library (QUL).

**Platform:**

- A PostgreSQL database with domain schemas (quran, hadith, tafsir, search,
  metadata) and a provenance chain on every record.
- A search engine over the whole corpus (88,009 passages) that combines
  three methods: ranked full-text search in Arabic, Urdu and English
  (diacritic-insensitive, aware of Uthmani spelling, with a spelling
  fallback for typos); meaning-based retrieval over 209,446 passage
  embeddings stored in PostgreSQL (pgvector); and a cross-encoder reranker
  that re-orders the best candidates. For the Quran, Arabic words are also
  found by root and dictionary form (صبر lists every form of ص ب ر, with the
  matching words marked). The models are open source and run locally;
  nothing a model produces is ever shown as content: models only choose and
  order passages that exist verbatim in the corpus.
- **Ask Elaaj**: a question in Urdu, English or Arabic is answered from the
  corpus alone. The passages that answer it are retrieved across all three
  languages, reranked, and shown verbatim with reference and grading; an
  open-source language model running on the server's CPU (llama.cpp) then
  writes a short summary in which every sentence cites one of those
  passages. Sentences without a valid citation, or with a quotation that is
  not found word for word in the cited passage, are dropped before display;
  when nothing in the corpus answers, Elaaj says so instead of answering.
- A JSON API (FastAPI) serving the corpus, search and Ask.
- A multilingual reading interface (Next.js) in English, Urdu, Arabic, and
  Turkish, with right-to-left support, light and dark themes tuned for long
  reading sessions, and scholarly typography.

## What you can do

Open the app and you can:

- **Read the Quran** surah by surah, with the Arabic ayah, the translation,
  and Tafsir Ibn Kathir shown together and switchable by language.
- **Study Hadith**, browsing Sahih al-Bukhari and Sahih Muslim from collection
  to book (kitab) to individual hadith, each with its Arabic chain of
  narration, translation, reference number, and an authenticity mark.
- **Read Tafsir Ibn Kathir** for any ayah in Arabic, Urdu, or English.
- **Search across everything** in one place, by words or by meaning. The
  search understands the language of your query: an Arabic-script query
  finds Arabic (and Urdu) content, and results carry a precise reference and
  link straight to the ayah, hadith, or tafsir passage they come from.
  Exact matches come first, then passages that match by meaning, each
  marked as such. The Quran tab lists every ayah containing the word, by
  root or word form, and English queries also surface matching ayah themes.
- **Type or speak the query.** An on-screen Urdu and Arabic keyboard, and
  voice input (the browser's speech engine where available, otherwise an
  offline Whisper model on the server).
- **Copy any passage** with one click. The copy keeps the original script and
  font and appends the source reference, so it can be pasted and shared with
  the citation intact.
- **Choose your language and theme.** The interface is available in English,
  Urdu, Arabic, and Turkish, and opens in Urdu by default. Turkish is a
  UI-only language: the interface is Turkish while the content is shown in
  Arabic, its original source language.

## Architecture

- **Database:** PostgreSQL 16 (run via Docker), with pgvector and pg_trgm.
- **Backend:** Python, SQLAlchemy, Alembic migrations, FastAPI.
- **Search models (open source, offline):** `intfloat/multilingual-e5-large`
  embeddings and the `BAAI/bge-reranker-v2-m3` reranker through ONNX
  Runtime, on the CPU or an NVIDIA GPU; `faster-whisper` for voice input.
- **Frontend:** Next.js (App Router) with TypeScript.
- **Importers:** deterministic pipelines that fetch from a source, checksum
  and archive the raw response, and load it with full provenance.
- **Deployment:** Docker images for the API and the frontend, a production
  compose stack behind Caddy (automatic HTTPS), and a release bundle that
  carries the database and the models to a server.

## Running the platform

See [docs/RUNNING.md](docs/RUNNING.md) for step-by-step instructions to start
the database, the API, and the web interface. For a server, the same three
parts run as Docker containers behind Caddy (automatic HTTPS), with the
database and models shipped as a release bundle:
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Roadmap

The corpus foundation is deliberately conservative and correct first. From
here the plan is to widen the sources and then deepen the analysis.

1. **Keep the six collections current.** A monthly refresh against the
   sunnah.com API that reports differences instead of overwriting (as
   sunnah.com asks), and a review of the few records the API cannot serve.
2. **Add further authenticated works** from recognized scholars, including
   additional tafsir and hadith collections, each held to the same provenance
   and fidelity rules.
3. **Deepen Ask Elaaj.** Grow the evaluation set with scholars' questions,
   add topic pages (illness, anxiety, debt, grief) built from the same
   verified retrieval, and measure every change against the evaluation
   before it ships.

## Sources and attribution

- Quran text, translations, and tafsir routing: Quran Foundation / quran.com.
- Tafsir Ibn Kathir (complete, three languages), the word-by-word
  morphology (Quranic Arabic Corpus) and the ayah themes: Quranic Universal
  Library (QUL) by Tarteel AI.
- Hadith texts, English translations, gradings, books and chapter headings
  of the six collections: sunnah.com (api.sunnah.com), used with attribution
  and cached in our database as sunnah.com recommends; the API key never
  leaves the import machine.
- Urdu hadith translations: fawazahmed0/hadith-api (pinned commit), attached
  only where the Arabic matches the official text.
- Ask Elaaj runs the open-source Qwen3 instruct model through llama.cpp on
  the server's CPU; the model writes only summaries, never source text.

All texts are presented with attribution and are stored unmodified. This
project is strictly non-commercial.
