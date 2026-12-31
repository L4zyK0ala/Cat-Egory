"use client";
import { useState } from "react";
import { useT } from "./LocaleProvider";

/** Lines to paste into a file or a shell: they scroll sideways instead of wrapping, and copy as they stand. */
export default function CodeBlock({ children }: { children: string }) {
  const t = useT();
  const [copied, setCopied] = useState(false);
  return (
    <div className="code-block">
      <pre className="mono" tabIndex={0}>{children}</pre>
      <button type="button" className="secondary" onClick={async () => {
        try { await navigator.clipboard.writeText(children); setCopied(true); setTimeout(() => setCopied(false), 1500); }
        catch { /* clipboard blocked: the text can still be selected */ }
      }}>{copied ? t("Copied", "Kopyalandı") : t("Copy", "Kopyala")}</button>
    </div>
  );
}
