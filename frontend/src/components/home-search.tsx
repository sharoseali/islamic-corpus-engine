"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useI18n } from "./providers";
import { SearchField } from "./search-field";

type Mode = "ask" | "search";

// The hero field: a question for Ask Elaaj by default, or a word search
// over the texts. Both keep the same keyboard and voice tools.
export function HomeSearch() {
  const { locale, dict } = useI18n();
  const router = useRouter();
  const [q, setQ] = useState("");
  const [mode, setMode] = useState<Mode>("ask");

  const submit = () => {
    const value = q.trim();
    if (!value) return;
    router.push(`/${locale}/${mode === "ask" ? "ask" : "search"}?q=${encodeURIComponent(value)}`);
  };

  return (
    <div className="home-search">
      <div className="seg" role="tablist" aria-label={dict.ask.mode_ask}>
        <button type="button" role="tab" aria-selected={mode === "ask"} className={`seg__item${mode === "ask" ? " is-active" : ""}`} onClick={() => setMode("ask")}>
          {dict.ask.mode_ask}
        </button>
        <button type="button" role="tab" aria-selected={mode === "search"} className={`seg__item${mode === "search" ? " is-active" : ""}`} onClick={() => setMode("search")}>
          {dict.ask.mode_search}
        </button>
      </div>
      <SearchField
        value={q}
        onChange={setQ}
        onSubmit={submit}
        variant="hero"
        placeholder={mode === "ask" ? dict.ask.placeholder : dict.search.placeholder}
      />
    </div>
  );
}
