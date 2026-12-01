import type { Metadata } from "next";

import { TimeChart } from "@/components/charts/time-chart";
import { PageFrame, PageHeader } from "@/components/ui/page-header";
import { Panel } from "@/components/ui/panel";
import { OperatingCycle } from "@/components/working-capital/operating-cycle";
import { getWorkingCapital } from "@/lib/api";
import { eurCompact, eurSigned, monthLong, pct } from "@/lib/format";
import type { IncomeMonth } from "@/lib/types";

export const metadata: Metadata = {
    title: "BFR et rentabilité",
    description: "Cycle d'exploitation, délais clients, fournisseurs et stock, chiffre d'affaires et marge.",
};

/** The largest month-on-month fall in gross margin, pointed out on its chart. */
function largestMarginDrop(income: IncomeMonth[]) {
    let best: { index: number; from: number; to: number } | null = null;
    for (let i = 1; i < income.length; i++) {
        const prev = income[i - 1]!.gross_margin_pct;
        const cur = income[i]!.gross_margin_pct;
        if (prev - cur > 0.005 && (!best || prev - cur > best.from - best.to)) {
            best = { index: i, from: prev, to: cur };
        }
    }
    return best;
}

export default async function WorkingCapitalPage() {
    const { months, income } = await getWorkingCapital();
    const now = months.at(-1)!;
    const yearAgo = months.at(-13);
    const twcChange = yearAgo ? now.trade_working_capital_eur - yearAgo.trade_working_capital_eur : null;
    const drop = largestMarginDrop(income);
    const lastIncome = income.at(-1);
    const ttm = income.slice(-12);
    const ttmRevenue = ttm.reduce((s, m) => s + m.revenue_eur, 0);
    const ttmEbitda = ttm.reduce((s, m) => s + m.ebitda_eur, 0);
    const incomeMonths = income.map((m) => m.month_start);

    return (
        <PageFrame>
            <PageHeader
                title="BFR"
                accent="et rentabilité"
                aside={<>Situation à fin {monthLong(now.month_start)}</>}
            />

            <div className="space-y-6">
                <Panel
                    id="cycle-title"
                    title="Cycle d'exploitation"
                    description={
                        <>
                            Délais moyens sur 90 jours glissants. Le besoin en fonds de roulement commercial
                            atteint{" "}
                            <strong className="figure font-semibold text-ink">
                                {eurCompact(now.trade_working_capital_eur)}
                            </strong>
                            {twcChange !== null && <> ({eurSigned(twcChange)} sur un an)</>}.
                        </>
                    }
                >
                    <OperatingCycle now={now} before={yearAgo} />
                </Panel>

                <Panel
                    id="delays-title"
                    title="Délais clients, fournisseurs et stock"
                    description="En jours, fenêtre glissante de 90 jours."
                >
                    <TimeChart
                        months={months.map((m) => m.month_start)}
                        unit="days"
                        description="Évolution mensuelle du DSO, du DIO et du DPO en jours."
                        series={[
                            {
                                id: "dso",
                                label: "Clients (DSO)",
                                color: "var(--steel)",
                                values: months.map((m) => m.dso_days),
                            },
                            {
                                id: "dio",
                                label: "Stock (DIO)",
                                color: "var(--sky)",
                                values: months.map((m) => m.dio_days),
                            },
                            {
                                id: "dpo",
                                label: "Fournisseurs (DPO)",
                                color: "var(--sunrise)",
                                values: months.map((m) => m.dpo_days),
                            },
                        ]}
                    />
                </Panel>

                <div className="grid gap-6 xl:grid-cols-2">
                    <Panel
                        id="revenue-title"
                        title="Chiffre d'affaires mensuel"
                        description={
                            <>
                                Sur les 12 derniers mois :{" "}
                                <strong className="figure font-semibold text-ink">
                                    {eurCompact(ttmRevenue)}
                                </strong>{" "}
                                de chiffre d&apos;affaires et{" "}
                                <strong className="figure font-semibold text-ink">
                                    {eurCompact(ttmEbitda)}
                                </strong>{" "}
                                d&apos;EBITDA.
                            </>
                        }
                    >
                        <TimeChart
                            months={incomeMonths}
                            unit="eur"
                            description="Chiffre d'affaires mensuel en euros."
                            series={[
                                {
                                    id: "revenue",
                                    label: "Chiffre d'affaires",
                                    color: "var(--ledger)",
                                    kind: "bar",
                                    values: income.map((m) => m.revenue_eur),
                                },
                            ]}
                        />
                    </Panel>

                    <Panel
                        id="margin-title"
                        title="Marge brute"
                        description={
                            lastIncome && (
                                <>
                                    <strong className="figure font-semibold text-ink">
                                        {pct(lastIncome.gross_margin_pct)}
                                    </strong>{" "}
                                    du chiffre d&apos;affaires en {monthLong(lastIncome.month_start)}.
                                </>
                            )
                        }
                    >
                        <TimeChart
                            months={incomeMonths}
                            unit="pct"
                            description="Taux de marge brute mensuel."
                            series={[
                                {
                                    id: "margin",
                                    label: "Marge brute",
                                    color: "var(--ledger)",
                                    values: income.map((m) => m.gross_margin_pct),
                                },
                            ]}
                            marker={
                                drop
                                    ? {
                                          index: drop.index,
                                          label: `Plus forte baisse en ${monthLong(incomeMonths[drop.index]!)} : de ${pct(drop.from)} à ${pct(drop.to)}.`,
                                      }
                                    : undefined
                            }
                        />
                    </Panel>
                </div>
            </div>
        </PageFrame>
    );
}
