"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import type { HadithDetail } from "@/lib/types";
import type { Dictionary } from "@/i18n/dictionaries";
import type { Locale } from "@/i18n/config";
import { api, hadithLangsFor } from "@/lib/api";
import { HadithCard } from "./hadith-card";
import { ChevronLeft, ChevronRight } from "./icons";

// One hadith at a time, in the collection's own order, turned like the
// pages of a book: side arrows on wide screens, a bar on phones, the
// keyboard's arrow keys and a swipe. Each turn fetches the neighbour the
// API already named (prev_number / next_number) and slides it in; the
// address bar follows so every hadith keeps its permalink.
export function HadithReader({
  initial,
  locale,
  collection,
  collectionName,
  dict,
  highlight,
}: {
  initial: HadithDetail;
  locale: Locale;
  collection: string;
  collectionName: string;
  dict: Dictionary;
  highlight?: string;
}) {
  const [hadith, setHadith] = useState<HadithDetail>(initial);
  const [enter, setEnter] = useState<"right" | "left" | null>(null);
  const [busy, setBusy] = useState(false);
  const cache = useRef(new Map<string, HadithDetail>([[initial.hadith_number, initial]]));
  const touchX = useRef<number | null>(null);
  const rtl = locale === "ar" || locale === "ur";
  const langs = hadithLangsFor(locale);

  const load = useCallback(
    async (number: string): Promise<HadithDetail | null> => {
      const hit = cache.current.get(number);
      if (hit) return hit;
      try {
        const h = await api.getHadith(collection, number, langs);
        cache.current.set(h.hadith_number, h);
        cache.current.set(number, h);
        return h;
      } catch {
        return null;
      }
    },
    [collection, langs],
  );

  const show = useCallback(
    (h: HadithDetail, dir: "next" | "prev" | null, push: boolean) => {
      setEnter(dir === null ? null : (dir === "next") !== rtl ? "right" : "left");
      setHadith(h);
      if (push) {
        const url = `/${locale}/hadith/${collection}/h/${encodeURIComponent(h.hadith_number)}`;
        window.history.pushState({ hadith: h.hadith_number }, "", url);
      }
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
    [collection, locale, rtl],
  );

  const go = useCallback(
    async (dir: "next" | "prev") => {
      const target = dir === "next" ? hadith.next_number : hadith.prev_number;
      if (!target || busy) return;
      setBusy(true);
      const h = await load(target);
      setBusy(false);
      if (h) show(h, dir, true);
    },
    [hadith, busy, load, show],
  );

  // Warm the neighbours so a turn is instant.
  useEffect(() => {
    const idle = window.setTimeout(() => {
      if (hadith.next_number) void load(hadith.next_number);
      if (hadith.prev_number) void load(hadith.prev_number);
    }, 300);
    return () => window.clearTimeout(idle);
  }, [hadith, load]);

  // Browser back and forward.
  useEffect(() => {
    const onPop = () => {
      const m = window.location.pathname.match(/\/h\/([^/?#]+)/);
      if (!m) return;
      const number = decodeURIComponent(m[1]);
      if (number === hadith.hadith_number) return;
      void load(number).then((h) => h && show(h, null, false));
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [hadith, load, show]);

  // Arrow keys (direction-aware: in RTL the next hadith is to the left).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      if (e.key === "ArrowRight") void go(rtl ? "prev" : "next");
      else if (e.key === "ArrowLeft") void go(rtl ? "next" : "prev");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, rtl]);

  const onTouchStart = (e: React.TouchEvent) => {
    touchX.current = e.touches[0].clientX;
  };
  const onTouchEnd = (e: React.TouchEvent) => {
    if (touchX.current == null) return;
    const dx = e.changedTouches[0].clientX - touchX.current;
    touchX.current = null;
    if (Math.abs(dx) < 70) return;
    // Swiping the card towards the start of the line turns to the next one.
    const toStart = rtl ? dx > 0 : dx < 0;
    void go(toStart ? "next" : "prev");
  };

  const hasPrev = !!hadith.prev_number;
  const hasNext = !!hadith.next_number;
  const PrevIcon = rtl ? ChevronRight : ChevronLeft;
  const NextIcon = rtl ? ChevronLeft : ChevronRight;
  const counter =
    hadith.position != null && hadith.total != null ? `${hadith.position.toLocaleString(locale)} / ${hadith.total.toLocaleString(locale)}` : null;

  return (
    <div className="hreader">
      <div className="hreader__crumbs">
        <Link href={`/${locale}/hadith`}>{dict.hadith.title}</Link>
        <span aria-hidden>·</span>
        <Link href={`/${locale}/hadith/${collection}`}>{collectionName}</Link>
        {hadith.book_number != null && (
          <>
            <span aria-hidden>·</span>
            <Link href={`/${locale}/hadith/${collection}/${encodeURIComponent(hadith.book_source_number ?? String(hadith.book_number))}`}>
              {dict.hadith.book} {hadith.book_source_number ?? hadith.book_number}
            </Link>
          </>
        )}
      </div>

      <div className="hreader__title">
        <h1>
          {collectionName} · {dict.hadith.number} {hadith.hadith_number}
        </h1>
        {counter && <span className="hreader__counter" dir="ltr">{counter}</span>}
      </div>

      <div className="hreader__stage" onTouchStart={onTouchStart} onTouchEnd={onTouchEnd}>
        <button
          type="button"
          className="hreader__arrow hreader__arrow--prev"
          onClick={() => void go("prev")}
          disabled={!hasPrev || busy}
          aria-label={dict.reader.previous}
          title={dict.reader.previous}
        >
          <PrevIcon size={26} />
        </button>

        <div
          key={hadith.id}
          className={`hreader__slide${enter ? ` is-enter-${enter}` : ""}${busy ? " is-busy" : ""}`}
        >
          <HadithCard
            reading
            hadith={hadith}
            collectionName={collectionName}
            collectionKey={collection}
            dict={dict}
            highlight={hadith.id === initial.id ? highlight : undefined}
          />
        </div>

        <button
          type="button"
          className="hreader__arrow hreader__arrow--next"
          onClick={() => void go("next")}
          disabled={!hasNext || busy}
          aria-label={dict.reader.next}
          title={dict.reader.next}
        >
          <NextIcon size={26} />
        </button>
      </div>

      <div className="hreader__bar">
        <button type="button" className="hreader__btn" onClick={() => void go("prev")} disabled={!hasPrev || busy}>
          <PrevIcon size={18} /> {dict.reader.previous}
        </button>
        <span className="hreader__hint">{dict.hadith.swipe_hint}</span>
        <button type="button" className="hreader__btn hreader__btn--primary" onClick={() => void go("next")} disabled={!hasNext || busy}>
          {dict.reader.next} <NextIcon size={18} />
        </button>
      </div>
    </div>
  );
}
