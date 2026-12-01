"use client";

import { RouteError } from "@/components/ui/route-error";

export default function PageError({ error, retry }: { error: unknown; retry: () => void }) {
    return <RouteError title="Risque clients indisponible" error={error} retry={retry} />;
}
