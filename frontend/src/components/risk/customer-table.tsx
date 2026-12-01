"use client";

import { ArrowDown, Search } from "lucide-react";
import { useDeferredValue, useMemo, useState } from "react";

import { eurCompact, pct, RISK_LEVELS, riskReasons, SEGMENT_LABELS } from "@/lib/format";
import type { CustomerRisk, RiskLevel } from "@/lib/types";

const LEVELS: RiskLevel[] = ["high", "medium", "low"];
const PAGE = 20;

type SortKey = "open_amount_eur" | "overdue_eur" | "overdue_share_pct" | "delay_trend_days";

const COLUMNS: { key: SortKey; label: string; render: (c: CustomerRisk) => string }[] = [
    { key: "open_amount_eur", label: "Encours", render: (c) => eurCompact(c.open_amount_eur) },
    {
        key: "overdue_eur",
        label: "Échu",
        render: (c) => (c.overdue_eur > 0 ? eurCompact(c.overdue_eur) : "–"),
    },
    { key: "overdue_share_pct", label: "Part échue", render: (c) => pct(c.overdue_share_pct, 0) },
    {
        key: "delay_trend_days",
        label: "Dérive des retards",
        render: (c) =>
            `${c.delay_trend_days > 0 ? "+" : c.delay_trend_days < 0 ? "−" : ""}${Math.abs(c.delay_trend_days).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} j`,
    },
];

/** Customers with an open balance: filter by risk level, search by name, sort by amount. */
export function CustomerTable({ customers }: { customers: CustomerRisk[] }) {
    const [level, setLevel] = useState<RiskLevel>("high");
    const [query, setQuery] = useState("");
    const [sort, setSort] = useState<SortKey>("open_amount_eur");
    const [shown, setShown] = useState(PAGE);
    const deferred = useDeferredValue(query);

    const counts = useMemo(
        () => Object.fromEntries(LEVELS.map((l) => [l, customers.filter((c) => c.risk_level === l).length])),
        [customers],
    );
    const rows = useMemo(() => {
        const q = deferred.trim().toLowerCase();
        return customers
            .filter((c) => c.risk_level === level)
            .filter(
                (c) =>
                    !q ||
                    c.customer_name.toLowerCase().includes(q) ||
                    c.customer_id.toLowerCase().includes(q),
            )
            .sort((a, b) => b[sort] - a[sort]);
    }, [customers, level, deferred, sort]);
    const total = customers.reduce((s, c) => s + c.open_amount_eur, 0);
    const levelOpen = rows.reduce((s, c) => s + c.open_amount_eur, 0);

    return (
        <section
            aria-labelledby="customers-title"
            className="min-w-0 rounded-[var(--radius-panel)] bg-surface shadow-[var(--shadow-float)]"
        >
            <div className="flex flex-wrap items-end justify-between gap-4 px-5 pt-5 sm:px-6 sm:pt-6">
                <div>
                    <h2 id="customers-title" className="text-base font-semibold tracking-[-0.01em] text-ink">
                        Clients par niveau de risque
                    </h2>
                    <p className="mt-1 text-sm text-ink-muted">
                        {rows.length} client{rows.length > 1 ? "s" : ""} pour{" "}
                        <span className="figure font-semibold text-ink">{eurCompact(levelOpen)}</span>, soit{" "}
                        {pct(levelOpen / total)} des créances.
                    </p>
                </div>
                <label className="relative block w-full sm:w-64">
                    <span className="sr-only">Rechercher un client</span>
                    <Search
                        aria-hidden
                        className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-ink-faint"
                    />
                    <input
                        type="search"
                        value={query}
                        onChange={(e) => {
                            setQuery(e.target.value);
                            setShown(PAGE);
                        }}
                        placeholder="Nom ou code client"
                        className="min-h-11 w-full rounded-[var(--radius-control)] border border-line bg-surface pl-9 pr-3 text-sm text-ink placeholder:text-ink-faint focus:border-steel"
                    />
                </label>
            </div>

            <div role="group" aria-label="Niveau de risque" className="mt-4 flex gap-2 px-5 sm:px-6">
                {LEVELS.map((l) => (
                    <button
                        key={l}
                        type="button"
                        aria-pressed={level === l}
                        onClick={() => {
                            setLevel(l);
                            setShown(PAGE);
                        }}
                        className={`flex min-h-10 items-center gap-2 rounded-full px-4 text-sm transition-colors duration-150 ${
                            level === l
                                ? "bg-ledger font-semibold text-on-ledger"
                                : "bg-surface-sunk text-ink-muted hover:text-ink"
                        }`}
                    >
                        {RISK_LEVELS[l].label}
                        <span
                            className={`figure text-xs ${level === l ? "text-on-ledger/80" : "text-ink-faint"}`}
                        >
                            {counts[l]}
                        </span>
                    </button>
                ))}
            </div>

            <div className="mt-4 overflow-x-auto">
                <table className="figure w-full min-w-[860px] text-left text-sm">
                    <caption className="sr-only">
                        Clients de risque {RISK_LEVELS[level].label.toLowerCase()}, triés par{" "}
                        {COLUMNS.find((c) => c.key === sort)?.label.toLowerCase()} décroissant
                    </caption>
                    <thead className="border-y border-line bg-surface-sunk/60 text-xs text-ink-muted">
                        <tr>
                            <th
                                scope="col"
                                className="sticky left-0 bg-surface-sunk px-5 py-2.5 font-medium sm:px-6"
                            >
                                Client
                            </th>
                            {COLUMNS.map((c) => (
                                <th
                                    key={c.key}
                                    scope="col"
                                    aria-sort={sort === c.key ? "descending" : undefined}
                                    className="px-3 py-1 text-right font-medium"
                                >
                                    <button
                                        type="button"
                                        onClick={() => setSort(c.key)}
                                        className={`inline-flex min-h-9 items-center gap-1 whitespace-nowrap rounded-md px-1 ${sort === c.key ? "font-semibold text-ink" : "hover:text-ink"}`}
                                    >
                                        {c.label}
                                        <ArrowDown
                                            aria-hidden
                                            className={`size-3.5 ${sort === c.key ? "opacity-100" : "opacity-0"}`}
                                        />
                                    </button>
                                </th>
                            ))}
                            <th scope="col" className="px-3 py-2.5 pr-5 font-medium sm:pr-6">
                                Motifs
                            </th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows.slice(0, shown).map((c) => (
                            <tr
                                key={c.customer_id}
                                className="border-b border-line last:border-b-0 hover:bg-surface-sunk/40"
                            >
                                <th
                                    scope="row"
                                    className="sticky left-0 min-w-[260px] bg-surface px-5 py-3 text-left font-normal sm:px-6"
                                >
                                    <span className="block font-semibold text-ink">{c.customer_name}</span>
                                    <span className="text-xs text-ink-faint">
                                        {c.customer_id}, {SEGMENT_LABELS[c.segment] ?? c.segment},{" "}
                                        {pct(c.share_of_total_ar_pct)} des créances
                                    </span>
                                </th>
                                {COLUMNS.map((col) => (
                                    <td
                                        key={col.key}
                                        className={`whitespace-nowrap px-3 py-3 text-right ${
                                            col.key === "delay_trend_days" && c.delay_trend_days > 5
                                                ? "text-sunrise-ink"
                                                : "text-ink"
                                        }`}
                                    >
                                        {col.render(c)}
                                    </td>
                                ))}
                                <td className="px-3 py-3 pr-5 sm:pr-6">
                                    <ul className="flex flex-wrap gap-1.5">
                                        {riskReasons(c.risk_reasons).map((r) => (
                                            <li
                                                key={r}
                                                className="rounded-full bg-surface-sunk px-2 py-0.5 text-xs text-ink-muted"
                                            >
                                                {r}
                                            </li>
                                        ))}
                                    </ul>
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
                {rows.length === 0 && (
                    <p className="px-6 py-10 text-center text-sm text-ink-muted">
                        Aucun client ne correspond à « {query} » dans ce niveau de risque.
                    </p>
                )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 text-sm text-ink-muted sm:px-6">
                <p>
                    {Math.min(shown, rows.length)} sur {rows.length} affichés
                </p>
                {shown < rows.length && (
                    <button
                        type="button"
                        onClick={() => setShown((n) => n + PAGE)}
                        className="min-h-11 rounded-[var(--radius-control)] border border-line px-4 font-medium text-ink hover:bg-surface-sunk"
                    >
                        Afficher {Math.min(PAGE, rows.length - shown)} de plus
                    </button>
                )}
            </div>
        </section>
    );
}
