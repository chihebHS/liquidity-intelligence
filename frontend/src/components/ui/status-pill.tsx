import { CircleAlert, CircleCheck, CircleDashed } from "lucide-react";

const TONES = {
    ok: { icon: CircleCheck, className: "bg-ledger-tint text-steel" },
    warn: { icon: CircleAlert, className: "bg-sunrise-tint text-sunrise-ink" },
    neutral: { icon: CircleDashed, className: "bg-surface-sunk text-ink-muted" },
} as const;

/** A short status with an icon, so meaning never relies on color alone. */
export function StatusPill({ tone, children }: { tone: keyof typeof TONES; children: React.ReactNode }) {
    const { icon: Icon, className } = TONES[tone];
    return (
        <span
            className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ${className}`}
        >
            <Icon aria-hidden className="size-3.5" />
            {children}
        </span>
    );
}
