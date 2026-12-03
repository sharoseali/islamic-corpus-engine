import type { Locale } from "@/i18n/config";
import type { HadithGrade } from "./types";

// sunnah.com bodies are light HTML (<p>, <b>, line breaks). The database
// keeps them exactly as served; this turns them into readable paragraphs
// for display without ever changing what is stored. Raw line breaks inside
// the HTML are hard-wrapped source lines (HTML renders them as spaces), so
// only <br> and closing block tags start a new line. A translator's
// footnote ("*That means a wicked snake.") keeps its own line.
export function hadithPlainText(html: string): string {
  return html
    .replace(/\s*\r?\n\s*(?=\*)/g, "<br>")
    .replace(/\r?\n/g, " ")
    .replace(/<\s*br\s*\/?>/gi, "\n")
    .replace(/<\/\s*(p|div|li|h\d)\s*>/gi, "\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&apos;/g, "'")
    .replace(/‏/g, "")
    .split("\n")
    .map((line) => line.replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join("\n");
}

export type GradeTone = "authentic" | "good" | "weak" | "neutral";

// Classify a grading text (English or Arabic) for colouring only; the label
// shown is always the source's own wording.
export function gradeTone(grade: string): GradeTone {
  const g = grade.toLowerCase();
  if (/da'?if|daif|ضعيف|munkar|منكر|mawdu|موضوع|batil|باطل|shadh|شاذ|very weak/.test(g)) return "weak";
  if (/hasan|حسن/.test(g) && !/sahih|صحيح/.test(g)) return "good";
  if (/sahih|صحيح|hasan sahih|حسن صحيح/.test(g)) return "authentic";
  return "neutral";
}

// Normalise the stored gradings (verbatim list from the source) into
// display entries, preferring the grading written in the reader's script.
export function gradesFor(
  grades: unknown,
  locale: Locale,
): { grade: string; graded_by: string | null; tone: GradeTone }[] {
  if (!Array.isArray(grades) || grades.length === 0) return [];
  const list = grades
    .map((g) => {
      if (typeof g === "string") return { grade: g, graded_by: null, lang: undefined } as HadithGrade;
      const o = g as { grade?: string; name?: string; graded_by?: string | null; lang?: string };
      const grade = o.grade ?? o.name;
      return grade ? ({ grade, graded_by: o.graded_by ?? null, lang: o.lang } as HadithGrade) : null;
    })
    .filter((g): g is HadithGrade => !!g);
  const wantLang = locale === "ar" || locale === "ur" ? "ar" : "en";
  const preferred = list.filter((g) => g.lang === wantLang);
  const chosen = preferred.length ? preferred : list.filter((g) => g.lang === "en").length ? list.filter((g) => g.lang === "en") : list;
  const seen = new Set<string>();
  return chosen
    .filter((g) => {
      const k = `${g.grade}|${g.graded_by ?? ""}`;
      if (seen.has(k)) return false;
      seen.add(k);
      return true;
    })
    .map((g) => ({ grade: g.grade, graded_by: g.graded_by ?? null, tone: gradeTone(g.grade) }));
}
