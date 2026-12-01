"use client";

import { dateShort, eurCompact, eurSigned, SCENARIOS } from "@/lib/format";
import type { ScenarioId, TreasuryData } from "@/lib/types";

/** Scenarios side by side; choosing one drives the chart highlight and the week detail. */
export function ScenarioList({
    data,
    focus,
    hidden,
    onFocus,
}: {
    data: TreasuryData;
    focus: ScenarioId;
    hidden: Set<ScenarioId>;
    onFocus: (id: ScenarioId) => void;
}) {
    const { scenarios, weeks } = data.forecast;
    const base = scenarios.find((s) => s.scenario === "base");

    return (
        <div className="min-w-0 bg-surface px-5 py-5 sm:px-6">
            <h3 className="text-base font-semibold tracking-[-0.01em] text-ink">Scénarios</h3>
            <p className="mt-0.5 text-sm text-ink-muted">Fin de période et point bas de chaque hypothèse.</p>
            <ul className="mt-4 space-y-2">
                {scenarios.map((s) => {
                    const selected = s.scenario === focus;
                    const lowWeek = weeks.find((w) => w.week === s.min_cash_week);
                    const gap = base ? s.ending_cash_eur - base.ending_cash_eur : 0;
                    return (
                        <li key={s.scenario}>
                            <button
                                type="button"
                                aria-pressed={selected}
                                onClick={() => onFocus(s.scenario)}
                                className={`group w-full rounded-[var(--radius-control)] border px-3.5 py-3 text-left transition-[border-color,background-color] duration-150 ${
                                    selected
                                        ? "border-transparent bg-ledger-tint"
                                        : "border-line hover:border-line-strong hover:bg-paper"
                                } ${hidden.has(s.scenario) ? "opacity-60" : ""}`}
                            >
                                <span className="flex items-center justify-between gap-3">
                                    <span className="flex items-center gap-2 text-sm font-medium text-ink">
                                        <span
                                            aria-hidden
                                            className="h-3 w-1 rounded-full"
                                            style={{ background: SCENARIOS[s.scenario].color }}
                                        />
                                        {SCENARIOS[s.scenario].label}
                                    </span>
                                    <span className="figure text-base font-semibold text-ink">
                                        {eurCompact(s.ending_cash_eur)}
                                    </span>
                                </span>
                                <span className="mt-1 flex flex-wrap justify-between gap-x-3 text-xs text-ink-muted">
                                    <span>
                                        Point bas{" "}
                                        <span className="figure">{eurCompact(s.min_closing_cash_eur)}</span>
                                        {lowWeek ? ` le ${dateShort(lowWeek.week_end)}` : ""}
                                    </span>
                                    {s.scenario !== "base" && (
                                        <span
                                            className={`figure ${gap < 0 ? "text-outflow" : "text-inflow"}`}
                                        >
                                            {eurSigned(gap)} vs base
                                        </span>
                                    )}
                                </span>
                                {selected && (
                                    <span className="mt-2 block text-xs leading-relaxed text-ink-muted">
                                        {SCENARIOS[s.scenario].detail}
                                    </span>
                                )}
                            </button>
                        </li>
                    );
                })}
            </ul>
        </div>
    );
}
