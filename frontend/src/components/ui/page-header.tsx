import type { ReactNode } from "react";

/** Page title in the house style: a plain word, then a few words in italic serif. */
export function PageHeader({ title, accent, aside }: { title: string; accent?: string; aside?: ReactNode }) {
    return (
        <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
            <h1 className="text-[clamp(1.75rem,3vw,2.375rem)] font-semibold tracking-[-0.03em] text-ink">
                {title}
                {accent && (
                    <>
                        {" "}
                        <span className="font-serif font-normal italic text-ink-muted">{accent}</span>
                    </>
                )}
            </h1>
            {aside && <div className="text-sm text-ink-muted">{aside}</div>}
        </header>
    );
}

/** The page frame shared by every screen. */
export function PageFrame({ children }: { children: ReactNode }) {
    return (
        <div className="mx-auto w-full max-w-[1240px] px-4 py-8 sm:px-6 lg:px-10 lg:py-10">{children}</div>
    );
}
