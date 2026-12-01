"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { useRef } from "react";

import { days } from "@/lib/format";
import type { WorkingCapitalMonth } from "@/lib/types";

gsap.registerPlugin(useGSAP);

/**
 * The operating cycle drawn on one day axis: goods sit in stock (DIO), then customers take
 * their time to pay (DSO); suppliers are paid after DPO days. The cash gap between paying
 * suppliers and collecting from customers is the cash conversion cycle, the number of days
 * the business must finance itself: DSO + DIO − DPO.
 */
export function OperatingCycle({ now, before }: { now: WorkingCapitalMonth; before?: WorkingCapitalMonth }) {
    const root = useRef<HTMLDivElement>(null);
    const total = now.dio_days + now.dso_days;
    const pctOf = (d: number) => `${(d / total) * 100}%`;
    const rows = [
        {
            key: "dio",
            label: "Stock",
            hint: "jours de stock (DIO)",
            start: 0,
            length: now.dio_days,
            className: "bg-sky",
            delta: before && now.dio_days - before.dio_days,
        },
        {
            key: "dso",
            label: "Crédit client",
            hint: "jours pour être payé (DSO)",
            start: now.dio_days,
            length: now.dso_days,
            className: "bg-steel",
            delta: before && now.dso_days - before.dso_days,
        },
        {
            key: "dpo",
            label: "Crédit fournisseur",
            hint: "jours pour payer (DPO)",
            start: 0,
            length: now.dpo_days,
            className: "bg-mist",
            delta: before && now.dpo_days - before.dpo_days,
            // Paying suppliers later shortens the cycle: an increase is good news.
            goodWhenUp: true,
        },
        {
            key: "ccc",
            label: "À financer",
            hint: "cycle de conversion de trésorerie",
            start: now.dpo_days,
            length: now.cash_conversion_cycle_days,
            className: "bg-sunrise",
            delta: before && now.cash_conversion_cycle_days - before.cash_conversion_cycle_days,
        },
    ];

    useGSAP(
        () => {
            const mm = gsap.matchMedia();
            mm.add("(prefers-reduced-motion: no-preference)", () => {
                gsap.from("[data-seg]", {
                    scaleX: 0,
                    transformOrigin: "left center",
                    duration: 0.7,
                    ease: "power3.out",
                    stagger: 0.18,
                    delay: 0.15,
                });
            });
            return () => mm.revert();
        },
        { scope: root },
    );

    return (
        <div ref={root}>
            <dl className="space-y-4">
                {rows.map((r) => {
                    const worse = r.delta !== undefined && (r.goodWhenUp ? r.delta < 0 : r.delta > 0);
                    return (
                        <div
                            key={r.key}
                            className="grid gap-x-5 gap-y-1.5 sm:grid-cols-[180px_minmax(0,1fr)] sm:items-center"
                        >
                            <dt className="flex items-baseline justify-between gap-3 sm:block">
                                <span className="text-sm font-semibold text-ink">{r.label}</span>
                                <span className="text-xs text-ink-muted sm:block">{r.hint}</span>
                            </dt>
                            <dd className="flex items-center gap-3">
                                <div className="relative h-8 flex-1 rounded-full bg-surface-sunk">
                                    <div
                                        data-seg
                                        className={`absolute inset-y-0 rounded-full ${r.className}`}
                                        style={{ left: pctOf(r.start), width: pctOf(r.length) }}
                                    />
                                </div>
                                <span className="figure w-16 text-right text-sm font-semibold text-ink">
                                    {days(r.length)}
                                </span>
                                {r.delta !== undefined && (
                                    <span
                                        className={`figure hidden w-20 text-right text-xs md:block ${worse ? "text-sunrise-ink" : "text-ink-muted"}`}
                                    >
                                        {r.delta >= 0 ? "+" : "−"}
                                        {days(Math.abs(r.delta))}
                                    </span>
                                )}
                            </dd>
                        </div>
                    );
                })}
            </dl>
            <p className="mt-5 text-sm leading-relaxed text-ink-muted">
                {days(now.dso_days)} + {days(now.dio_days)} − {days(now.dpo_days)} ={" "}
                <strong className="figure font-semibold text-ink">
                    {days(now.cash_conversion_cycle_days)}
                </strong>{" "}
                : chaque euro de marchandise achetée revient en trésorerie après ce délai.
                {before && (
                    <span className="hidden md:inline"> Les écarts à droite comparent à il y a un an.</span>
                )}
            </p>
        </div>
    );
}
