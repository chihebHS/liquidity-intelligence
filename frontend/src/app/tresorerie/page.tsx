import type { Metadata } from "next";

import { CashForecast } from "@/components/treasury/cash-forecast";
import { Reliability } from "@/components/treasury/reliability";
import { TreasuryHero } from "@/components/treasury/treasury-hero";
import { getTreasury } from "@/lib/api";
import { dateLong } from "@/lib/format";

export const metadata: Metadata = {
    title: "Trésorerie",
    description: "Position de trésorerie et prévision à 13 semaines par scénario.",
};

export default async function TreasuryPage() {
    const data = await getTreasury();
    const { forecast } = data;

    return (
        <div className="mx-auto w-full max-w-[1240px] px-4 py-8 sm:px-6 lg:px-10 lg:py-10">
            <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
                <h1 className="text-[clamp(1.75rem,3vw,2.375rem)] font-semibold tracking-[-0.03em] text-ink">
                    Trésorerie{" "}
                    <span className="font-serif font-normal italic text-ink-muted">à 13 semaines</span>
                </h1>
                {forecast.origin && (
                    <p className="text-sm text-ink-muted">Prévision établie le {dateLong(forecast.origin)}</p>
                )}
            </header>

            <div className="space-y-6">
                <TreasuryHero data={data} />
                <CashForecast data={data} />
                <Reliability rows={data.reliability} />
            </div>
        </div>
    );
}
