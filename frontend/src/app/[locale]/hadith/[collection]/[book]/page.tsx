import Link from "next/link";
import { notFound } from "next/navigation";
import { isLocale } from "@/i18n/config";
import { getDictionary } from "@/i18n/dictionaries";
import { api, hadithLangsFor } from "@/lib/api";
import { bookName, collectionName } from "@/lib/localize";
import { Container } from "@/components/ui";
import { HadithCard } from "@/components/hadith-card";
import { ArrowBack } from "@/components/icons";

export default async function HadithListPage({
  params,
}: {
  params: Promise<{ locale: string; collection: string; book: string }>;
}) {
  const { locale, collection, book } = await params;
  if (!isLocale(locale)) notFound();
  const dict = getDictionary(locale);
  const bookId = decodeURIComponent(book);

  const [books, hadiths] = await Promise.all([
    api.listBooks(collection).catch(() => []),
    api.listHadiths(collection, bookId, hadithLangsFor(locale)).catch(() => null),
  ]);
  if (!hadiths) notFound();

  const bookMeta =
    books.find((b) => b.source_number === bookId) ?? books.find((b) => String(b.number) === bookId);
  const collName = collectionName(collection, locale);
  const displayBookName = bookMeta
    ? bookName(bookMeta, locale)
    : `${dict.hadith.book} ${bookId}`;
  const isArabicScript = locale === "ar" || locale === "ur";

  return (
    <Container className="fade-in" style={{ maxWidth: 1080, paddingBottom: 60 }}>
      <div style={{ marginTop: 28 }}>
        <Link
          href={`/${locale}/hadith/${collection}`}
          style={{ color: "var(--text-muted)", fontSize: 14 }}
        >
          <ArrowBack size={15} /> {collName}
        </Link>
      </div>
      <div style={{ margin: "12px 0 24px" }}>
        <h1
          className={isArabicScript ? "font-arabic" : ""}
          style={{ fontSize: 26, fontWeight: 700, margin: 0 }}
        >
          {displayBookName}
        </h1>
        {locale === "en" && bookMeta?.name_arabic && (
          <p dir="rtl" className="font-arabic" style={{ margin: "4px 0 0", fontSize: 22, color: "var(--text-muted)" }}>
            {bookMeta.name_arabic}
          </p>
        )}
        <p style={{ color: "var(--text-faint)", fontSize: 13.5, margin: "6px 0 0" }}>
          {collName} · {hadiths.length} {dict.hadith.hadiths}
        </p>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {hadiths.map((h) => (
          <HadithCard
            key={h.id}
            hadith={h}
            collectionName={collName}
            collectionKey={collection}
            dict={dict}
          />
        ))}
      </div>
    </Container>
  );
}
