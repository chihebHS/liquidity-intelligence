"use client";

import { type RefObject, useLayoutEffect, useState } from "react";

/**
 * Width of an element, kept up to date on resize, so charts render at their real pixel
 * size. ``null`` until measured: callers reserve the space instead of drawing at a guessed
 * width (which would flash and overflow on small screens).
 */
export function useWidth(ref: RefObject<HTMLElement | null>): number | null {
    const [width, setWidth] = useState<number | null>(null);
    useLayoutEffect(() => {
        const el = ref.current;
        if (!el) return;
        const update = () => setWidth(Math.max(280, Math.round(el.getBoundingClientRect().width)));
        update();
        const observer = new ResizeObserver(update);
        observer.observe(el);
        return () => observer.disconnect();
    }, [ref]);
    return width;
}
