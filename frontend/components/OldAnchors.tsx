"use client";
import { useEffect } from "react";

/** The guides stood on /integrations and /business until 2026-12-31. A redirect keeps the "#fortigate" of an old link but
 *  cannot see it, so the page that receives it sends the visitor on to the guide's new page. */
export default function OldAnchors({ guides }: { guides: Record<string, string> }) {
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (id && !document.getElementById(id) && guides[id]) window.location.replace(`${guides[id]}#${id}`);
  }, [guides]);
  return null;
}
