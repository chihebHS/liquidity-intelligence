"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { BarChart3, FileText, Gauge, Menu, MessageSquareText, ShieldAlert, Wallet, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { Mark } from "@/components/shell/mark";

gsap.registerPlugin(useGSAP);

interface NavItem {
    href: string;
    label: string;
    icon: typeof Wallet;
}

const NAV: NavItem[] = [
    { href: "/tresorerie", label: "Trésorerie", icon: Wallet },
    { href: "/bfr", label: "BFR et rentabilité", icon: BarChart3 },
    { href: "/risque", label: "Risque clients", icon: ShieldAlert },
    { href: "/analyste", label: "Analyste", icon: MessageSquareText },
    { href: "/note", label: "Note de trésorerie", icon: FileText },
    { href: "/operations", label: "Qualité et opérations", icon: Gauge },
];

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
    const pathname = usePathname();
    return (
        <ul className="flex flex-col gap-0.5">
            {NAV.map(({ href, label, icon: Icon }) => {
                const active = pathname === href || (href === "/tresorerie" && pathname === "/");
                return (
                    <li key={href}>
                        <Link
                            href={href}
                            onClick={onNavigate}
                            aria-current={active ? "page" : undefined}
                            className={`flex min-h-11 items-center gap-3 rounded-full px-3.5 text-sm transition-colors duration-150 ${
                                active
                                    ? "bg-ledger font-semibold text-on-ledger shadow-[0_6px_16px_-8px_rgb(10_38_91_/_0.6)]"
                                    : "text-ink-muted hover:bg-surface-sunk hover:text-ink"
                            }`}
                        >
                            <Icon aria-hidden className="size-4 shrink-0" />
                            {label}
                        </Link>
                    </li>
                );
            })}
        </ul>
    );
}

function Brand() {
    return (
        <div className="flex items-center gap-3">
            <Mark className="size-8 text-ledger" />
            <div className="leading-tight">
                <p className="text-[16px] font-bold tracking-[-0.01em] text-on-sidebar">Liquidity</p>
                <p className="font-serif text-[15px] italic text-ink-muted">Intelligence</p>
            </div>
        </div>
    );
}

export function AppShell({ children }: { children: ReactNode }) {
    const [open, setOpen] = useState(false);
    const drawer = useRef<HTMLDivElement>(null);
    const toggle = useRef<HTMLButtonElement>(null);

    // Drawer: slides in from the left; GSAP context is reverted on unmount by useGSAP.
    useGSAP(
        () => {
            const mm = gsap.matchMedia();
            mm.add(
                { reduce: "(prefers-reduced-motion: reduce)", ok: "(prefers-reduced-motion: no-preference)" },
                (ctx) => {
                    const reduce = Boolean(ctx.conditions?.reduce);
                    gsap.to("[data-drawer-panel]", {
                        x: 0, // GSAP reads the initial offset as pixels: reset it, move by percent
                        xPercent: open ? 0 : -100,
                        duration: reduce ? 0 : open ? 0.32 : 0.22,
                        ease: open ? "power3.out" : "power2.in",
                    });
                    gsap.to("[data-drawer-scrim]", {
                        autoAlpha: open ? 1 : 0,
                        duration: reduce ? 0 : 0.2,
                    });
                },
            );
            return () => mm.revert();
        },
        { dependencies: [open], scope: drawer },
    );

    useEffect(() => {
        if (!open) return;
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") {
                setOpen(false);
                toggle.current?.focus();
            }
        };
        window.addEventListener("keydown", onKey);
        return () => window.removeEventListener("keydown", onKey);
    }, [open]);

    return (
        <div className="lg:grid lg:min-h-screen lg:grid-cols-[272px_minmax(0,1fr)]">
            <a
                href="#contenu"
                className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2"
            >
                Aller au contenu
            </a>

            {/* Desktop sidebar */}
            <aside className="sticky top-3 m-3 hidden h-[calc(100vh-1.5rem)] flex-col rounded-[var(--radius-panel)] bg-sidebar px-4 py-6 shadow-[var(--shadow-float)] lg:flex">
                <Brand />
                <nav aria-label="Navigation principale" className="mt-10">
                    <NavLinks />
                </nav>
                <div className="mt-auto rounded-[var(--radius-control)] bg-surface-sunk px-3.5 py-3 text-xs text-ink-muted">
                    <p className="font-semibold text-ink">Arvel Distribution SAS</p>
                    <p>Direction financière</p>
                </div>
            </aside>

            {/* Mobile header + drawer */}
            <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-sidebar px-4 lg:hidden">
                <Brand />
                <button
                    ref={toggle}
                    type="button"
                    onClick={() => setOpen((v) => !v)}
                    aria-expanded={open}
                    aria-controls="menu-mobile"
                    aria-label={open ? "Fermer le menu" : "Ouvrir le menu"}
                    className="flex size-11 items-center justify-center rounded-full text-on-sidebar hover:bg-surface-sunk"
                >
                    {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
                </button>
            </header>
            <div ref={drawer} className="lg:hidden">
                <div
                    data-drawer-scrim
                    onClick={() => setOpen(false)}
                    className="invisible fixed inset-0 top-14 z-20 bg-ledger-strong/40 opacity-0"
                    aria-hidden
                />
                <nav
                    id="menu-mobile"
                    data-drawer-panel
                    aria-label="Navigation principale"
                    inert={!open}
                    // Not a Tailwind translate class: Tailwind 4 uses the CSS `translate`
                    // property, which would add up with the transform GSAP animates.
                    style={{ transform: "translateX(-100%)" }}
                    className="fixed bottom-0 left-0 top-14 z-30 w-72 rounded-r-[var(--radius-panel)] bg-sidebar px-4 py-5 shadow-[var(--shadow-float)]"
                >
                    <NavLinks onNavigate={() => setOpen(false)} />
                </nav>
            </div>

            <main id="contenu" className="min-w-0">
                {children}
            </main>
        </div>
    );
}
