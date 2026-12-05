"use client";

// A page's text set as the PDF sets it (decision record 33): its headings
// and bold runs in the sans's semibold, its italic runs in its italic, and
// its formulas typeset. A style whose edge would fall inside a formula is
// left out, so a formula is always typeset whole.

import { Fragment, type ReactNode } from "react";

import { MathsText } from "@/components/maths-text";
import { split } from "@/lib/maths";
import type { PageStyle } from "@/lib/types";

// A style within the text, in its own UTF-16 units.
export type Run = { start: number; end: number; kind: PageStyle[2] };

export function StyledText({ text, runs }: { text: string; runs: Run[] }) {
  const formulas = split(text).filter((segment) => segment.kind !== "prose");
  const inFormula = (at: number) => formulas.some((f) => f.start < at && at < f.end);
  const kept = runs.filter(
    (run) => 0 <= run.start && run.start < run.end && run.end <= text.length && !inFormula(run.start) && !inFormula(run.end),
  );
  if (!kept.length) return <MathsText text={text} />;

  const cuts = [...new Set([0, text.length, ...kept.flatMap((run) => [run.start, run.end])])].sort((a, b) => a - b);
  const pieces: ReactNode[] = [];
  for (let i = 0; i + 1 < cuts.length; i += 1) {
    const [from, to] = [cuts[i], cuts[i + 1]];
    const kinds = new Set(kept.filter((run) => run.start <= from && to <= run.end).map((run) => run.kind));
    let piece: ReactNode = <MathsText text={text.slice(from, to)} />;
    if (kinds.has("italic")) piece = <em>{piece}</em>;
    if (kinds.has("bold") || kinds.has("heading")) piece = <strong className="font-semibold">{piece}</strong>;
    pieces.push(<Fragment key={from}>{piece}</Fragment>);
  }
  return <>{pieces}</>;
}
