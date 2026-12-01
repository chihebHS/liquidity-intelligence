import { eurCompact, pct } from "@/lib/format";
import type { Aging } from "@/lib/types";

const BUCKETS: { key: keyof Aging; label: string; color: string }[] = [
    { key: "not_due", label: "Non échu", color: "var(--steel)" },
    { key: "d01_30", label: "Échu de 1 à 30 jours", color: "var(--sky)" },
    { key: "d31_60", label: "31 à 60 jours", color: "var(--mist)" },
    { key: "d61_90", label: "61 à 90 jours", color: "var(--sunrise)" },
    { key: "d90_plus", label: "Plus de 90 jours", color: "var(--sunrise-ink)" },
];

/** Total receivables on one bar, split by age: the further right, the harder to collect. */
export function AgingBar({ aging }: { aging: Aging }) {
    const total = BUCKETS.reduce((s, b) => s + aging[b.key], 0);
    const overdue = total - aging.not_due;

    return (
        <section
            aria-labelledby="aging-title"
            className="dawn rounded-[var(--radius-panel)] px-6 py-8 shadow-[var(--shadow-float)] sm:px-9"
        >
            <h2 id="aging-title" className="text-sm text-ink-muted">
                Créances clients ouvertes
            </h2>
            <p className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-2">
                <span className="figure text-[clamp(2.5rem,5vw,4rem)] font-semibold leading-none tracking-[-0.035em] text-ink">
                    {eurCompact(total)}
                </span>
                <span className="text-[16px] text-ink-muted">
                    dont{" "}
                    <strong className="figure font-semibold text-sunrise-ink">{eurCompact(overdue)}</strong>{" "}
                    échus ({pct(overdue / total)})
                </span>
            </p>

            <div
                className="mt-7 flex h-4 overflow-hidden rounded-full bg-white/60 ring-1 ring-line"
                role="img"
                aria-label={BUCKETS.map((b) => `${b.label} : ${eurCompact(aging[b.key])}`).join(", ")}
            >
                {BUCKETS.map((b) => (
                    <span
                        key={b.key}
                        className="h-full border-r-2 border-white/80 last:border-r-0"
                        style={{ width: `${(aging[b.key] / total) * 100}%`, background: b.color }}
                    />
                ))}
            </div>

            <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3 lg:grid-cols-5">
                {BUCKETS.map((b) => (
                    <div key={b.key}>
                        <dt className="flex items-center gap-2 text-xs text-ink-muted">
                            <span
                                aria-hidden
                                className="size-2.5 rounded-full"
                                style={{ background: b.color }}
                            />
                            {b.label}
                        </dt>
                        <dd className="figure mt-1 text-lg font-semibold text-ink">
                            {eurCompact(aging[b.key])}
                        </dd>
                        <dd className="figure text-xs text-ink-faint">{pct(aging[b.key] / total)}</dd>
                    </div>
                ))}
            </dl>
        </section>
    );
}
