/** Skeleton with the page's real proportions, so nothing jumps when data arrives. */
export default function Loading() {
    return (
        <div className="mx-auto w-full max-w-[1240px] px-4 py-8 sm:px-6 lg:px-10 lg:py-10" aria-busy="true">
            <p className="sr-only">Chargement de la trésorerie</p>
            <div className="mb-8 h-10 w-48 animate-pulse rounded-md bg-surface-sunk" />
            <div className="grid gap-8 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
                <div className="space-y-4">
                    <div className="h-4 w-56 animate-pulse rounded bg-surface-sunk" />
                    <div className="h-16 w-72 animate-pulse rounded-md bg-surface-sunk" />
                    <div className="h-16 w-full max-w-xl animate-pulse rounded-md bg-surface-sunk" />
                </div>
                <div className="h-48 animate-pulse rounded-[var(--radius-panel)] bg-surface-sunk" />
            </div>
            <div className="mt-8 h-[520px] animate-pulse rounded-[var(--radius-panel)] bg-surface-sunk" />
        </div>
    );
}
