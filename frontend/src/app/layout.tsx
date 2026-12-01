import type { Metadata, Viewport } from "next";
import { Instrument_Serif, Manrope } from "next/font/google";

import { AppShell } from "@/components/shell/app-shell";

import "./globals.css";

// Manrope: calm geometric sans with tabular figures. Instrument Serif (italic) is kept for
// a few words of emphasis in headings, as in the reference identity.
const manrope = Manrope({
    variable: "--font-manrope",
    subsets: ["latin"],
    weight: ["400", "500", "600", "700"],
    display: "swap",
});

const instrument = Instrument_Serif({
    variable: "--font-instrument",
    subsets: ["latin"],
    weight: "400",
    style: ["normal", "italic"],
    display: "swap",
});

export const metadata: Metadata = {
    title: { default: "Liquidity Intelligence", template: "%s | Liquidity Intelligence" },
    description:
        "Trésorerie, prévision à 13 semaines, BFR et risque clients pour la direction financière d'Arvel Distribution.",
    robots: { index: false, follow: false },
};

export const viewport: Viewport = {
    themeColor: "#f8f9fb",
    colorScheme: "light",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
    return (
        <html lang="fr" className={`${manrope.variable} ${instrument.variable} h-full antialiased`}>
            <body className="min-h-full bg-paper text-ink">
                <AppShell>{children}</AppShell>
            </body>
        </html>
    );
}
