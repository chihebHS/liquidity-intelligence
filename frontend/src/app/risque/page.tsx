import type { Metadata } from "next";

import { AgingBar } from "@/components/risk/aging-bar";
import { CustomerTable } from "@/components/risk/customer-table";
import { PageFrame, PageHeader } from "@/components/ui/page-header";
import { getRisk } from "@/lib/api";

export const metadata: Metadata = {
    title: "Risque clients",
    description: "Balance âgée des créances et clients à surveiller.",
};

export default async function RiskPage() {
    const { aging, customers } = await getRisk();

    return (
        <PageFrame>
            <PageHeader
                title="Risque"
                accent="clients"
                aside={<>{customers.length} clients avec un encours</>}
            />
            <div className="space-y-6">
                <AgingBar aging={aging} />
                <CustomerTable customers={customers} />
            </div>
        </PageFrame>
    );
}
