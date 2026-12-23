"use client";
import { useId, useMemo, useState, type Ref } from "react";

export type ComboOption = { id: string; label: string; also?: string[] };

const MAX_SHOWN = 8;

/** Lower case without accents, Turkish dotless i included, so "cocuk" finds "Çocuk" and "ILAC" finds "İlaç". */
export function fold(text: string): string {
  return text.normalize("NFC").toLocaleLowerCase("tr").replace(/ı/g, "i").normalize("NFD")
    .replace(/[̀-ͯ]/g, "").replace(/[-_]+/g, " ").trim();
}

/** The options a typed text names, best first: the one it names exactly, a label that starts with it, one with a
 *  word that does, then any that contains it (the id and other names count too). Every option when nothing is typed. */
export function matchOptions(options: ComboOption[], typed: string, limit = MAX_SHOWN): ComboOption[] {
  const q = fold(typed);
  if (!q) return options.slice(0, limit);
  const scored: [number, number, ComboOption][] = [];
  options.forEach((o, i) => {
    const label = fold(o.label);
    const names = [label, ...(o.also ?? []).map(fold)];
    let rank = -1;
    if (names.includes(q)) rank = 0;
    else if (label.startsWith(q)) rank = 1;
    else if (label.split(/\s+/).some((w) => w.startsWith(q))) rank = 2;
    else if (names.some((n) => n.startsWith(q) || n.split(/\s+/).some((w) => w.startsWith(q)))) rank = 3;
    else if (names.some((n) => n.includes(q))) rank = 4;
    if (rank >= 0) scored.push([rank, i, o]);
  });
  return scored.sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, limit).map((s) => s[2]);
}

/** A text box that lists matching options as you type: ↑/↓ to move, Enter or a click to pick (`onPick` is told
 *  which), Esc to close.
 *  Our own list, not a <datalist>: browsers show those unreliably (not at all with autofill turned off). */
export default function CategoryCombo({ options, value, onChange, onPick, placeholder, label, className, inputRef }: {
  options: ComboOption[];
  value: string;
  onChange: (text: string) => void;
  onPick: (id: string, how: "enter" | "click") => void;
  placeholder?: string;
  label: string;
  className?: string;
  inputRef?: Ref<HTMLInputElement>;
}) {
  const listId = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const shown = useMemo(() => matchOptions(options, value), [options, value]);
  const visible = open && shown.length > 0;
  const at = Math.min(active, shown.length - 1);

  const pick = (o: ComboOption, how: "enter" | "click") => { setOpen(false); setActive(0); onPick(o.id, how); };

  return (
    <div className={`combo ${className ?? ""}`}>
      <input ref={inputRef} value={value} placeholder={placeholder} aria-label={label} autoComplete="off"
             role="combobox" aria-expanded={visible} aria-controls={listId} aria-autocomplete="list"
             aria-activedescendant={visible ? `${listId}-${at}` : undefined}
             onChange={(e) => { onChange(e.target.value); setOpen(true); setActive(0); }}
             onFocus={() => { if (value) setOpen(true); }}
             onBlur={() => setOpen(false)}
             onKeyDown={(e) => {
               if (e.key === "ArrowDown") {
                 e.preventDefault();
                 if (!open) { setOpen(true); setActive(0); } else setActive((i) => Math.min(i + 1, shown.length - 1));
               } else if (e.key === "ArrowUp") {
                 e.preventDefault(); setActive((i) => Math.max(i - 1, 0));
               } else if (e.key === "Enter" && visible) {
                 e.preventDefault(); pick(shown[at], "enter");
               } else if (e.key === "Escape") {
                 if (visible) { e.preventDefault(); e.stopPropagation(); setOpen(false); }
                 else (e.target as HTMLInputElement).blur();
               }
             }} />
      {visible && (
        <ul className="combo-list" id={listId} role="listbox" aria-label={label}>
          {shown.map((o, i) => (
            <li key={o.id} id={`${listId}-${i}`} role="option" aria-selected={i === at}
                className={i === at ? "active" : undefined}
                onMouseDown={(e) => { e.preventDefault(); pick(o, "click"); }} onMouseEnter={() => setActive(i)}>
              {o.label} <span className="muted mono">{o.id}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
