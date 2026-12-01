"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { ArrowUp, ChevronDown, Database, LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState, useTransition } from "react";

import { ask } from "@/app/analyste/actions";
import { Markdown } from "@/components/ui/markdown";
import { StatusPill } from "@/components/ui/status-pill";
import { integer, seconds } from "@/lib/format";
import type { AnalystAnswer } from "@/lib/types";

gsap.registerPlugin(useGSAP);

const EXAMPLES = [
    "Quel est le DSO actuel et son évolution sur 3 mois ?",
    "Quels sont les 3 clients avec le plus de créances en retard ?",
    "Quel est le point bas de trésorerie dans le scénario de base ?",
];

type Turn = { id: number; question: string } & (
    { state: "pending" } | { state: "done"; answer: AnalystAnswer } | { state: "error"; error: string }
);

const STATUS: Record<AnalystAnswer["status"], string> = {
    answered: "Répondu",
    refused: "Question refusée",
    unanswerable: "Hors du périmètre des données",
    failed: "Échec",
};

function cell(v: string | number | boolean | null): string {
    if (v === null) return "–";
    if (typeof v === "number") return v.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
    return String(v);
}

function Elapsed() {
    const [s, setS] = useState(0);
    useEffect(() => {
        const t = setInterval(() => setS((n) => n + 1), 1000);
        return () => clearInterval(t);
    }, []);
    return <span className="figure">{s} s</span>;
}

function AnswerCard({ answer }: { answer: AnalystAnswer }) {
    const answered = answer.status === "answered";
    return (
        <div className="rounded-[var(--radius-panel)] bg-surface px-5 py-5 shadow-[var(--shadow-float)] sm:px-6">
            <Markdown source={answer.answer} compact />
            <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-xs text-ink-faint">
                {answered ? (
                    answer.grounded ? (
                        <StatusPill tone="ok">Chiffres vérifiés dans le résultat</StatusPill>
                    ) : (
                        <StatusPill tone="warn">
                            Chiffres non retrouvés : {answer.ungrounded.join(", ")}
                        </StatusPill>
                    )
                ) : (
                    <StatusPill tone={answer.status === "failed" ? "warn" : "neutral"}>
                        {STATUS[answer.status]}
                    </StatusPill>
                )}
                <span className="figure">
                    {integer(answer.tokens)} tokens, {seconds(answer.latency_ms)}
                </span>
            </div>
            {answer.sql && (
                <details className="group mt-4 border-t border-line pt-3">
                    <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 text-sm font-medium text-steel">
                        <Database aria-hidden className="size-4" />
                        Requête SQL et résultat
                        <ChevronDown
                            aria-hidden
                            className="size-4 transition-transform duration-200 group-open:rotate-180"
                        />
                    </summary>
                    <pre className="mt-2 whitespace-pre-wrap break-words rounded-[var(--radius-control)] bg-surface-sunk px-4 py-3 text-[13px] leading-relaxed text-ink">
                        <code>{answer.sql}</code>
                    </pre>
                    {answer.rows.length > 0 && (
                        <div className="mt-3 overflow-x-auto rounded-[var(--radius-control)] ring-1 ring-line">
                            <table className="figure w-full text-left text-sm">
                                <thead className="bg-surface-sunk text-xs text-ink-muted">
                                    <tr>
                                        {answer.columns.map((c) => (
                                            <th
                                                key={c}
                                                scope="col"
                                                className="whitespace-nowrap px-3 py-2 font-medium"
                                            >
                                                {c}
                                            </th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    {answer.rows.map((r, i) => (
                                        <tr key={i} className="border-t border-line">
                                            {r.map((v, j) => (
                                                <td key={j} className="whitespace-nowrap px-3 py-2 text-ink">
                                                    {cell(v)}
                                                </td>
                                            ))}
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        </div>
                    )}
                    {answer.row_count > answer.rows.length && (
                        <p className="mt-2 text-xs text-ink-faint">
                            {answer.rows.length} premières lignes sur {answer.row_count}.
                        </p>
                    )}
                </details>
            )}
        </div>
    );
}

/** A conversation with the SQL analyst agent; history lives only in this browser tab. */
export function AnalystChat() {
    const [turns, setTurns] = useState<Turn[]>([]);
    const [draft, setDraft] = useState("");
    const [pending, startTransition] = useTransition();
    const list = useRef<HTMLOListElement>(null);
    const nextId = useRef(1);

    // Each new turn eases in where it lands, so the eye follows the conversation.
    useGSAP(
        () => {
            const last = list.current?.lastElementChild;
            if (!last) return;
            const mm = gsap.matchMedia();
            mm.add("(prefers-reduced-motion: no-preference)", () => {
                // A new question brings its bubble and the waiting card; an answer only itself.
                const pendingTurn = turns.at(-1)?.state === "pending";
                gsap.from(last.querySelectorAll(pendingTurn ? "[data-enter]" : '[data-enter="answer"]'), {
                    autoAlpha: 0,
                    y: 12,
                    duration: 0.4,
                    ease: "power2.out",
                    stagger: 0.08,
                });
            });
            last.scrollIntoView({ block: "nearest", behavior: "smooth" });
            return () => mm.revert();
        },
        { dependencies: [turns.length, turns.at(-1)?.state] },
    );

    const submit = (question: string) => {
        const q = question.trim();
        if (q.length < 3 || pending) return;
        const id = nextId.current++;
        setTurns((t) => [...t, { id, question: q, state: "pending" }]);
        setDraft("");
        startTransition(async () => {
            const res = await ask(q);
            setTurns((t) =>
                t.map((turn) =>
                    turn.id !== id
                        ? turn
                        : res.ok
                          ? { id, question: q, state: "done", answer: res.answer }
                          : { id, question: q, state: "error", error: res.error },
                ),
            );
        });
    };

    return (
        <div className="mx-auto max-w-3xl">
            {turns.length === 0 && (
                <div className="mb-6">
                    <p className="text-sm text-ink-muted">Pour commencer, essayez une de ces questions :</p>
                    <ul className="mt-3 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
                        {EXAMPLES.map((e) => (
                            <li key={e}>
                                <button
                                    type="button"
                                    onClick={() => submit(e)}
                                    className="min-h-11 w-full rounded-[var(--radius-control)] bg-surface px-4 py-2 text-left text-sm text-ink shadow-[var(--shadow-float)] ring-1 ring-line transition-colors duration-150 hover:ring-steel"
                                >
                                    {e}
                                </button>
                            </li>
                        ))}
                    </ul>
                </div>
            )}

            <ol ref={list} className="space-y-6" aria-live="polite">
                {turns.map((t) => (
                    <li key={t.id} className="space-y-3">
                        <p
                            data-enter
                            className="ml-auto w-fit max-w-[85%] rounded-[var(--radius-panel)] rounded-br-md bg-ledger px-4 py-2.5 text-[15px] text-on-ledger"
                        >
                            <span className="sr-only">Votre question : </span>
                            {t.question}
                        </p>
                        <div data-enter="answer" key={t.state}>
                            {t.state === "pending" && (
                                <div className="flex items-center gap-3 rounded-[var(--radius-panel)] bg-surface px-5 py-4 text-sm text-ink-muted shadow-[var(--shadow-float)]">
                                    <LoaderCircle
                                        aria-hidden
                                        className="size-4 animate-spin text-steel motion-reduce:animate-none"
                                    />
                                    L&apos;agent choisit les tables, écrit la requête et vérifie ses chiffres…
                                    <span className="ml-auto text-ink-faint">
                                        <Elapsed />
                                    </span>
                                </div>
                            )}
                            {t.state === "done" && <AnswerCard answer={t.answer} />}
                            {t.state === "error" && (
                                <div
                                    role="alert"
                                    className="rounded-[var(--radius-panel)] bg-sunrise-tint px-5 py-4 text-sm text-sunrise-ink"
                                >
                                    {t.error}
                                </div>
                            )}
                        </div>
                    </li>
                ))}
            </ol>

            <form
                onSubmit={(e) => {
                    e.preventDefault();
                    submit(draft);
                }}
                className="sticky bottom-4 mt-6 flex items-end gap-2 rounded-[var(--radius-panel)] bg-surface p-2 shadow-[0_18px_40px_-18px_rgb(10_38_91_/_0.35)] ring-1 ring-line"
            >
                <label htmlFor="question" className="sr-only">
                    Votre question
                </label>
                <textarea
                    id="question"
                    rows={1}
                    value={draft}
                    maxLength={500}
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.shiftKey) {
                            e.preventDefault();
                            submit(draft);
                        }
                    }}
                    placeholder="Posez une question sur la trésorerie, le BFR ou les clients"
                    className="max-h-40 min-h-11 flex-1 resize-none bg-transparent px-3 py-2.5 text-[15px] text-ink placeholder:text-ink-faint focus:outline-none [field-sizing:content]"
                />
                <button
                    type="submit"
                    disabled={pending || draft.trim().length < 3}
                    aria-label="Envoyer la question"
                    className="flex size-11 shrink-0 items-center justify-center rounded-[var(--radius-control)] bg-ledger text-on-ledger transition-colors duration-150 hover:bg-ledger-strong disabled:bg-surface-sunk disabled:text-ink-faint"
                >
                    <ArrowUp aria-hidden className="size-5" />
                </button>
            </form>
            <p className="mt-2 text-center text-xs text-ink-faint">
                Entrée pour envoyer, Maj+Entrée pour aller à la ligne.
            </p>
        </div>
    );
}
