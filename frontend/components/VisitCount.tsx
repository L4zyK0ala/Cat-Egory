"use client";
import { usePathname } from "next/navigation";
import { useEffect } from "react";

const OPEN_FOR = 2000;  // ms in front of the reader: fewer and nobody has read anything

/** Counts a page a person opened, as a daily total (the privacy page says how). Crawlers that run no scripts never get
 *  here, and a browser that asks not to be tracked is left alone. Sets no cookie and stores nothing. */
export default function VisitCount() {
  const path = usePathname();
  useEffect(() => {
    const asksNot = (navigator as Navigator & { globalPrivacyControl?: boolean }).globalPrivacyControl || navigator.doNotTrack === "1";
    if (asksNot || navigator.webdriver) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const stop = () => { clearTimeout(timer); document.removeEventListener("visibilitychange", watch); };
    const send = () => {
      stop();
      void fetch(`/visit${path.startsWith("/domain/") ? "?lookup=1" : ""}`, { method: "POST", keepalive: true, referrerPolicy: "no-referrer" }).catch(() => undefined);
    };
    const watch = () => {
      clearTimeout(timer);
      if (document.visibilityState === "visible") timer = setTimeout(send, OPEN_FOR);
    };
    document.addEventListener("visibilitychange", watch);
    watch();
    return stop;
  }, [path]);
  return null;
}
