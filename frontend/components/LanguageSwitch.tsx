"use client";
import { useRouter } from "next/navigation";
import { LANG_COOKIE, LOCALES } from "@/lib/i18n";
import { useLocale } from "./LocaleProvider";

/** TR | EN (Türkçe | English in the phone menu). Remembers the choice in one cookie (named in the privacy notice); nothing else. */
const NAMES: Record<string, string> = { tr: "Türkçe", en: "English" };

export default function LanguageSwitch({ long = false }: { long?: boolean }) {
  const current = useLocale();
  const router = useRouter();
  return (
    <span className={`lang-switch ${long ? "long" : ""}`} role="group" aria-label="Language / Dil">
      {LOCALES.map((l) => (
        <button key={l} type="button" aria-pressed={l === current} className={l === current ? "lang on" : "lang"}
                onClick={() => {
                  document.cookie = `${LANG_COOKIE}=${l}; path=/; max-age=31536000; SameSite=Lax`;
                  router.refresh();
                }}>{long ? NAMES[l] : l.toUpperCase()}</button>
      ))}
    </span>
  );
}
