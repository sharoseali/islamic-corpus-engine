import type { GradeTone } from "@/lib/hadith";
import { Check } from "./icons";

const TONE_STYLE: Record<GradeTone, { bg: string; fg: string; border: string }> = {
  authentic: { bg: "var(--accent-soft)", fg: "var(--accent)", border: "var(--accent)" },
  good: { bg: "var(--gold-soft)", fg: "var(--gold)", border: "var(--gold)" },
  weak: { bg: "color-mix(in srgb, #9b3b2e 12%, transparent)", fg: "#9b3b2e", border: "#9b3b2e" },
  neutral: { bg: "transparent", fg: "var(--text-muted)", border: "var(--border-strong)" },
};

// A hadith grading as its source wrote it, coloured by what it means and
// attributed to the scholar or publisher who gave it.
export function GradeBadge({
  grade,
  gradedBy,
  tone,
  gradedByLabel,
  compact,
}: {
  grade: string;
  gradedBy?: string | null;
  tone: GradeTone;
  gradedByLabel?: string;
  compact?: boolean;
}) {
  const t = TONE_STYLE[tone];
  const rtl = /[؀-ۿ]/.test(grade);
  return (
    <span
      title={gradedBy ? `${gradedByLabel ?? "graded by"} ${gradedBy}` : undefined}
      dir={rtl ? "rtl" : "ltr"}
      style={{
        display: "inline-flex",
        alignItems: "baseline",
        gap: 6,
        fontSize: compact ? 11.5 : 12.5,
        fontWeight: 700,
        padding: compact ? "2px 9px" : "3px 11px",
        borderRadius: 999,
        background: t.bg,
        color: t.fg,
        border: `1px solid ${t.border}`,
        whiteSpace: "nowrap",
        lineHeight: 1.5,
      }}
    >
      {tone === "authentic" && <Check size={12} strokeWidth={2.5} />}
      <span className={rtl ? "font-arabic" : undefined} style={rtl ? { fontSize: compact ? 13 : 14.5 } : undefined}>
        {grade}
      </span>
      {gradedBy && !compact && (
        <span style={{ fontWeight: 500, opacity: 0.8, fontSize: 11.5 }}>· {gradedBy}</span>
      )}
    </span>
  );
}
