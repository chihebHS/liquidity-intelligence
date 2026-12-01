"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { useRef } from "react";

import { eurCompact } from "@/lib/format";

gsap.registerPlugin(useGSAP);

/**
 * Counts from last month's value to today's: the motion shows the month's change,
 * not a meaningless climb from zero. The final value is server-rendered, so the figure
 * is correct without JavaScript and for screen readers.
 */
export function AnimatedFigure({
    value,
    from,
    className,
}: {
    value: number;
    from: number;
    className?: string;
}) {
    const el = useRef<HTMLSpanElement>(null);

    useGSAP(
        () => {
            const mm = gsap.matchMedia();
            mm.add("(prefers-reduced-motion: no-preference)", () => {
                const state = { v: from };
                gsap.to(state, {
                    v: value,
                    duration: 1.1,
                    ease: "power3.out",
                    delay: 0.1,
                    onUpdate: () => {
                        if (el.current) el.current.textContent = eurCompact(state.v);
                    },
                });
            });
            return () => mm.revert();
        },
        { dependencies: [value, from] },
    );

    return (
        <span ref={el} className={className} aria-live="off">
            {eurCompact(value)}
        </span>
    );
}
