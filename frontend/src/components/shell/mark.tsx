import { useId } from "react";

/**
 * Product mark: an arch over a horizon line, a gateway to the cash ahead. Filled with the
 * dawn gradient so the brand carries the same navy-to-sunrise mood as the hero.
 */
export function Mark({ className }: { className?: string }) {
    // One gradient id per instance: a gradient defined inside a hidden copy of the mark
    // (desktop sidebar on mobile) would not render for the visible one.
    const gradient = `mark-dawn-${useId().replace(/:/g, "")}`;
    return (
        <svg viewBox="0 0 32 32" className={className} role="img" aria-label="Liquidity Intelligence">
            <defs>
                <linearGradient id={gradient} x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0" stopColor="#0a265b" />
                    <stop offset="0.6" stopColor="#1b6393" />
                    <stop offset="1" stopColor="#d57833" />
                </linearGradient>
            </defs>
            <rect width="32" height="32" rx="9" fill={`url(#${gradient})`} />
            <path
                d="M9 23V16a7 7 0 0 1 14 0v7"
                fill="none"
                stroke="#ffffff"
                strokeWidth="2.4"
                strokeLinecap="round"
            />
            <path
                d="M7 23.5h18"
                stroke="#ffffff"
                strokeOpacity="0.7"
                strokeWidth="1.6"
                strokeLinecap="round"
            />
        </svg>
    );
}
