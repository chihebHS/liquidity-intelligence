"use client";

import { RouteError } from "@/components/ui/route-error";

export default function PageError({ error, retry }: { error: unknown; retry: () => void }) {
    return <RouteError title="BFR et rentabilité indisponibles" error={error} retry={retry} />;
}
