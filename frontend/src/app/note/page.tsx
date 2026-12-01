import { FileText } from "lucide-react";
import type { Metadata } from "next";

import { Markdown, headings } from "@/components/ui/markdown";
import { PageFrame, PageHeader } from "@/components/ui/page-header";
import { StatusPill } from "@/components/ui/status-pill";
import { getNote } from "@/lib/api";
import { dateLong, dateTime } from "@/lib/format";

export const metadata: Metadata = {
    title: "Note de trésorerie",
    description: "Note hebdomadaire rédigée par l'agent de prévision, chiffres vérifiés.",
};

export default async function NotePage() {
    const note = await getNote();

    if (!note) {
        return (
            <PageFrame>
                <PageHeader title="Note" accent="de trésorerie" />
                <div className="max-w-xl rounded-[var(--radius-panel)] bg-surface px-6 py-8 shadow-[var(--shadow-float)]">
                    <FileText aria-hidden className="size-6 text-steel" />
                    <h2 className="mt-3 text-lg font-semibold text-ink">
                        Aucune note rédigée pour l&apos;instant
                    </h2>
                    <p className="mt-2 text-sm leading-relaxed text-ink-muted">
                        L&apos;agent de prévision rédige la note à partir de la dernière prévision. Lancez-le
                        depuis le terminal, puis rechargez la page.
                    </p>
                    <pre className="mt-4 overflow-x-auto rounded-[var(--radius-control)] bg-surface-sunk px-4 py-3 text-sm text-ink">
                        <code>uv run liquidity brief</code>
                    </pre>
                </div>
            </PageFrame>
        );
    }

    const toc = headings(note.markdown);

    return (
        <PageFrame>
            <PageHeader
                title="Note"
                accent="de trésorerie"
                aside={note.origin && <>Prévision du {dateLong(note.origin)}</>}
            />

            <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_260px] lg:items-start">
                <article className="min-w-0 rounded-[var(--radius-panel)] bg-surface px-6 py-7 shadow-[var(--shadow-float)] sm:px-10 sm:py-9">
                    <div className="max-w-[72ch]">
                        <Markdown source={note.markdown} />
                    </div>
                </article>

                <aside className="space-y-4 lg:sticky lg:top-6">
                    <div className="rounded-[var(--radius-panel)] bg-surface px-5 py-5 shadow-[var(--shadow-float)]">
                        <dl className="space-y-3 text-sm">
                            <div>
                                <dt className="text-xs text-ink-muted">Rédigée le</dt>
                                <dd className="font-semibold text-ink">{dateTime(note.created_at)}</dd>
                            </div>
                            <div>
                                <dt className="text-xs text-ink-muted">Contrôle des chiffres</dt>
                                <dd className="mt-1">
                                    {note.grounded ? (
                                        <StatusPill tone="ok">Tous retrouvés dans les données</StatusPill>
                                    ) : (
                                        <StatusPill tone="warn">À relire</StatusPill>
                                    )}
                                </dd>
                                {!note.grounded && note.issues && (
                                    <dd className="mt-2 text-xs leading-relaxed text-sunrise-ink">
                                        {note.issues}
                                    </dd>
                                )}
                            </div>
                        </dl>
                        <p className="mt-4 text-xs leading-relaxed text-ink-faint">
                            Chaque montant cité par l&apos;agent est comparé aux tables de prévision et aux
                            marts avant publication.
                        </p>
                    </div>

                    {toc.length > 1 && (
                        <nav
                            aria-label="Sommaire de la note"
                            className="hidden rounded-[var(--radius-panel)] bg-surface px-5 py-5 shadow-[var(--shadow-float)] lg:block"
                        >
                            <p className="text-xs text-ink-muted">Sommaire</p>
                            <ul className="mt-2 space-y-0.5">
                                {toc.map((h) => (
                                    <li key={h.id}>
                                        <a
                                            href={`#${h.id}`}
                                            className="block rounded-md py-1.5 text-sm text-ink-muted hover:text-ink"
                                        >
                                            {h.text}
                                        </a>
                                    </li>
                                ))}
                            </ul>
                        </nav>
                    )}
                </aside>
            </div>
        </PageFrame>
    );
}
