"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { useId, useMemo, useRef, useState } from "react";

import { useWidth } from "@/components/ui/use-width";
import { eurCompact, monthLabel } from "@/lib/format";

gsap.registerPlugin(useGSAP);

export interface TimeSeries {
    id: string;
    label: string;
    color: string;
    values: number[];
    kind?: "line" | "bar";
}

interface Props {
    /** ISO month starts, one per point. */
    months: string[];
    series: TimeSeries[];
    /** How values read (functions cannot cross from server to client components). */
    unit: Unit;
    /** Short description for screen readers; the values are in the table below the chart. */
    description: string;
    height?: number;
    /** Start the value axis at zero (always the case when the chart holds bars). */
    zeroBased?: boolean;
    /** Point selected before any interaction (defaults to the latest). */
    initialIndex?: number;
    /** A point worth pointing out, such as the largest drop. */
    marker?: { index: number; label: string };
}

type Unit = "days" | "eur" | "pct";

const FORMATS: Record<Unit, (v: number) => string> = {
    days: (v) => `${v.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} j`,
    eur: (v) => (v === 0 ? "0" : eurCompact(v)),
    pct: (v) => `${(v * 100).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} %`,
};

const PAD = { top: 16, right: 16, bottom: 30, left: 52 };

function niceStep(range: number, count = 4): number {
    const raw = Math.max(range, 1e-9) / count;
    const mag = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? mag * 10;
}

function axisMonth(iso: string): string {
    return new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString("fr-FR", {
        month: "short",
        year: "2-digit",
    });
}

/**
 * Monthly time series as an SVG chart: lines and/or bars, a value read-out that follows
 * the pointer or the arrow keys, and a hidden table with every value for screen readers.
 */
export function TimeChart({
    months,
    series,
    unit,
    description,
    height = 260,
    zeroBased = false,
    initialIndex,
    marker,
}: Props) {
    const uid = useId();
    const format = FORMATS[unit];
    const frame = useRef<HTMLDivElement>(null);
    const root = useRef<HTMLDivElement>(null);
    const measured = useWidth(frame);
    const ready = measured !== null;
    const width = measured ?? 0;
    const last = months.length - 1;
    const [index, setIndex] = useState(initialIndex ?? last);

    const hasBars = series.some((s) => s.kind === "bar");
    const plotW = width - PAD.left - PAD.right;
    const plotH = height - PAD.top - PAD.bottom;

    const { yMin, yMax, ticks } = useMemo(() => {
        const values = series.flatMap((s) => s.values);
        let lo = Math.min(...values);
        let hi = Math.max(...values);
        if (zeroBased || hasBars) {
            lo = Math.min(0, lo);
            hi = Math.max(0, hi);
        }
        const step = niceStep(hi - lo);
        const min = Math.floor(lo / step) * step;
        const max = Math.ceil(hi / step) * step;
        const t: number[] = [];
        for (let v = min; v <= max + step / 2; v += step) t.push(Number(v.toPrecision(12)));
        return { yMin: min, yMax: max === min ? min + step : max, ticks: t };
    }, [series, zeroBased, hasBars]);

    // Bars need a slot per month; lines alone run edge to edge.
    const slot = plotW / (hasBars ? months.length : Math.max(last, 1));
    const x = (i: number) => PAD.left + (hasBars ? slot * (i + 0.5) : slot * i);
    const y = (v: number) => PAD.top + plotH * (1 - (v - yMin) / (yMax - yMin));
    const labelEvery = Math.max(1, Math.ceil(56 / Math.max(slot, 1)));
    const barCount = series.filter((s) => s.kind === "bar").length;
    const barW = Math.max(2, Math.min(28, (slot * 0.62) / Math.max(barCount, 1)));

    useGSAP(
        () => {
            if (!ready) return;
            const mm = gsap.matchMedia();
            mm.add("(prefers-reduced-motion: no-preference)", () => {
                const tl = gsap.timeline({ defaults: { ease: "power2.out" }, delay: 0.1 });
                tl.from("[data-bar]", {
                    scaleY: 0,
                    transformOrigin: "50% 100%",
                    duration: 0.5,
                    stagger: { amount: 0.4 },
                });
                root.current?.querySelectorAll<SVGPathElement>("[data-line]").forEach((line, i) => {
                    const len = line.getTotalLength();
                    tl.fromTo(
                        line,
                        { strokeDasharray: len, strokeDashoffset: len },
                        {
                            strokeDashoffset: 0,
                            duration: 0.9,
                            ease: "power2.inOut",
                            clearProps: "strokeDasharray,strokeDashoffset",
                        },
                        i === 0 ? 0 : "<0.12",
                    );
                });
            });
            return () => mm.revert();
        },
        { scope: root, dependencies: [ready] },
    );

    const pick = (clientX: number) => {
        const box = frame.current?.getBoundingClientRect();
        if (!box) return;
        const px = clientX - box.left - PAD.left;
        const i = hasBars ? Math.floor(px / slot) : Math.round(px / slot);
        setIndex(Math.min(last, Math.max(0, i)));
    };

    const onKey = (e: React.KeyboardEvent) => {
        const moves: Record<string, number> = {
            ArrowRight: index + 1,
            ArrowLeft: index - 1,
            Home: 0,
            End: last,
        };
        const next = moves[e.key];
        if (next === undefined) return;
        e.preventDefault();
        setIndex(Math.min(last, Math.max(0, next)));
    };

    const month = months[index] ?? months[last] ?? "";

    return (
        <div ref={root}>
            {/* Legend and read-out in one: each series with its value for the selected month. */}
            <div className="mb-3 flex flex-wrap items-baseline gap-x-6 gap-y-2" aria-hidden>
                <p className="w-20 text-sm font-semibold capitalize text-ink">{monthLabel(month)}</p>
                <ul className="flex flex-wrap gap-x-6 gap-y-1.5">
                    {series.map((s) => (
                        <li key={s.id} className="flex items-center gap-2 text-xs text-ink-muted">
                            <span
                                className={
                                    s.kind === "bar"
                                        ? "h-2.5 w-2.5 rounded-[3px]"
                                        : "h-[3px] w-4 rounded-full"
                                }
                                style={{ background: s.color }}
                            />
                            {s.label}
                            <span className="figure text-sm font-semibold text-ink">
                                {format(s.values[index] ?? 0)}
                            </span>
                        </li>
                    ))}
                </ul>
            </div>

            <div
                ref={frame}
                tabIndex={0}
                role="group"
                aria-roledescription="graphique"
                aria-label={`${description} Flèches gauche et droite pour parcourir les mois.`}
                onPointerMove={(e) => pick(e.clientX)}
                onPointerDown={(e) => pick(e.clientX)}
                onKeyDown={onKey}
                className="relative w-full touch-pan-y rounded-[var(--radius-control)]"
                style={{ minHeight: height }}
            >
                {ready && (
                    <svg width={width} height={height} aria-hidden className="block overflow-visible">
                        {ticks.map((t) => (
                            <g key={t}>
                                <line
                                    x1={PAD.left}
                                    x2={width - PAD.right}
                                    y1={y(t)}
                                    y2={y(t)}
                                    stroke={t === 0 && yMin < 0 ? "var(--line-strong)" : "var(--line)"}
                                />
                                <text
                                    x={PAD.left - 10}
                                    y={y(t)}
                                    dy="0.32em"
                                    textAnchor="end"
                                    className="figure fill-ink-faint text-[11px]"
                                >
                                    {format(t)}
                                </text>
                            </g>
                        ))}

                        {/* Read-out guide for the selected month. */}
                        <line
                            x1={x(index)}
                            x2={x(index)}
                            y1={PAD.top}
                            y2={height - PAD.bottom}
                            stroke="var(--mist)"
                            strokeWidth={hasBars ? Math.max(slot - 2, 1) : 1.5}
                            opacity={hasBars ? 0.35 : 1}
                        />

                        {marker && (
                            <g>
                                <line
                                    x1={x(marker.index)}
                                    x2={x(marker.index)}
                                    y1={PAD.top}
                                    y2={height - PAD.bottom}
                                    stroke="var(--sunrise)"
                                    strokeDasharray="3 4"
                                />
                            </g>
                        )}

                        {series
                            .filter((s) => s.kind === "bar")
                            .map((s, k) =>
                                s.values.map((v, i) => {
                                    const top = y(Math.max(v, 0));
                                    const h = Math.abs(y(v) - y(0));
                                    return (
                                        <rect
                                            key={`${s.id}-${i}`}
                                            data-bar
                                            x={x(i) - (barW * barCount) / 2 + k * barW}
                                            y={top}
                                            width={barW - 1}
                                            height={Math.max(h, 1)}
                                            rx={Math.min(3, barW / 3)}
                                            fill={s.color}
                                            opacity={i === index ? 1 : 0.78}
                                        />
                                    );
                                }),
                            )}

                        {series
                            .filter((s) => s.kind !== "bar")
                            .map((s) => (
                                <g key={s.id}>
                                    <path
                                        data-line
                                        d={s.values
                                            .map(
                                                (v, i) =>
                                                    `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`,
                                            )
                                            .join("")}
                                        fill="none"
                                        stroke={s.color}
                                        strokeWidth={2.25}
                                        strokeLinejoin="round"
                                        strokeLinecap="round"
                                    />
                                    <circle
                                        cx={x(index)}
                                        cy={y(s.values[index] ?? 0)}
                                        r={4.5}
                                        fill="var(--surface)"
                                        stroke={s.color}
                                        strokeWidth={2.25}
                                    />
                                </g>
                            ))}

                        {months.map((m, i) =>
                            i % labelEvery === last % labelEvery ? (
                                <text
                                    key={m}
                                    x={x(i)}
                                    y={height - 8}
                                    textAnchor="middle"
                                    className={`text-[11px] ${i === index ? "fill-ink font-semibold" : "fill-ink-faint"}`}
                                >
                                    {axisMonth(m)}
                                </text>
                            ) : null,
                        )}
                    </svg>
                )}
            </div>

            {marker && (
                <p className="mt-2 flex items-center gap-2 text-xs text-ink-muted">
                    <span aria-hidden className="h-3 border-l border-dashed border-sunrise" />
                    {marker.label}
                </p>
            )}

            <p className="sr-only" aria-live="polite">
                {monthLabel(month)} :{" "}
                {series.map((s) => `${s.label} ${format(s.values[index] ?? 0)}`).join(", ")}
            </p>

            <table className="sr-only" aria-labelledby={`${uid}-caption`}>
                <caption id={`${uid}-caption`}>{description}</caption>
                <thead>
                    <tr>
                        <th scope="col">Mois</th>
                        {series.map((s) => (
                            <th key={s.id} scope="col">
                                {s.label}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {months.map((m, i) => (
                        <tr key={m}>
                            <th scope="row">{monthLabel(m)}</th>
                            {series.map((s) => (
                                <td key={s.id}>{format(s.values[i] ?? 0)}</td>
                            ))}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}
