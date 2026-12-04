"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { SearchField } from "./search-field";
import { ElaajLoader } from "./elaaj-loader";
import { useI18n } from "./providers";
import { Container } from "./ui";
import { CopyButton } from "./copy-button";
import { GradeBadge } from "./grade-badge";
import { askStream, sendFeedback, type AskEvent, type Evidence } from "@/lib/ask";
import { gradesFor, hadithPlainText } from "@/lib/hadith";
import { collectionName, surahOf, verseAnchor } from "@/lib/localize";
import type { Locale } from "@/i18n/config";
import { ArrowForward, Check, ExternalLink } from "./icons";

type Stage = "idle" | "retrieving" | "composing" | "queued" | "done";
type Sentence = { text: string; cites: number[] };
type Outcome = "answered" | "not_found" | "model_none" | "evidence_only" | "summary_withheld" | "error" | null;

const stripHtml = (s: string) => s.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

export function AskView() {
  const { locale, dict } = useI18n();
  const t = dict.ask;
  const router = useRouter();
  const params = useSearchParams();
  const initialQ = params.get("q") ?? "";

  const [q, setQ] = useState(initialQ);
  const [asked, setAsked] = useState("");
  const [stage, setStage] = useState<Stage>("idle");
  const [evidence, setEvidence] = useState<Evidence[]>([]);
  const [sentences, setSentences] = useState<Sentence[]>([]);
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [logId, setLogId] = useState<number | null>(null);
  const [voted, setVoted] = useState<1 | -1 | null>(null);
  const [flash, setFlash] = useState<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const run = useCallback(
    async (question: string) => {
      const trimmed = question.trim();
      if (!trimmed) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;
      setAsked(trimmed);
      setStage("retrieving");
      setEvidence([]);
      setSentences([]);
      setOutcome(null);
      setLogId(null);
      setVoted(null);
      const cited = new Set<number>();
      try {
        await askStream(
          trimmed,
          locale,
          (e: AskEvent) => {
            if (controller.signal.aborted) return;
            switch (e.type) {
              case "evidence":
                setEvidence(e.items);
                break;
              case "status":
                if (e.stage === "evidence_only") setOutcome("evidence_only");
                else if (e.stage === "summary_withheld") setOutcome("summary_withheld");
                else setStage(e.stage === "queued" ? "queued" : "composing");
                break;
              case "sentence":
                e.cites.forEach((n) => cited.add(n));
                setSentences((prev) => [...prev, { text: e.text, cites: e.cites }]);
                break;
              case "not_found":
                setOutcome(e.reason === "no_evidence" ? "not_found" : "model_none");
                break;
              case "error":
                setOutcome("error");
                break;
              case "done":
                setLogId(e.id);
                setStage("done");
                setOutcome((prev) => prev ?? (e.decision === "answered" ? "answered" : prev));
                setEvidence((prev) => prev.map((ev) => ({ ...ev, ref: { ...ev.ref, cited: cited.has(ev.n) } })));
                break;
            }
          },
          controller.signal,
        );
      } catch (err) {
        if (!controller.signal.aborted) {
          setOutcome((prev) => prev ?? "error");
        }
      } finally {
        if (!controller.signal.aborted) setStage("done");
      }
    },
    [locale],
  );

  useEffect(() => {
    if (initialQ) run(initialQ);
    return () => abortRef.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQ]);

  const submit = (question?: string) => {
    const value = (question ?? q).trim();
    if (!value) return;
    setQ(value);
    router.replace(`/${locale}/ask?q=${encodeURIComponent(value)}`);
    run(value);
  };

  const jumpTo = (n: number) => {
    const el = document.getElementById(`ev-${n}`);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    setFlash(n);
    window.setTimeout(() => setFlash((cur) => (cur === n ? null : cur)), 1600);
  };

  const vote = async (v: 1 | -1) => {
    if (!logId || voted) return;
    setVoted(v);
    await sendFeedback(logId, v);
  };

  const isRtl = locale === "ur" || locale === "ar";
  const busy = stage === "retrieving" || stage === "composing" || stage === "queued";
  const showSummary = sentences.length > 0 || stage === "composing" || stage === "queued";
  const answerText = useMemo(() => sentences.map((s) => s.text.replace(/\[\d+\]/g, "")).join(" "), [sentences]);

  return (
    <Container narrow className="fade-in ask" style={{ paddingBottom: 72 }}>
      <div style={{ margin: "40px 0 22px" }}>
        <h1 style={{ fontSize: 30, fontWeight: 700, margin: 0, letterSpacing: isRtl ? 0 : "-0.02em" }}>{t.title}</h1>
        <p style={{ color: "var(--text-muted)", margin: "10px 0 0", fontSize: 15.5, lineHeight: isRtl ? 1.95 : 1.65, maxWidth: 680 }}>
          {t.subtitle}
        </p>
      </div>

      <SearchField value={q} onChange={setQ} onSubmit={() => submit()} variant="page" placeholder={t.placeholder} autoFocus={!initialQ} />

      {stage === "idle" && (
        <section className="ask-examples" aria-label={t.examples_title}>
          <div className="ask-examples__title">{t.examples_title}</div>
          <div className="ask-examples__chips">
            {t.examples.map((ex) => (
              <button key={ex} type="button" className="ask-chip" onClick={() => submit(ex)}>
                {ex}
              </button>
            ))}
          </div>
        </section>
      )}

      {stage !== "idle" && asked && (
        <p className="ask-asked" dir="auto">
          <span className="ask-asked__label">{dict.search.results_for}</span> “{asked}”
        </p>
      )}

      {busy && (
        <div className="ask-status" role="status">
          <ElaajLoader size="sm" label={stage === "retrieving" ? t.retrieving : stage === "queued" ? t.queued : t.composing} />
        </div>
      )}

      {outcome === "not_found" && (
        <section className="ask-panel ask-panel--empty">
          <h2 className="ask-panel__title">{t.not_found_title}</h2>
          <p className="ask-panel__body">{t.not_found_body}</p>
          <Link href={`/${locale}/search?q=${encodeURIComponent(asked)}`} className="ask-link">
            {t.open_search} <ArrowForward size={16} />
          </Link>
        </section>
      )}

      {showSummary && (
        <section className="ask-panel ask-panel--summary" aria-live="polite">
          <h2 className="ask-panel__title">{t.summary_title}</h2>
          <div className="ask-summary" dir="auto" lang={locale}>
            {sentences.map((s, i) => (
              <span key={i} className="ask-sentence">
                <SentenceWithMarkers text={s.text} onJump={jumpTo} />{" "}
              </span>
            ))}
            {stage === "composing" && <span className="ask-caret" aria-hidden />}
          </div>
          {stage === "done" && sentences.length > 0 && (
            <div className="ask-panel__foot">
              <span className="ask-note">{t.summary_note}</span>
              <span className="ask-panel__tools">
                <CopyButton text={answerText} reference={asked} font="plain" dir={isRtl ? "rtl" : "ltr"} title={dict.common.view} />
                {logId && (
                  <span className="ask-feedback">
                    {voted ? (
                      <span>{t.feedback_thanks}</span>
                    ) : (
                      <>
                        <span>{t.feedback_q}</span>
                        <button type="button" className="ask-chip ask-chip--small" onClick={() => vote(1)}>{t.feedback_yes}</button>
                        <button type="button" className="ask-chip ask-chip--small" onClick={() => vote(-1)}>{t.feedback_no}</button>
                      </>
                    )}
                  </span>
                )}
              </span>
            </div>
          )}
        </section>
      )}

      {outcome === "model_none" && evidence.length > 0 && (
        <section className="ask-panel ask-panel--muted">
          <p className="ask-panel__body" style={{ margin: 0 }}>{t.model_none_body}</p>
        </section>
      )}
      {(outcome === "evidence_only" || outcome === "error" || outcome === "summary_withheld") && evidence.length > 0 && (
        <section className="ask-panel ask-panel--muted">
          <p className="ask-panel__body" style={{ margin: 0 }}>
            {outcome === "error" ? t.error : outcome === "summary_withheld" ? t.summary_withheld : t.evidence_only_note}
          </p>
        </section>
      )}

      {evidence.length > 0 && (
        <section className="ask-evidence">
          <h2 className="ask-section-title">{t.evidence_title}</h2>
          <div className="ask-evidence__list">
            {evidence.map((ev) => (
              <EvidenceCard key={ev.unit_key} ev={ev} locale={locale as Locale} dict={dict} flash={flash === ev.n} />
            ))}
          </div>
        </section>
      )}

      {stage === "done" && (
        <p className="ask-disclaimer">{t.disclaimer}</p>
      )}
    </Container>
  );
}

function SentenceWithMarkers({ text, onJump }: { text: string; onJump: (n: number) => void }) {
  const parts = text.split(/(\[\d+\])/g);
  return (
    <>
      {parts.map((part, i) => {
        const m = /^\[(\d+)\]$/.exec(part);
        if (!m) return <span key={i}>{part}</span>;
        const n = Number(m[1]);
        return (
          <button key={i} type="button" className="ask-marker" onClick={() => onJump(n)} aria-label={`${n}`}>
            {n}
          </button>
        );
      })}
    </>
  );
}

function EvidenceCard({ ev, locale, dict, flash }: { ev: Evidence; locale: Locale; dict: ReturnType<typeof useI18n>["dict"]; flash: boolean }) {
  const t = dict.ask;
  const [showArabic, setShowArabic] = useState(locale === "ar" || locale === "ur");
  const readerLang = locale === "tr" ? "en" : locale;
  const cited = !!ev.ref.cited;

  let title = ev.citation;
  let href = "#";
  let kindLabel = dict.search.quran;
  if (ev.kind === "quran") {
    const vk = ev.ref.verse_key ?? "";
    const surah = locale === "en" || locale === "tr" ? ev.ref.chapter_name_simple : ev.ref.chapter_name_arabic;
    title = `${dict.search.quran} ${vk}${surah ? ` · ${surah}` : ""}`;
    href = `/${locale}/quran/${surahOf(vk)}#${verseAnchor(vk)}`;
  } else if (ev.kind === "hadith") {
    kindLabel = dict.search.hadith;
    title = `${collectionName(ev.ref.collection ?? "", locale)} ${ev.ref.hadith_number ?? ""}`;
    href = `/${locale}/hadith/${ev.ref.collection}/h/${encodeURIComponent(String(ev.ref.hadith_number ?? "").split(",")[0].replace(/\s+/g, ""))}`;
  } else {
    kindLabel = dict.search.tafsir;
    const vk = ev.ref.verse_key ?? "";
    const keys = ev.ref.verse_keys;
    const range = keys && keys.length > 1 ? `${keys[0]}-${keys[keys.length - 1].split(":")[1]}` : vk;
    title = `${dict.tafsir.title} ${range}`;
    href = `/${locale}/tafsir/${surahOf(vk)}?ayah=${vk.split(":")[1]}#${verseAnchor(vk)}`;
  }

  const grades = ev.kind === "hadith" ? gradesFor(ev.ref.grades, locale) : [];
  const chapter = ev.ref.chapter;
  const chapterTitle = chapter && (locale === "en" || locale === "tr" ? chapter.title ?? chapter.title_arabic : chapter.title_arabic ?? chapter.title);

  const arabic = ev.texts.ar;
  const reader = ev.kind === "quran" ? ev.texts[readerLang] : ev.kind === "hadith" ? ev.texts[readerLang] ?? ev.texts.en : null;
  const tafsirText = ev.kind === "tafsir" ? ev.snippet ?? stripHtml(Object.values(ev.texts)[0] ?? "") : null;
  const tafsirLang = ev.ref.language_code ?? "ar";

  return (
    <article id={`ev-${ev.n}`} className={`card ask-card${cited ? " is-cited" : ""}${flash ? " is-flash" : ""}`}>
      <header className="ask-card__head">
        <span className="ask-card__n" aria-hidden>{ev.n}</span>
        <span className={`badge badge--${ev.kind === "quran" ? "quran_verse" : ev.kind === "hadith" ? "hadith_text" : "tafsir_entry"}`}>{kindLabel}</span>
        <Link href={href} className="ask-card__cite">{title}</Link>
        {grades.slice(0, 1).map((g) => (
          <GradeBadge key={g.grade} grade={g.grade} gradedBy={g.graded_by} tone={g.tone} gradedByLabel={dict.hadith.graded_by} compact />
        ))}
        {cited && <span className="ask-card__cited"><Check size={14} /> {t.cited}</span>}
      </header>

      {chapterTitle && (
        <p className={`ask-card__chapter${/[؀-ۿ]/.test(chapterTitle) ? " font-arabic" : ""}`} dir="auto">
          {chapterTitle}
        </p>
      )}

      {ev.kind !== "tafsir" && arabic && (showArabic || !reader) && (
        <p className="ask-card__arabic font-arabic" dir="rtl" lang="ar">
          {ev.kind === "hadith" ? hadithPlainText(arabic) : arabic}
        </p>
      )}
      {reader && readerLang !== "ar" && (
        <p
          className={`ask-card__text${readerLang === "ur" ? " font-urdu" : ""}`}
          dir={readerLang === "ur" ? "rtl" : "ltr"}
          lang={readerLang}
          style={{ fontSize: readerLang === "ur" ? 19.5 : 15.5, lineHeight: readerLang === "ur" ? 2.1 : 1.75 }}
        >
          {ev.kind === "hadith" ? hadithPlainText(reader) : stripHtml(reader)}
        </p>
      )}
      {tafsirText && (
        <p
          className={`ask-card__text${tafsirLang === "ur" ? " font-urdu" : tafsirLang === "ar" ? " font-arabic" : ""}`}
          dir={tafsirLang === "ur" || tafsirLang === "ar" ? "rtl" : "ltr"}
          lang={tafsirLang}
          style={{ fontSize: tafsirLang === "en" ? 15.5 : 19, lineHeight: tafsirLang === "en" ? 1.75 : 2.05 }}
        >
          {stripHtml(tafsirText)}
        </p>
      )}

      <footer className="ask-card__foot">
        {ev.kind !== "tafsir" && arabic && reader && readerLang !== "ar" && (
          <button type="button" className="link-button" onClick={() => setShowArabic((v) => !v)}>
            {showArabic ? t.hide_arabic : t.show_arabic}
          </button>
        )}
        <Link href={href} className="ask-link">
          {ev.kind === "quran" ? t.open_ayah : ev.kind === "hadith" ? t.open_hadith : t.read_tafsir} <ArrowForward size={16} />
        </Link>
        {ev.kind === "hadith" && ev.ref.sunnah_url && (
          <a href={ev.ref.sunnah_url} target="_blank" rel="noopener noreferrer" className="ask-link ask-link--muted">
            sunnah.com <ExternalLink size={14} />
          </a>
        )}
        {ev.kind === "quran" && ev.ref.translations?.[readerLang] && (
          <span className="ask-card__source">{ev.ref.translations[readerLang]}</span>
        )}
      </footer>
    </article>
  );
}
