"use client";

import { RouteError } from "@/components/ui/route-error";

export default function PageError({ error, retry }: { error: unknown; retry: () => void }) {
    return <RouteError title="Note de trésorerie indisponible" error={error} retry={retry} />;
}
