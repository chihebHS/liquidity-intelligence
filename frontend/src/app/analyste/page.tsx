import { KeyRound } from "lucide-react";
import type { Metadata } from "next";

import { AnalystChat } from "@/components/analyst/analyst-chat";
import { PageFrame, PageHeader } from "@/components/ui/page-header";
import { getAnalystEnabled } from "@/lib/api";

export const metadata: Metadata = {
    title: "Analyste",
    description: "Questions en langage courant, réponses calculées en SQL sur les marts et vérifiées.",
};

export default async function AnalystPage() {
    const enabled = await getAnalystEnabled();

    return (
        <PageFrame>
            <PageHeader title="Analyste" accent="financier" />
            <p className="-mt-3 mb-8 max-w-[64ch] text-[15px] leading-relaxed text-ink-muted">
                Posez une question en français. L&apos;agent écrit une requête SQL en lecture seule sur les
                données consolidées, lit le résultat et vérifie chaque chiffre de sa réponse avant de vous la
                donner.
            </p>
            {enabled ? (
                <AnalystChat />
            ) : (
                <div className="max-w-xl rounded-[var(--radius-panel)] bg-surface px-6 py-7 shadow-[var(--shadow-float)]">
                    <KeyRound aria-hidden className="size-6 text-steel" />
                    <h2 className="mt-3 text-lg font-semibold text-ink">L&apos;agent est désactivé</h2>
                    <p className="mt-2 text-sm leading-relaxed text-ink-muted">
                        Aucune clé de modèle de langage n&apos;est configurée. Ajoutez{" "}
                        <code className="text-ink">LIQ_LLM__API_KEY</code> (clé Groq gratuite) au fichier{" "}
                        <code className="text-ink">.env</code>, puis relancez l&apos;API.
                    </p>
                </div>
            )}
        </PageFrame>
    );
}
