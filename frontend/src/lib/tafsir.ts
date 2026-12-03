// Display formatting for Tafsir Ibn Kathir entries. The source distributes
// each entry as plain text: paragraphs separated by blank lines, quoted
// ayat on their own lines, section headings on their own line (English)
// or marked with trailing ٭٭ (Urdu), and editorial notes in [[...]]. The
// stored text is never altered; this only decides how each block is shown.

const esc = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

const TASHKEEL = /[ً-ْٰۖ-ۭ]/g;
const ARABIC_LETTER = /[ؠ-يٱ-ۓ]/g;
const LATIN = /[A-Za-z]/;

// A block is a quoted ayah or Arabic phrase (not translation prose) when it
// has no Latin letters and is heavily vocalised: Quranic and hadith
// quotations carry a vowel mark on most letters, while Urdu and plain
// Arabic prose carry almost none.
function isArabicQuote(block: string, lang: string): boolean {
  // The Arabic edition is vocalised throughout; its quotations are marked
  // inline with ornate brackets instead.
  if (lang === "ar" || LATIN.test(block)) return false;
  const letters = (block.match(ARABIC_LETTER) || []).length;
  const marks = (block.match(TASHKEEL) || []).length;
  return letters >= 3 && marks / letters > 0.25;
}

function isHeading(block: string, lang: string): boolean {
  if (lang === "ur") return /٭\s*$/.test(block);
  if (lang !== "en") return false;
  if (block.length > 110 || LATIN.test(block) === false) return false;
  if (/^[(\d"“]/.test(block)) return false;
  if (/[.?!:;,"”)\]]$/.test(block)) return false;
  return block.split(/\s+/).length <= 14;
}

// Editorial notes "[[...]]" become muted brackets; Quranic quotations in
// ornate brackets ﴿...﴾ inside running Arabic text are set a little larger.
function inline(html: string): string {
  return html
    .replace(/\[\[([^\]]*)\]\]/g, '<span class="tafsir-note">[$1]</span>')
    .replace(/(﴿[^﴾]*﴾)/g, '<span class="tafsir-ayah-inline">$1</span>');
}

export function tafsirHtml(text: string, lang: string): string {
  if (/<\s*(p|br|h\d)\b/i.test(text)) return text; // already marked up
  const blocks = text
    .split(/\n\s*\n/)
    .map((b) => b.replace(/\s*\n\s*/g, " ").trim())
    .filter(Boolean);
  return blocks
    .map((block, i) => {
      // Section ornament ("٭ ٭") and the Urdu edition's page references.
      if (/^[\s٭*]+$/.test(block)) return '<p class="tafsir-sep" aria-hidden="true">٭ ٭ ٭</p>';
      if (/^صفحہ نمبر\s*\d+$/.test(block)) return `<p class="tafsir-pageref">${esc(block)}</p>`;
      if (isArabicQuote(block, lang)) {
        return `<p class="tafsir-quote" dir="rtl" lang="ar">${esc(block)}</p>`;
      }
      if (isHeading(block, lang)) {
        const label = lang === "ur" ? block.replace(/[\s٭]+$/, "") : block;
        return `<h3 class="tafsir-heading">${esc(label)}</h3>`;
      }
      let body = esc(block);
      if (lang === "en") body = body.replace(/\((\d+)\)(?=[A-Za-z“"])/g, "($1) ");
      // The opening block of an English entry is the translation of the
      // ayat being explained, marked with their numbers.
      const lead = i === 0 && lang === "en" && /\(\d+\)/.test(block);
      return `<p${lead ? ' class="tafsir-lead"' : ""}>${inline(body)}</p>`;
    })
    .join("\n");
}
