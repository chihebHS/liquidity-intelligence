import { AnimatedFigure } from "@/components/treasury/animated-figure";
import { dateLong, dateShort, days, eurCompact, eurSigned, SCENARIOS } from "@/lib/format";
import type { TreasuryData } from "@/lib/types";

/**
 * The signature moment of the page: today's cash on the dawn gradient (mist blue warming
 * towards a soft sunrise where the horizon starts), with the key facts on a
 * white card floating over it.
 */
export function TreasuryHero({ data }: { data: TreasuryData }) {
    const { position, forecast } = data;
    const base = forecast.scenarios.find((s) => s.scenario === "base");
    const worst = [...forecast.scenarios].sort((a, b) => a.ending_cash_eur - b.ending_cash_eur)[0];
    const lowWeek = forecast.weeks.find((w) => w.week === base?.min_cash_week);
    const buffer = forecast.cash_buffer_eur;
    const breaches = forecast.scenarios.reduce((n, s) => n + s.weeks_below_buffer, 0);
    const change = position.cash_eur - position.previous.cash_eur;
    const dsoChange = position.dso_days - position.previous.dso_days;

    return (
        <section
            aria-labelledby="hero-title"
            className="dawn relative overflow-hidden rounded-[var(--radius-panel)] px-6 py-8 text-ink shadow-[var(--shadow-float)] sm:px-9 sm:py-10"
        >
            <div className="relative grid gap-8 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] xl:items-center xl:gap-10">
                <div>
                    <h2 id="hero-title" className="text-sm text-ink-muted">
                        Trésorerie disponible au {dateLong(position.period_end)}
                    </h2>
                    <p className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-2">
                        <AnimatedFigure
                            value={position.cash_eur}
                            from={position.previous.cash_eur}
                            className="figure text-[clamp(2.75rem,6vw,4.75rem)] font-semibold leading-none tracking-[-0.035em]"
                        />
                        <span className="figure rounded-full bg-white/70 px-3 py-1 text-sm font-semibold text-steel ring-1 ring-line">
                            {eurSigned(change)} sur un mois
                        </span>
                    </p>
                    {base && lowWeek && worst && (
                        <p className="mt-6 max-w-[56ch] text-[16px] leading-relaxed text-ink-muted">
                            Dans le scénario de base, elle descend à{" "}
                            <strong className="figure font-semibold text-ink">
                                {eurCompact(base.min_closing_cash_eur)}
                            </strong>{" "}
                            la semaine du {dateShort(lowWeek.week_start)}, puis termine la période à{" "}
                            <strong className="figure font-semibold text-ink">
                                {eurCompact(base.ending_cash_eur)}
                            </strong>
                            . Le scénario le plus dur, {SCENARIOS[worst.scenario].label.toLowerCase()}, la
                            ramène à{" "}
                            <strong className="figure font-semibold text-ink">
                                {eurCompact(worst.ending_cash_eur)}
                            </strong>
                            {buffer !== null && (
                                <>
                                    {" "}
                                    {breaches === 0
                                        ? `: le coussin de ${eurCompact(buffer)} n'est franchi dans aucun cas.`
                                        : `: le coussin de ${eurCompact(buffer)} est franchi ${breaches} semaine${breaches > 1 ? "s" : ""}.`}
                                </>
                            )}
                        </p>
                    )}
                </div>

                <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-[var(--radius-control)] bg-line text-ink shadow-[0_18px_40px_-22px_rgb(10_38_91_/_0.35)] md:grid-cols-4 xl:grid-cols-2">
                    <Fact
                        term="Liquidité totale"
                        value={eurCompact(position.total_liquidity_eur)}
                        note={`dont ${eurCompact(position.rcf_undrawn_eur)} de ligne de crédit non tirée`}
                    />
                    <Fact
                        term="Dette nette"
                        value={eurCompact(position.net_debt_eur)}
                        note={position.net_debt_eur < 0 ? "trésorerie nette positive" : "endettement net"}
                    />
                    <Fact
                        term="DSO"
                        value={days(position.dso_days)}
                        note={`${dsoChange >= 0 ? "+" : "−"}${days(Math.abs(dsoChange))} sur un mois`}
                        tone={dsoChange > 0 ? "warn" : "ok"}
                    />
                    <Fact
                        term="Couverture"
                        value={`${position.liquidity_cover_months.toLocaleString("fr-FR", { maximumFractionDigits: 1 })} mois`}
                        note="de sorties d'exploitation"
                    />
                </dl>
            </div>
        </section>
    );
}

function Fact({
    term,
    value,
    note,
    tone,
}: {
    term: string;
    value: string;
    note: string;
    tone?: "ok" | "warn";
}) {
    return (
        <div className="bg-surface px-4 py-4">
            <dt className="text-xs text-ink-muted">{term}</dt>
            <dd className="figure mt-1 whitespace-nowrap text-[22px] font-semibold leading-tight tracking-[-0.02em] text-ink">
                {value}
            </dd>
            <dd className={`mt-1 text-xs ${tone === "warn" ? "text-sunrise-ink" : "text-ink-muted"}`}>
                {note}
            </dd>
        </div>
    );
}
