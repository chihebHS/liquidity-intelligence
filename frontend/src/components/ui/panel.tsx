import type { ReactNode } from "react";

/** A white floating card with a titled section. */
export function Panel({
    id,
    title,
    description,
    actions,
    children,
    className = "",
    flush = false,
}: {
    id: string;
    title: string;
    description?: ReactNode;
    actions?: ReactNode;
    children: ReactNode;
    className?: string;
    /** Let the content (a wide table) run edge to edge; only the heading keeps its padding. */
    flush?: boolean;
}) {
    const pad = "px-5 sm:px-6";
    return (
        <section
            aria-labelledby={id}
            className={`min-w-0 rounded-[var(--radius-panel)] bg-surface py-5 shadow-[var(--shadow-float)] sm:py-6 ${flush ? "" : pad} ${className}`}
        >
            <div className={`mb-4 flex flex-wrap items-start justify-between gap-3 ${flush ? pad : ""}`}>
                <div className="min-w-0">
                    <h2 id={id} className="text-base font-semibold tracking-[-0.01em] text-ink">
                        {title}
                    </h2>
                    {description && (
                        <p className="mt-1 max-w-[68ch] text-sm leading-relaxed text-ink-muted">
                            {description}
                        </p>
                    )}
                </div>
                {actions}
            </div>
            {children}
        </section>
    );
}
