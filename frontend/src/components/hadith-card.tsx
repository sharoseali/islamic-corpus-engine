"use client";

import { useState } from "react";
import type { HadithListItem } from "@/lib/types";
import type { Dictionary } from "@/i18n/dictionaries";
import type { Locale } from "@/i18n/config";
import { CopyButton } from "./copy-button";
import { GradeBadge } from "./grade-badge";
import { highlightLang, highlightText } from "@/lib/highlight";
import { gradesFor, hadithPlainText } from "@/lib/hadith";
import { useI18n } from "./providers";
import { ExternalLink } from "./icons";

const LANG_LABEL: Record<string, string> = { ar: "العربية", ur: "اردو", en: "English" };

export function HadithCard({
  hadith,
  collectionName,
  collectionKey,
  dict,
  highlight,
}: {
  hadith: HadithListItem;
  collectionName: string;
  collectionKey: string;
  dict: Dictionary;
  // Query to highlight (set when arriving from a search result).
  highlight?: string;
}) {
  const { locale } = useI18n();
  const grades = gradesFor(hadith.grades, locale as Locale);
  const chapter = hadith.chapter;
  const chapterTitle =
    chapter && (locale === "en" || locale === "tr" ? chapter.title ?? chapter.title_arabic : chapter.title_arabic ?? chapter.title);
  const chapterRtl = !!chapterTitle && /[؀-ۿ]/.test(chapterTitle);
  const hasMirrorUrdu = hadith.texts.some((t) => t.language_code === "ur" && t.alignment);
  const hasOfficial = hadith.texts.some((t) => t.urn != null);
  const [showArabic, setShowArabic] = useState(true);

  return (
    <div className="card hadith-card" style={{ padding: "22px 24px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12, flexWrap: "wrap" }}>
        <span
          style={{
            fontSize: 13,
            fontWeight: 700,
            color: "var(--accent)",
            background: "var(--accent-soft)",
            borderRadius: 999,
            padding: "3px 12px",
          }}
        >
          {collectionName} {hadith.hadith_number}
        </span>
        {hadith.arabic_number && (
          <span style={{ fontSize: 12, color: "var(--text-faint)" }}>({hadith.arabic_number})</span>
        )}
        {grades.map((g, i) => (
          <GradeBadge key={i} grade={g.grade} gradedBy={g.graded_by} tone={g.tone} gradedByLabel={dict.hadith.graded_by} />
        ))}
        {grades.length === 0 && (
          <span style={{ fontSize: 12, color: "var(--text-faint)" }}>{dict.hadith.grade_unavailable}</span>
        )}
        <span style={{ marginInlineStart: "auto", display: "flex", gap: 6, alignItems: "center" }}>
          <CopyButton
            text={hadith.texts.map((t) => hadithPlainText(t.text)).join("\n\n")}
            reference={`${collectionName} ${hadith.hadith_number}`}
            font="arabic"
            dir="rtl"
            title={dict.common.view}
          />
        </span>
      </div>

      {chapterTitle && (
        <p
          dir={chapterRtl ? "rtl" : "ltr"}
          className={chapterRtl ? "font-arabic" : undefined}
          style={{
            margin: "0 0 16px",
            fontSize: chapterRtl ? 17 : 13.5,
            lineHeight: 1.8,
            color: "var(--text-muted)",
          }}
        >
          {!/^\s*باب/.test(chapterTitle) && (
            <span style={{ fontSize: 11.5, fontWeight: 700, letterSpacing: "0.04em", textTransform: "uppercase", color: "var(--text-faint)", marginInlineEnd: 8, fontFamily: "var(--font-sans)" }}>
              {dict.hadith.chapter}
            </span>
          )}
          {chapterTitle}
        </p>
      )}

      {hadith.texts.map((t) => {
        if (t.language_code === "ar" && !showArabic && hadith.texts.length > 1) return null;
        const rtl = t.language_code === "ar" || t.language_code === "ur";
        const hlLang = highlight ? highlightLang(highlight, t.language_code) : null;
        const plain = hadithPlainText(t.text);
        return (
          <div key={t.language_code} style={{ marginBottom: 16 }}>
            <div
              style={{
                fontSize: 11.5,
                fontWeight: 700,
                letterSpacing: "0.04em",
                textTransform: "uppercase",
                color: "var(--text-faint)",
                marginBottom: 6,
              }}
            >
              {LANG_LABEL[t.language_code] ?? t.language_code}
            </div>
            <p
              dir={rtl ? "rtl" : "ltr"}
              lang={t.language_code}
              className={`hadith-text ${t.language_code === "ar" ? "font-arabic" : t.language_code === "ur" ? "font-urdu" : ""}`}
              style={{
                margin: 0,
                whiteSpace: "pre-line",
                fontSize: t.language_code === "ar" ? 21 : t.language_code === "ur" ? 20 : 15.5,
                lineHeight: t.language_code === "ar" ? 2.1 : t.language_code === "ur" ? 2.1 : 1.75,
                color: "var(--text)",
              }}
            >
              {hlLang ? highlightText(plain, highlight!, hlLang) : plain}
            </p>
          </div>
        );
      })}

      <div
        style={{
          borderTop: "1px solid var(--border)",
          paddingTop: 12,
          marginTop: 4,
          display: "flex",
          gap: 14,
          flexWrap: "wrap",
          alignItems: "center",
          fontSize: 12,
          color: "var(--text-faint)",
        }}
      >
        <span>{dict.hadith.isnad_note}</span>
        {hasOfficial && <span>{dict.hadith.official_source_note}</span>}
        {hasMirrorUrdu && <span>{dict.hadith.urdu_source_note}</span>}
        <span style={{ marginInlineStart: "auto", display: "inline-flex", gap: 12 }}>
          {hadith.texts.length > 1 && hadith.texts.some((t) => t.language_code === "ar") && (
            <button type="button" className="link-button" onClick={() => setShowArabic((v) => !v)}>
              {showArabic ? dict.ask.hide_arabic : dict.ask.show_arabic}
            </button>
          )}
          {hadith.sunnah_url && (
            <a href={hadith.sunnah_url} target="_blank" rel="noopener noreferrer" style={{ color: "var(--accent)", fontWeight: 600 }}>
              {dict.hadith.view_on_sunnah} <ExternalLink size={14} />
            </a>
          )}
        </span>
      </div>
    </div>
  );
}
