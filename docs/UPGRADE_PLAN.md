# Elaaj 2.0 upgrade plan

Date: 2026-12-02. Status: phases 1 to 3 built, measurements and deployment
pending. This document is the engineering plan for the next release; it is
updated as phases complete.

## Goals

1. Complete the six canonical hadith collections (Sihah Sittah) from the
   official sunnah.com API, with per-hadith gradings, chapter headings and
   Urdu for every collection.
2. "Ask Elaaj": a question in Urdu, English or Arabic answered only from the
   stored corpus, every statement tied to a verbatim passage with its
   reference and grading, and an honest "not found in our corpus" when the
   knowledge is not there.
3. Open-source only, running on the production server as it is (4 vCPU AMD
   EPYC Zen 4 with AVX-512, 15 GB RAM, no GPU). No paid APIs.
4. Retrieval quality that is measured, not assumed: an evaluation set and a
   score that must hold before every deployment.
5. A product-grade experience on every surface: fast first paint, streaming
   answers, clear trust signals, three scripts, RTL, dark theme, phones.

## Principles that do not change

- Source fidelity: original texts are never altered; the model never writes
  Quran or hadith text, the database does.
- Complete provenance: every passage shown resolves to raw artifact, import
  run and source.
- Deterministic imports; write-once archives with checksums.
- The language model is a reader and a writer of short summaries, never a
  source. Anything it writes that cannot be tied to a stored passage is
  dropped before the user sees it.

## Phase 1: official hadith data (sunnah.com)

Source of record for Arabic, English, gradings, books and chapter headings:
api.sunnah.com (key in `.env` on the import machine only; never in the
repository, images or the browser). Urdu: fawazahmed0/hadith-api mirror
(pinned commit), attached to the official rows only where the Arabic text of
the two sources matches.

Schema (migrations `e2a7c1d4f8b9`, `f4c9d2e7a1b3`, `c7e2a9b4d6f1`, `a9d3e5f7c1b2`):

- `hadith.chapters` (collection, book, source chapter id, number, Arabic and
  English headings).
- `hadith.hadiths.chapter_id`; `hadith.hadith_texts.urn` (sunnah.com URN),
  `hadith.hadith_texts.alignment` (how an Urdu text was attached: `number`
  when the numbering coincides and the Arabic matched, `null` for official
  texts).
- `hadith.hadiths.grades`: list of `{graded_by, grade, lang}` verbatim.
- `hadith.hadiths.hadith_number` widened: sunnah.com groups entries such as
  "958, 959, 960, 961"; `hadith.books.source_number` keeps the source's
  book identifier ("35b", "introduction") for URLs.
- `metadata.ask_log`: every Ask question with decision, timings, feedback.

Findings while importing (2026-12-02): the API caps pages at 100 and
throttles below its stated 5 requests per second (0.34 s spacing works);
it returns HTTP 200 with an error document for a few records (Bukhari
book 89 record 1, book 96 records 1 to 5), which the importer now detects,
walks around one record per page, and counts as unavailable rather than
guessing from another source.

Importer `app/pipelines/hadith/sunnah_importer.py`:

- Rate limited client (5 requests per second, 5,000 per day) with retries;
  every response archived under `corpus/original/hadith/sunnah/`.
- Walks collection, books, hadith pages; loads books, chapters, hadith rows,
  Arabic and English texts, gradings.
- Urdu alignment from the mirror by hadith number, verified by normalised
  Arabic similarity; unmatched Urdu is counted and reported, never guessed.
- Cross-check report for Bukhari and Muslim (already held from the mirror):
  Arabic and English differences listed in the run manifest.
- Replaces the mirror-sourced Bukhari and Muslim rows with official rows in
  one transaction; the mirror remains the Urdu source.
- `--refresh` mode for the monthly check sunnah.com asks for: re-fetch,
  diff, report, no silent overwrite.

Then: `search_indexer` adds the chapter heading to the keyword index of each
hadith (weight A, not displayed), re-index, re-embed the new texts.

## Phase 2: Ask Elaaj (grounded answers, open source, CPU)

Runtime: `llama.cpp` server as its own container (`llm` service), model
Qwen3-4B-Instruct-2507 Q4_K_M (2.5 GB, Apache 2.0) served over an
OpenAI-compatible HTTP API. Candidate alternative evaluated on the same
questions: Gemma 3 4B. The model file ships in the release bundle like the
other models; nothing is downloaded on the server.

Pipeline (`app/services/ask.py`, `POST /api/v1/ask`, server-sent events):

1. Understand: script and language detection, normalisation, spelling
   stage (existing), key terms.
2. Retrieve: hybrid search over all three content languages at once, hits
   grouped by canonical unit (ayah, hadith, tafsir passage) so a match in
   any language surfaces the unit with all its texts; chapter headings
   searched; reranker (int8, CPU) over the top 16.
3. Gate: if the best reranked score is below the floor, answer "not found"
   from a fixed template in the user's language. No model call.
4. Evidence first: the verbatim passages stream to the browser immediately
   with reference, grading, source and links.
5. Compose: the model receives the numbered passages in the user's
   language and must write a short answer (three to six sentences) where
   every sentence ends with a citation marker `[n]`. It is told it may not
   quote Arabic and may not add knowledge. Output is streamed sentence by
   sentence; a sentence without a valid marker is dropped; a reply of
   `RELEVANT: none` produces the "not found" template.
6. Record: question, language, retrieved ids, gate decision, latency and
   the user's thumbs feedback in `app.ask_log` for quality work.

Quality loop: `tests/ask_eval.yaml` holds questions in ur, en and ar with
the references a scholar expects; `scripts/ask_eval.py` reports recall@5,
recall@10 and gate accuracy. The numbers are recorded in this document per
release and must not regress before a deployment.

Latency budget on the server (measured locally with 4 threads first):
retrieval 0.3 s, reranker 2 to 3 s, first model token under 10 s, full
answer under 40 s. Evidence is on screen within a second; the summary
streams after.

## Phase 3: frontend

- `/[locale]/ask`: question field (keyboard and voice reuse), streaming
  evidence cards, streaming summary with clickable citations, explicit
  "not found" state, example questions, feedback, copy and share.
- Home: Ask becomes the primary call to action; search stays one tap away.
- Gradings on every hadith card and result (grader named), six collections
  in the browser with localised names, sunnah.com link per hadith.
- Performance: no layout shift, skeletons, fonts preloaded, API responses
  cached where content is static.

## Phase 4: deployment

- `docker-compose.prod.yml`: `llm` service (CPU threads 3, context 8k,
  model mounted read-only from `corpus/cache/models/llm`), API talks to it
  over the compose network.
- Release bundle includes the GGUF; `release_restore.sh` unchanged.
- `.env` additions: `LLM_BASE_URL`, `LLM_MODEL`, `ASK_RERANK_CANDIDATES`,
  `ASK_MIN_SCORE`.
- Memory plan (15 GB): PostgreSQL 2 GB buffers, API about 2 GB (e5 model
  and reranker), llama.cpp about 3.5 GB, web 0.3 GB; the other sites on the
  server keep what they use today.
- Server hardening (separate command list): SSH keys only, fail2ban,
  firewall review, HSTS.

## Measurements (2026-12-03, development PC, 4 CPU threads, int8 reranker)

Data after the import (`metadata.import_runs` 23 to 27 and 14):

| Collection | Hadith | Chapters | Urdu attached | Note |
|---|---|---|---|---|
| Sahih al-Bukhari | 7,271 | 3,871 | 6,966 | 6 records unavailable from the API |
| Sahih Muslim | 7,459 | 1,352 | 7,276 | |
| Sunan an-Nasa'i | 5,768 | 2,529 | 3,868 | mirror Urdu incomplete (1,811 empty) |
| Sunan Abi Dawud | 5,276 | 1,884 | 5,270 | |
| Jami at-Tirmidhi | 4,052 | 2,245 | 3,869 | |
| Sunan Ibn Majah | 4,345 | 1,536 | 4,327 | |

Search index 143,568 documents, 267,760 embedded passages.

Retrieval and gating (`scripts/ask_eval.py`, 31 answerable and 5
unanswerable questions in ur, en, ar; reranking in the question's language,
floor -2.5 with a 4.5 margin):

| Measure | Result |
|---|---|
| expected passage among the evidence | 27 to 29 of 31 (varies with CPU load on the reranker) |
| expected passage in the top 3 | 23 to 26 of 31 |
| answerable questions wrongly gated | 0 |
| unanswerable questions gated | 5 of 5 |
| retrieval + reranking, median | 3.5 s at 4 threads (20 candidates); 7.5 s with 32 |

Model stage (Qwen3-4B-Instruct-2507 Q4_K_M, 4 threads, 3 passages of
500 characters in English, answer in the reader's language):

| Measure | Result |
|---|---|
| answered | 24 of 31 |
| model said "none" although evidence was shown | 7 of 31 (conservative) |
| sentences dropped by the citation and quotation checks | 12 (10 for quotations not found verbatim) |
| first token, median | 9.8 s |
| full answer, median | 26 s (English about 20 s, Urdu 35 to 50 s) |

Judgement: English summaries are faithful and useful; Urdu and Arabic
summaries are grammatically weak and sometimes garbled even when
grounded. The evidence panel carries the product; the summary is labelled
and verified.

Gemma 3 4B (Q4_K_M, same questions, same machine): noticeably more fluent
and complete Urdu (three to four grounded sentences where Qwen gave one),
one invented Arabic quotation (caught and dropped by the quotation check),
occasional stray Devanagari glyphs, and about twice the generation time
on this CPU (50 to 90 s per answer). Both files are in
`corpus/cache/models/llm`; `LLM_FILE` selects one. Default stays
Qwen3-4B-Instruct-2507 for speed and format discipline; decide after
timing both on the server (`scripts/ask_eval.py --model`). Gemma is
released under the Gemma Terms of Use, Qwen3 under Apache 2.0.

## Order of work and checkpoints

1. Migration, importer, import of the six collections locally, index and
   embeddings rebuilt. Checkpoint: counts and cross-check report.
2. llm container locally, Ask service, endpoint, eval set, first scores.
   Checkpoint: eval numbers, latency with 4 threads.
3. Frontend Ask page and grading display. Checkpoint: production build,
   screenshots in four languages.
4. Compose, bundle, docs. Checkpoint: full stack from the bundle on a
   clean directory. Then the commands for pushing and deploying.
