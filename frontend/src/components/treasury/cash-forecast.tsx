"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { useMemo, useRef, useState } from "react";

import { ScenarioList } from "@/components/treasury/scenario-list";
import { useWidth } from "@/components/ui/use-width";
import { WeekBreakdown } from "@/components/treasury/week-breakdown";
import { dateShort, eurCompact, SCENARIOS } from "@/lib/format";
import type { ScenarioId, TreasuryData } from "@/lib/types";

gsap.registerPlugin(useGSAP);

const ORDER: ScenarioId[] = ["base", "late_payers", "sales_down_15", "key_account_default"];
const HEIGHT = 320;
const PAD = { top: 18, right: 20, bottom: 34, left: 58 };

function niceStep(range: number): number {
    const raw = range / 5;
    const mag = 10 ** Math.floor(Math.log10(raw));
    return [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? mag * 10;
}

export function CashForecast({ data }: { data: TreasuryData }) {
    const { forecast, position } = data;
    const weeks = forecast.weeks;
    const base = forecast.scenarios.find((s) => s.scenario === "base");

    const [selectedWeek, setSelectedWeek] = useState<number>(base?.min_cash_week ?? 1);
    const [hoverWeek, setHoverWeek] = useState<number | null>(null);
    const [focus, setFocus] = useState<ScenarioId>("base");
    const [hidden, setHidden] = useState<Set<ScenarioId>>(new Set());

    const frame = useRef<HTMLDivElement>(null);
    const root = useRef<HTMLDivElement>(null);
    const measured = useWidth(frame);
    const ready = measured !== null;
    const width = measured ?? 0;
    const plotW = width - PAD.left - PAD.right;
    const plotH = HEIGHT - PAD.top - PAD.bottom;

    // Week 0 is today's bank balance: every line starts from the same known point.
    const series = useMemo(
        () =>
            ORDER.map((id) => ({
                id,
                points: [position.cash_eur, ...weeks.map((w) => w.closing[id])],
            })),
        [position.cash_eur, weeks],
    );

    const { yMin, yMax, ticks } = useMemo(() => {
        const values = series.flatMap((s) => s.points);
        if (forecast.cash_buffer_eur !== null) values.push(forecast.cash_buffer_eur);
        const lo = Math.min(...values);
        const hi = Math.max(...values);
        const step = niceStep(hi - lo);
        const min = Math.floor(lo / step) * step;
        const max = Math.ceil(hi / step) * step;
        const t: number[] = [];
        for (let v = min; v <= max + step / 2; v += step) t.push(v);
        return { yMin: min, yMax: max, ticks: t };
    }, [series, forecast.cash_buffer_eur]);

    const x = (i: number) => PAD.left + (plotW * i) / weeks.length;
    const y = (v: number) => PAD.top + plotH * (1 - (v - yMin) / (yMax - yMin));
    const path = (pts: number[]) =>
        pts.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
    const colW = plotW / weeks.length;
    const baseSeries = series.find((s) => s.id === "base");
    // Fewer date labels on narrow charts so they never collide; the selected week keeps its label.
    const labelStep = width < 420 ? 3 : width < 640 ? 2 : 1;

    // One orchestrated entrance: the base line is drawn, the alternatives follow, the
    // buffer threshold settles last. Reduced motion shows the final state at once.
    useGSAP(
        () => {
            if (!ready) return;
            const mm = gsap.matchMedia();
            mm.add("(prefers-reduced-motion: no-preference)", () => {
                const tl = gsap.timeline({ defaults: { ease: "power2.out" }, delay: 0.25 });
                const baseLine = root.current?.querySelector<SVGPathElement>('[data-line="base"]');
                if (baseLine) {
                    const len = baseLine.getTotalLength();
                    tl.fromTo(
                        baseLine,
                        { strokeDasharray: len, strokeDashoffset: len },
                        {
                            strokeDashoffset: 0,
                            duration: 1.1,
                            ease: "power2.inOut",
                            clearProps: "strokeDasharray,strokeDashoffset",
                        },
                    );
                }
                tl.from("[data-line-alt]", { autoAlpha: 0, duration: 0.45, stagger: 0.08 }, "-=0.35")
                    .from("[data-area]", { autoAlpha: 0, duration: 0.6 }, "-=0.5")
                    .from("[data-buffer]", { scaleX: 0, transformOrigin: "left center", duration: 0.6 }, "<")
                    .from("[data-dot]", { scale: 0, transformOrigin: "center", duration: 0.3 }, "-=0.2");
            });
            return () => mm.revert();
        },
        { scope: root, dependencies: [ready] },
    );

    // The selected-week band glides to its new column instead of jumping.
    useGSAP(
        () => {
            if (!ready) return;
            gsap.to("[data-band]", {
                x: x(selectedWeek - 1) + 0,
                duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 0.35,
                ease: "power3.out",
            });
        },
        { scope: root, dependencies: [selectedWeek, width] },
    );

    const toggle = (id: ScenarioId) => {
        if (id === "base") return; // the reference line always stays
        setHidden((prev) => {
            const next = new Set(prev);
            if (next.has(id)) next.delete(id);
            else next.add(id);
            return next;
        });
        if (focus === id) setFocus("base");
    };

    const onKey = (e: React.KeyboardEvent, week: number) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
            e.preventDefault();
            const next = Math.min(weeks.length, Math.max(1, week + (e.key === "ArrowRight" ? 1 : -1)));
            setSelectedWeek(next);
            root.current?.querySelector<HTMLButtonElement>(`[data-week-button="${next}"]`)?.focus();
        }
    };

    const tipWeek = weeks.find((w) => w.week === (hoverWeek ?? selectedWeek));
    const buffer = forecast.cash_buffer_eur;

    return (
        <div ref={root} className="rounded-[var(--radius-panel)] bg-surface shadow-[var(--shadow-float)]">
            <div className="flex flex-wrap items-end justify-between gap-4 px-5 pt-5 sm:px-7 sm:pt-6">
                <div>
                    <h2 className="text-lg font-semibold tracking-[-0.02em] text-ink">
                        Prévision à 13 semaines
                    </h2>
                    <p className="mt-0.5 text-sm text-ink-muted">
                        Trésorerie de fin de semaine par scénario. Choisissez une semaine pour voir ce qui la
                        fait bouger.
                    </p>
                </div>
                <div role="group" aria-label="Scénarios affichés" className="flex flex-wrap gap-2">
                    {ORDER.map((id) => {
                        const on = !hidden.has(id);
                        return (
                            <button
                                key={id}
                                type="button"
                                aria-pressed={on}
                                disabled={id === "base"}
                                onClick={() => toggle(id)}
                                className={`flex min-h-9 items-center gap-2 rounded-full border px-3 text-xs transition-colors duration-150 disabled:cursor-default ${
                                    on
                                        ? "border-line bg-surface text-ink shadow-[0_1px_2px_rgb(10_38_91_/_0.06)]"
                                        : "border-transparent bg-surface-sunk text-ink-faint"
                                } enabled:hover:border-ink-faint`}
                            >
                                <span
                                    aria-hidden
                                    className="size-2.5 rounded-full"
                                    style={{
                                        background: on ? SCENARIOS[id].color : "transparent",
                                        boxShadow: `inset 0 0 0 1.5px ${SCENARIOS[id].color}`,
                                    }}
                                />
                                {SCENARIOS[id].label}
                            </button>
                        );
                    })}
                </div>
            </div>

            <div className="px-2 pt-3 sm:px-4">
                <div ref={frame} className="relative w-full" style={{ minHeight: HEIGHT }}>
                    {ready && (
                        <svg
                            width={width}
                            height={HEIGHT}
                            role="img"
                            aria-labelledby="chart-desc"
                            className="block overflow-visible"
                        >
                            <desc id="chart-desc">
                                Trésorerie prévue de fin de semaine sur 13 semaines pour quatre scénarios,
                                avec le coussin minimum. Les valeurs sont détaillées dans le tableau sous le
                                graphique.
                            </desc>
                            {ticks.map((t) => (
                                <g key={t}>
                                    <line
                                        x1={PAD.left}
                                        x2={width - PAD.right}
                                        y1={y(t)}
                                        y2={y(t)}
                                        stroke="var(--line)"
                                        strokeWidth={1}
                                    />
                                    <text
                                        x={PAD.left - 10}
                                        y={y(t)}
                                        dy="0.32em"
                                        textAnchor="end"
                                        className="figure fill-ink-faint text-[11px]"
                                    >
                                        {(t / 1e6).toLocaleString("fr-FR")} M€
                                    </text>
                                </g>
                            ))}

                            <rect
                                data-band
                                x={0}
                                y={PAD.top}
                                width={colW}
                                height={plotH}
                                fill="var(--mist)"
                                opacity={0.28}
                                rx={10}
                            />

                            {buffer !== null && (
                                <g data-buffer>
                                    <line
                                        x1={PAD.left}
                                        x2={width - PAD.right}
                                        y1={y(buffer)}
                                        y2={y(buffer)}
                                        stroke="var(--buffer)"
                                        strokeWidth={1.5}
                                        strokeDasharray="6 5"
                                    />
                                    <text
                                        x={width - PAD.right}
                                        y={y(buffer) - 7}
                                        textAnchor="end"
                                        className="fill-buffer text-[11px] font-medium"
                                    >
                                        Coussin minimum {eurCompact(buffer)}
                                    </text>
                                </g>
                            )}

                            <defs>
                                <linearGradient id="base-area" x1="0" y1="0" x2="0" y2="1">
                                    <stop offset="0" stopColor="var(--scenario-base)" stopOpacity={0.16} />
                                    <stop offset="1" stopColor="var(--scenario-base)" stopOpacity={0} />
                                </linearGradient>
                            </defs>
                            {baseSeries && (
                                <path
                                    data-area
                                    d={`${path(baseSeries.points)}L${x(weeks.length).toFixed(1)},${PAD.top + plotH}L${x(0).toFixed(1)},${PAD.top + plotH}Z`}
                                    fill="url(#base-area)"
                                />
                            )}

                            {series
                                .filter((s) => !hidden.has(s.id))
                                .sort((a) => (a.id === focus ? 1 : -1))
                                .map((s) => {
                                    const isFocus = s.id === focus;
                                    return (
                                        <path
                                            key={s.id}
                                            d={path(s.points)}
                                            fill="none"
                                            stroke={SCENARIOS[s.id].color}
                                            strokeWidth={s.id === "base" ? 2.75 : isFocus ? 2.25 : 1.6}
                                            strokeOpacity={isFocus || s.id === "base" ? 1 : 0.8}
                                            strokeLinejoin="round"
                                            strokeLinecap="round"
                                            data-line={s.id === "base" ? "base" : undefined}
                                            data-line-alt={s.id === "base" ? undefined : ""}
                                            className="transition-[stroke-opacity,stroke-width] duration-200"
                                        />
                                    );
                                })}

                            {series
                                .filter((s) => s.id === focus)
                                .flatMap((s) =>
                                    s.points.map((v, i) => (
                                        <circle
                                            key={`${s.id}-${i}`}
                                            data-dot
                                            cx={x(i)}
                                            cy={y(v)}
                                            r={i === selectedWeek ? 5 : 3}
                                            fill={
                                                i === selectedWeek ? SCENARIOS[s.id].color : "var(--surface)"
                                            }
                                            stroke={SCENARIOS[s.id].color}
                                            strokeWidth={2}
                                        />
                                    )),
                                )}

                            {weeks.map((w, i) =>
                                i % labelStep !== 0 && w.week !== selectedWeek ? null : (
                                    <text
                                        key={w.week}
                                        x={x(i) + colW / 2}
                                        y={HEIGHT - 10}
                                        textAnchor="middle"
                                        className={`text-[11px] ${w.week === selectedWeek ? "fill-ink font-medium" : "fill-ink-faint"}`}
                                    >
                                        {dateShort(w.week_start)}
                                    </text>
                                ),
                            )}
                        </svg>
                    )}

                    {ready && (
                        <>
                            {/* Native buttons over each week column: keyboard and screen-reader friendly. */}
                            <div
                                className="absolute flex"
                                style={{ left: PAD.left, top: PAD.top, width: plotW, height: plotH }}
                                onMouseLeave={() => setHoverWeek(null)}
                            >
                                {weeks.map((w) => (
                                    <button
                                        key={w.week}
                                        type="button"
                                        data-week-button={w.week}
                                        aria-pressed={w.week === selectedWeek}
                                        aria-label={`Semaine ${w.week}, du ${dateShort(w.week_start)} : ${eurCompact(w.closing[focus])} dans le ${SCENARIOS[focus].label.toLowerCase()}`}
                                        tabIndex={w.week === selectedWeek ? 0 : -1}
                                        onClick={() => setSelectedWeek(w.week)}
                                        onMouseEnter={() => setHoverWeek(w.week)}
                                        onFocus={() => setHoverWeek(w.week)}
                                        onBlur={() => setHoverWeek(null)}
                                        onKeyDown={(e) => onKey(e, w.week)}
                                        className="h-full flex-1 cursor-pointer rounded-md hover:bg-ink/[0.04] focus-visible:outline-offset-[-2px]"
                                    />
                                ))}
                            </div>

                            {tipWeek && hoverWeek !== null && (
                                <div
                                    role="status"
                                    className="pointer-events-none absolute top-2 z-10 w-56 rounded-[var(--radius-control)] border border-line bg-surface px-3 py-2.5 text-xs shadow-[0_6px_20px_-8px_rgb(19_38_43_/_0.25)]"
                                    style={{
                                        left: Math.min(
                                            Math.max(x(tipWeek.week - 1) + colW / 2 - 112, 0),
                                            width - 224,
                                        ),
                                    }}
                                >
                                    <p className="font-medium text-ink">
                                        Semaine {tipWeek.week}, du {dateShort(tipWeek.week_start)} au{" "}
                                        {dateShort(tipWeek.week_end)}
                                    </p>
                                    <ul className="mt-1.5 space-y-1">
                                        {ORDER.filter((id) => !hidden.has(id)).map((id) => (
                                            <li key={id} className="flex items-center justify-between gap-3">
                                                <span className="flex items-center gap-1.5 text-ink-muted">
                                                    <span
                                                        aria-hidden
                                                        className="size-2 rounded-full"
                                                        style={{ background: SCENARIOS[id].color }}
                                                    />
                                                    {SCENARIOS[id].label}
                                                </span>
                                                <span className="figure font-medium text-ink">
                                                    {eurCompact(tipWeek.closing[id])}
                                                </span>
                                            </li>
                                        ))}
                                    </ul>
                                </div>
                            )}
                        </>
                    )}
                </div>
            </div>

            <div className="mt-2 grid gap-px overflow-hidden rounded-b-[var(--radius-panel)] border-t border-line bg-line lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
                <WeekBreakdown data={data} week={selectedWeek} scenario={focus} />
                <ScenarioList
                    data={data}
                    focus={focus}
                    hidden={hidden}
                    onFocus={(id) => {
                        setFocus(id);
                        if (hidden.has(id)) toggle(id);
                    }}
                />
            </div>

            <table className="sr-only">
                <caption>Trésorerie prévue de fin de semaine par scénario</caption>
                <thead>
                    <tr>
                        <th scope="col">Semaine</th>
                        {ORDER.map((id) => (
                            <th key={id} scope="col">
                                {SCENARIOS[id].label}
                            </th>
                        ))}
                    </tr>
                </thead>
                <tbody>
                    {weeks.map((w) => (
                        <tr key={w.week}>
                            <th scope="row">Semaine du {dateShort(w.week_start)}</th>
                            {ORDER.map((id) => (
                                <td key={id}>{eurCompact(w.closing[id])}</td>
                            ))}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}
