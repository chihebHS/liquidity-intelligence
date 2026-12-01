"use client";

import { RefreshCw } from "lucide-react";
import { useEffect } from "react";

/** Error state for a page: what failed, the API's own explanation, and a way to retry. */
export function RouteError({ title, error, retry }: { title: string; error: unknown; retry: () => void }) {
    useEffect(() => {
        console.error(error);
    }, [error]);

    const message = error instanceof Error ? error.message : "Les données sont indisponibles.";

    return (
        <div className="mx-auto w-full max-w-[1240px] px-4 py-16 sm:px-6 lg:px-10">
            <div
                role="alert"
                className="max-w-xl rounded-[var(--radius-panel)] bg-surface px-6 py-6 shadow-[var(--shadow-float)]"
            >
                <h1 className="text-xl font-semibold text-ink">{title}</h1>
                <p className="mt-2 text-sm leading-relaxed text-ink-muted">{message}</p>
                <button
                    type="button"
                    onClick={() => retry()}
                    className="mt-5 inline-flex min-h-11 items-center gap-2 rounded-[var(--radius-control)] bg-ledger px-4 text-sm font-medium text-on-ledger transition-colors duration-150 hover:bg-ledger-strong"
                >
                    <RefreshCw aria-hidden className="size-4" />
                    Réessayer
                </button>
            </div>
        </div>
    );
}
