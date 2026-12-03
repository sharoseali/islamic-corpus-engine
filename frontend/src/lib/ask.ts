// Ask Elaaj client: posts a question and reads the server-sent event
// stream. Every event is a JSON object; see app/api/routers/ask.py.

import { API_BASE } from "./api";
import type { HadithGrade } from "./types";

export type EvidenceKind = "quran" | "hadith" | "tafsir";

export type Evidence = {
  n: number;
  kind: EvidenceKind;
  unit_key: string;
  citation: string;
  texts: Record<string, string>;
  ref: {
    verse_key?: string;
    verse_keys?: string[];
    chapter_id?: number | null;
    verse_number?: number;
    chapter_name_simple?: string;
    chapter_name_arabic?: string;
    translations?: Record<string, string>;
    collection?: string;
    collection_name?: string;
    hadith_number?: string;
    book_number?: number | null;
    chapter?: { number: number | null; title: string | null; title_arabic: string | null } | null;
    grades?: HadithGrade[] | null;
    sunnah_url?: string;
    edition?: string | null;
    language_code?: string;
    cited?: boolean;
  };
  score: number;
  match: string;
  snippet?: string | null;
};

export type AskEvent =
  | { type: "meta"; question: string; question_language: string; answer_language: string }
  | { type: "evidence"; items: Evidence[] }
  | { type: "status"; stage: "composing" | "queued" | "evidence_only" | "summary_withheld"; detail?: string; dropped?: number }
  | { type: "sentence"; text: string; cites: number[] }
  | { type: "not_found"; reason: "no_evidence" | "model_none" }
  | { type: "done"; decision: string; timings: Record<string, unknown>; dropped_sentences: number; id: number | null }
  | { type: "error"; message: string };

export async function askStream(
  question: string,
  lang: string,
  onEvent: (e: AskEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_BASE}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question, lang }),
    signal,
  });
  if (!res.ok || !res.body) {
    throw new Error(`ask failed: ${res.status}`);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const frame = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      for (const line of frame.split("\n")) {
        if (!line.startsWith("data:")) continue;
        try {
          onEvent(JSON.parse(line.slice(5).trim()) as AskEvent);
        } catch {
          // ignore malformed frames
        }
      }
    }
  }
}

export async function sendFeedback(id: number, vote: 1 | -1, note?: string): Promise<void> {
  await fetch(`${API_BASE}/ask/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id, vote, note }),
  }).catch(() => undefined);
}
