import type { Metadata } from "next";

import { PageFrame, PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { StatusPill } from "@/components/ui/status-pill";
import { getOperations } from "@/lib/api";
import { dateTime, integer, seconds } from "@/lib/format";
import type { EvalRun } from "@/lib/types";

export const metadata: Metadata = {
    title: "Qualité et opérations",
    description: "Évaluation des agents, exécutions d'ingestion, règles de qualité et activité des agents.",
};

const MODES: Record<string, string> = {
    replay: "rejeu hors ligne",
    record: "appels réels enregistrés",
    live: "appels réels",
};

const AGENTS: Record<string, string> = {
    sql_analyst: "Analyste",
    sql_analyst_ui: "Analyste (interface)",
    forecaster: "Note de trésorerie",
};

const AGENT_STATUS: Record<string, string> = {
    answered: "Répondu",
    drafted: "Rédigée",
    refused: "Refusé",
    unanswerable: "Hors périmètre",
    failed: "Échec",
};

const share = (v: number | undefined) =>
    v === undefined ? "–" : `${Math.round(v * 100).toLocaleString("fr-FR")} %`;

function Evaluation({ runs }: { runs: EvalRun[] }) {
    const last = runs[0];
    if (!last) {
        return (
            <Panel id="eval-title" title="Évaluation des agents">
                <p className="text-sm text-ink-muted">
                    Aucune évaluation enregistrée. Lancez{" "}
                    <code className="text-ink">uv run liquidity eval --gate</code>.
                </p>
            </Panel>
        );
    }
    const m = last.metrics;
    const facts = [
        { term: "Requêtes SQL exactes", value: share(m.execution_accuracy) },
        { term: "Réponses aux chiffres vérifiés", value: share(m.grounded_rate) },
        {
            term: "Fidélité notée par un juge",
            value:
                m.judge_faithfulness_avg === undefined
                    ? "–"
                    : `${m.judge_faithfulness_avg.toLocaleString("fr-FR")} / 5`,
        },
        {
            term: "Questions pièges refusées",
            value: share(m.refuse_pass_rate),
        },
    ];

    return (
        <section
            aria-labelledby="eval-title"
            className="dawn rounded-[var(--radius-panel)] px-6 py-8 shadow-[var(--shadow-float)] sm:px-9"
        >
            <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)] xl:items-center">
                <div>
                    <h2 id="eval-title" className="text-sm text-ink-muted">
                        Évaluation des agents, le {dateTime(last.created_at)} ({MODES[last.mode] ?? last.mode}
                        )
                    </h2>
                    <p className="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-2">
                        <span className="figure text-[clamp(2.5rem,5vw,4rem)] font-semibold leading-none tracking-[-0.035em] text-ink">
                            {m.passed ?? "–"}
                            <span className="text-ink-faint">/{m.items ?? "–"}</span>
                        </span>
                        {last.passed ? (
                            <StatusPill tone="ok">Seuil de qualité franchi</StatusPill>
                        ) : (
                            <StatusPill tone="warn">Sous le seuil de qualité</StatusPill>
                        )}
                    </p>
                    <p className="mt-4 max-w-[52ch] text-[15px] leading-relaxed text-ink-muted">
                        Questions de référence réussies. Chaque réponse est comparée au résultat attendu ; la
                        publication est bloquée si un seuil n&apos;est pas atteint.
                    </p>
                </div>
                <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-[var(--radius-control)] bg-line shadow-[0_18px_40px_-22px_rgb(10_38_91_/_0.35)]">
                    {facts.map((f) => (
                        <div key={f.term} className="bg-surface px-4 py-4">
                            <dt className="text-xs text-ink-muted">{f.term}</dt>
                            <dd className="figure mt-1 text-[22px] font-semibold tracking-[-0.02em] text-ink">
                                {f.value}
                            </dd>
                        </div>
                    ))}
                </dl>
            </div>
            {runs.length > 1 && (
                <details className="group mt-6">
                    <summary className="inline-flex min-h-11 cursor-pointer items-center text-sm font-medium text-steel">
                        Évaluations précédentes ({runs.length - 1})
                    </summary>
                    <ul className="mt-2 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                        {runs.slice(1).map((r) => (
                            <li
                                key={r.created_at + r.mode}
                                className="flex items-center justify-between gap-3 rounded-[var(--radius-control)] bg-white/70 px-3 py-2 text-sm ring-1 ring-line"
                            >
                                <span className="text-ink-muted">
                                    {dateTime(r.created_at)}
                                    <span className="block text-xs text-ink-faint">
                                        {MODES[r.mode] ?? r.mode}
                                    </span>
                                </span>
                                <span className="figure font-semibold text-ink">
                                    {r.metrics.passed}/{r.metrics.items}
                                </span>
                            </li>
                        ))}
                    </ul>
                </details>
            )}
        </section>
    );
}

const th = "px-3 py-2.5 font-medium first:pl-5 last:pr-5 sm:first:pl-6 sm:last:pr-6";
const td = "px-3 py-3 first:pl-5 last:pr-5 sm:first:pl-6 sm:last:pr-6";

export default async function OperationsPage() {
    const data = await getOperations();
    const failedRuns = data.ingestion_runs.filter((r) => r.status !== "succeeded").length;

    return (
        <PageFrame>
            <PageHeader title="Qualité" accent="et opérations" />

            <div className="space-y-6">
                <Evaluation runs={data.evaluations} />

                <Panel
                    id="ingestion-title"
                    title="Exécutions d'ingestion"
                    description={
                        data.ingestion_runs.length
                            ? `${data.ingestion_runs.length} dernières exécutions, dont ${failedRuns} en échec. Les lignes invalides sont mises en quarantaine, jamais chargées.`
                            : "Aucune exécution enregistrée."
                    }
                    flush
                >
                    {data.ingestion_runs.length > 0 && (
                        <div className="overflow-x-auto">
                            <table className="figure w-full min-w-[820px] text-left text-sm">
                                <thead className="border-y border-line bg-surface-sunk/60 text-xs text-ink-muted">
                                    <tr>
                                        <th scope="col" className={th}>
                                            Début
                                        </th>
                                        <th scope="col" className={th}>
                                            Source
                                        </th>
                                        <th scope="col" className={th}>
                                            Statut
                                        </th>
                                        <th scope="col" className={`${th} text-right`}>
                                            Lues
                                        </th>
                                        <th scope="col" className={`${th} text-right`}>
                                            Valides
                                        </th>
                                        <th scope="col" className={`${th} text-right`}>
                                            Quarantaine
                                        </th>
                                        <th scope="col" className={th}>
                                            Message
                                        </th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {data.ingestion_runs.map((r, i) => (
                                        <tr key={i} className="border-b border-line last:border-b-0">
                                            <td className={`${td} whitespace-nowrap text-ink-muted`}>
                                                {dateTime(r.started_at)}
                                            </td>
                                            <td className={td}>
                                                <span className="font-semibold text-ink">{r.source}</span>
                                                <span className="block text-xs text-ink-faint">
                                                    {r.pipeline}
                                                </span>
                                            </td>
                                            <td className={td}>
                                                {r.status === "succeeded" ? (
                                                    <StatusPill tone="ok">Réussie</StatusPill>
                                                ) : r.status === "failed" ? (
                                                    <StatusPill tone="warn">Échec</StatusPill>
                                                ) : (
                                                    <StatusPill tone="neutral">{r.status}</StatusPill>
                                                )}
                                            </td>
                                            <td className={`${td} text-right text-ink`}>
                                                {integer(r.rows_in)}
                                            </td>
                                            <td className={`${td} text-right text-ink`}>
                                                {integer(r.rows_valid)}
                                            </td>
                                            <td
                                                className={`${td} text-right ${r.rows_quarantined ? "text-sunrise-ink" : "text-ink-faint"}`}
                                            >
                                                {integer(r.rows_quarantined)}
                                            </td>
                                            <td className={`${td} max-w-[320px] text-xs text-ink-muted`}>
                                                <span className="line-clamp-2" title={r.message ?? undefined}>
                                                    {r.message ?? "–"}
                                                </span>
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                </Panel>

                <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
                    <Panel
                        id="dq-title"
                        title="Règles de qualité en échec"
                        description="Contrôles des contrats de données lors de l'ingestion."
                    >
                        {data.dq_results.length ? (
                            <ul className="divide-y divide-line">
                                {data.dq_results.map((d, i) => (
                                    <li
                                        key={i}
                                        className="flex items-start justify-between gap-4 py-3 first:pt-0 last:pb-0"
                                    >
                                        <div className="min-w-0">
                                            <p className="truncate font-semibold text-ink">{d.dataset}</p>
                                            <p className="text-xs text-ink-muted">
                                                Règle {d.rule_name}, le {dateTime(d.started_at)}
                                            </p>
                                        </div>
                                        <p className="figure shrink-0 text-right text-sm font-semibold text-sunrise-ink">
                                            {integer(d.failed_rows)}
                                            <span className="block text-xs font-normal text-ink-faint">
                                                lignes
                                            </span>
                                        </p>
                                    </li>
                                ))}
                            </ul>
                        ) : (
                            <p className="text-sm text-ink-muted">Aucune règle en échec.</p>
                        )}
                    </Panel>

                    <Panel
                        id="agents-title"
                        title="Activité des agents"
                        description="Chaque question, réponse et note est journalisée avec sa consommation."
                        flush
                    >
                        {data.agent_runs.length ? (
                            <div className="overflow-x-auto">
                                <table className="figure w-full min-w-[640px] text-left text-sm">
                                    <thead className="border-y border-line bg-surface-sunk/60 text-xs text-ink-muted">
                                        <tr>
                                            <th scope="col" className={th}>
                                                Date
                                            </th>
                                            <th scope="col" className={th}>
                                                Agent
                                            </th>
                                            <th scope="col" className={th}>
                                                Résultat
                                            </th>
                                            <th scope="col" className={`${th} text-right`}>
                                                Tokens
                                            </th>
                                            <th scope="col" className={`${th} text-right`}>
                                                Durée
                                            </th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {data.agent_runs.map((a, i) => (
                                            <tr key={i} className="border-b border-line last:border-b-0">
                                                <td className={`${td} whitespace-nowrap text-ink-muted`}>
                                                    {dateTime(a.created_at)}
                                                </td>
                                                <td className={td}>
                                                    <span className="font-semibold text-ink">
                                                        {AGENTS[a.agent] ?? a.agent}
                                                    </span>
                                                    {a.question && (
                                                        <span
                                                            className="line-clamp-1 block max-w-[280px] text-xs text-ink-faint"
                                                            title={a.question}
                                                        >
                                                            {a.question}
                                                        </span>
                                                    )}
                                                </td>
                                                <td className={td}>
                                                    <StatusPill
                                                        tone={
                                                            a.status === "failed"
                                                                ? "warn"
                                                                : a.grounded
                                                                  ? "ok"
                                                                  : "neutral"
                                                        }
                                                    >
                                                        {AGENT_STATUS[a.status] ?? a.status}
                                                        {a.status !== "failed" &&
                                                            (a.grounded ? ", vérifié" : ", non vérifié")}
                                                    </StatusPill>
                                                </td>
                                                <td className={`${td} text-right text-ink`}>
                                                    {integer(a.tokens)}
                                                </td>
                                                <td className={`${td} whitespace-nowrap text-right text-ink`}>
                                                    {seconds(a.latency_ms)}
                                                </td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        ) : (
                            <p className="px-5 text-sm text-ink-muted sm:px-6">
                                Aucune activité enregistrée.
                            </p>
                        )}
                    </Panel>
                </div>
            </div>
        </PageFrame>
    );
}
