/** Loading placeholder with the usual page proportions, so nothing jumps when data arrives. */
export function PageSkeleton({ label, blocks = [180, 340, 260] }: { label: string; blocks?: number[] }) {
    return (
        <div className="mx-auto w-full max-w-[1240px] px-4 py-8 sm:px-6 lg:px-10 lg:py-10" aria-busy="true">
            <p className="sr-only">{label}</p>
            <div className="mb-8 h-10 w-64 animate-pulse rounded-md bg-surface-sunk" />
            <div className="space-y-6">
                {blocks.map((h, i) => (
                    <div
                        key={i}
                        className="animate-pulse rounded-[var(--radius-panel)] bg-surface-sunk"
                        style={{ height: h }}
                    />
                ))}
            </div>
        </div>
    );
}
