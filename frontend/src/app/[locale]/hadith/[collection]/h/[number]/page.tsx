import { notFound } from "next/navigation";
import { isLocale, type Locale } from "@/i18n/config";
import { getDictionary } from "@/i18n/dictionaries";
import { api, hadithLangsFor } from "@/lib/api";
import { collectionName } from "@/lib/localize";
import { Container } from "@/components/ui";
import { HadithReader } from "@/components/hadith-reader";

export default async function HadithPermalink({
  params,
  searchParams,
}: {
  params: Promise<{ locale: string; collection: string; number: string }>;
  searchParams: Promise<{ hl?: string }>;
}) {
  const { locale, collection, number } = await params;
  const { hl } = await searchParams;
  if (!isLocale(locale)) notFound();

  const hadith = await api
    .getHadith(collection, number, hadithLangsFor(locale))
    .catch(() => null);
  if (!hadith) notFound();

  const dict = getDictionary(locale);
  const collName = collectionName(collection, locale as Locale);

  return (
    <Container className="fade-in hreader-page" style={{ maxWidth: 1120, paddingBottom: 40 }}>
      <HadithReader
        initial={hadith}
        locale={locale as Locale}
        collection={collection}
        collectionName={collName}
        dict={dict}
        highlight={hl || undefined}
      />
    </Container>
  );
}
