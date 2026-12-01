"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { useRef } from "react";

import { CATEGORY_LABELS, COMPONENT_LABELS, dateShort, eurCompact, eurSigned, SCENARIOS } from "@/lib/format";
import type { ScenarioId, TreasuryData } from "@/lib/types";

gsap.registerPlugin(useGSAP);

interface Row {
    category: string;
    amount: number;
    components: string[];
}

/** What moves cash in the selected week: inflows to the right, outflows to the left. */
export function WeekBreakdown({
    data,
    week,
    scenario,
}: {
    data: TreasuryData;
    week: number;
    scenario: ScenarioId;
}) {
    const root = useRef<HTMLDivElement>(null);
    const { forecast, position } = data;
    const current = forecast.weeks.find((w) => w.week === week);
    const previous = forecast.weeks.find((w) => w.week === week - 1);
    const opening = previous ? previous.closing[scenario] : position.cash_eur;
    const closing = current?.closing[scenario] ?? opening;

    const byCategory = new Map<string, Row>();
    for (const c of forecast.components[scenario]?.[String(week)] ?? []) {
        const row = byCategory.get(c.category) ?? { category: c.category, amount: 0, components: [] };
        row.amount += c.amount_eur;
        const label = COMPONENT_LABELS[c.component];
        if (label && !row.components.includes(label)) row.components.push(label);
        byCategory.set(c.category, row);
    }
    const rows = [...byCategory.values()]
        .filter((r) => Math.abs(r.amount) >= 1)
        .sort((a, b) => b.amount - a.amount);
    const max = Math.max(1, ...rows.map((r) => Math.abs(r.amount)));

    // Bars grow from the zero axis whenever the week or the scenario changes.
    useGSAP(
        () => {
            if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
            gsap.from("[data-bar]", { scaleX: 0, duration: 0.4, ease: "power3.out", stagger: 0.035 });
        },
        { scope: root, dependencies: [week, scenario] },
    );

    return (
        <div ref={root} className="min-w-0 bg-surface px-5 py-5 sm:px-6">
            <h3 className="text-base font-semibold tracking-[-0.01em] text-ink">
                {current
                    ? `Semaine du ${dateShort(current.week_start)} au ${dateShort(current.week_end)}`
                    : "Semaine"}
            </h3>
            <p className="mt-0.5 text-sm text-ink-muted">
                {SCENARIOS[scenario].label} : ouvre à <span className="figure">{eurCompact(opening)}</span>,
                ferme à <span className="figure font-medium text-ink">{eurCompact(closing)}</span>{" "}
                <span
                    className={`figure font-medium ${closing - opening >= 0 ? "text-inflow" : "text-outflow"}`}
                >
                    ({eurSigned(closing - opening)})
                </span>
            </p>

            {rows.length === 0 ? (
                <p className="mt-6 rounded-[var(--radius-control)] bg-surface-sunk px-4 py-6 text-center text-sm text-ink-muted">
                    Aucun flux prévu cette semaine dans ce scénario.
                </p>
            ) : (
                <ul className="mt-5 space-y-3">
                    {rows.map((r) => {
                        const share = (Math.abs(r.amount) / max) * 50;
                        const inflow = r.amount > 0;
                        return (
                            <li key={r.category}>
                                <div className="flex items-baseline justify-between gap-4">
                                    <p className="min-w-0 truncate text-sm text-ink">
                                        {CATEGORY_LABELS[r.category] ?? r.category}
                                        {r.components.length > 0 && (
                                            <span className="text-ink-faint"> {r.components.join(", ")}</span>
                                        )}
                                    </p>
                                    <p
                                        className={`figure shrink-0 text-sm font-medium ${inflow ? "text-inflow" : "text-outflow"}`}
                                    >
                                        {eurSigned(r.amount)}
                                    </p>
                                </div>
                                <div className="relative mt-1.5 h-2 rounded-full bg-surface-sunk" aria-hidden>
                                    <span className="absolute inset-y-[-3px] left-1/2 w-px bg-line-strong" />
                                    <span
                                        data-bar
                                        className="absolute inset-y-0 rounded-full"
                                        style={{
                                            background: inflow ? "var(--inflow)" : "var(--outflow)",
                                            left: inflow ? "50%" : `${50 - share}%`,
                                            width: `${share}%`,
                                            transformOrigin: inflow ? "left center" : "right center",
                                        }}
                                    />
                                </div>
                            </li>
                        );
                    })}
                </ul>
            )}
        </div>
    );
}
