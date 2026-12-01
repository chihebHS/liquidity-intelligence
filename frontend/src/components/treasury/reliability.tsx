import { eurCompact, pct } from "@/lib/format";
import type { ReliabilityRow } from "@/lib/types";

/** How far to trust the forecast, measured on past dates with only what was known then. */
export function Reliability({ rows }: { rows: ReliabilityRow[] }) {
    const model = rows.find((r) => r.model === "seasonal");
    const naive = rows.find((r) => r.model === "naive");
    if (!model) return null;
    const optimistic = model.bias_w13_eur > 0;

    return (
        <section
            aria-labelledby="reliability-title"
            className="grid gap-6 rounded-[var(--radius-panel)] bg-surface shadow-[var(--shadow-float)] px-5 py-5 sm:px-6 md:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]"
        >
            <div>
                <h2 id="reliability-title" className="text-base font-semibold tracking-[-0.01em] text-ink">
                    Fiabilité de la prévision
                </h2>
                <p className="mt-1 max-w-[60ch] text-sm leading-relaxed text-ink-muted">
                    La méthode a été rejouée sur {model.origins} dates passées, avec les seules données
                    connues à chaque date, puis comparée au relevé bancaire réel.{" "}
                    {optimistic
                        ? `Elle surestime en moyenne la trésorerie de fin de période de ${eurCompact(model.bias_w13_eur)} : gardez cette marge en tête.`
                        : `Elle sous-estime en moyenne la trésorerie de fin de période de ${eurCompact(-model.bias_w13_eur)}.`}
                </p>
            </div>
            <dl className="grid grid-cols-2 gap-4 self-center">
                <div>
                    <dt className="text-xs text-ink-muted">Erreur sur les encaissements</dt>
                    <dd className="figure mt-0.5 text-2xl font-semibold text-ink">
                        {pct(model.receipts_wape)}
                    </dd>
                    {naive && (
                        <dd className="text-xs text-ink-faint">
                            {pct(naive.receipts_wape)} pour une moyenne simple
                        </dd>
                    )}
                </div>
                <div>
                    <dt className="text-xs text-ink-muted">Erreur sur la trésorerie à 13 semaines</dt>
                    <dd className="figure mt-0.5 text-2xl font-semibold text-ink">
                        {pct(model.cash_ape_w13)}
                    </dd>
                    {naive && (
                        <dd className="text-xs text-ink-faint">
                            {pct(naive.cash_ape_w13)} pour une moyenne simple
                        </dd>
                    )}
                </div>
            </dl>
        </section>
    );
}
