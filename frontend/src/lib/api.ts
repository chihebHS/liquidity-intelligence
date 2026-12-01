import "server-only";

import { connection } from "next/server";

import type {
    AnalystAnswer,
    OperationsData,
    RiskData,
    TreasuryData,
    TreasuryNote,
    WorkingCapitalData,
} from "@/lib/types";

// Server-side only: the browser never talks to the API or the database.
const BASE_URL = (process.env.LIQUIDITY_API_URL ?? "http://127.0.0.1:8030").replace(/\/$/, "");

export class ApiError extends Error {
    constructor(
        message: string,
        readonly status?: number,
    ) {
        super(message);
    }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
    // Data changes with every pipeline run: render at request time, never at build.
    // (Server Actions already run per request.)
    if (!init?.method) await connection();
    let res: Response;
    try {
        res = await fetch(`${BASE_URL}${path}`, { cache: "no-store", ...init });
    } catch (e) {
        if (e instanceof Error && e.name === "TimeoutError") {
            throw new ApiError(
                "Pas de réponse dans le délai imparti. Réessayez avec une question plus simple.",
            );
        }
        throw new ApiError(
            "L'API Liquidity Intelligence ne répond pas. Lancez « uv run liquidity api » puis réessayez.",
        );
    }
    if (!res.ok) {
        const detail = await res.json().catch(() => null);
        const message = typeof detail?.detail === "string" ? detail.detail : null;
        throw new ApiError(message ?? `L'API a répondu ${res.status}.`, res.status);
    }
    return (await res.json()) as T;
}

export function getTreasury(): Promise<TreasuryData> {
    return request<TreasuryData>("/api/treasury");
}

export function getWorkingCapital(): Promise<WorkingCapitalData> {
    return request<WorkingCapitalData>("/api/working-capital");
}

export function getRisk(): Promise<RiskData> {
    return request<RiskData>("/api/risk");
}

export async function getNote(): Promise<TreasuryNote | null> {
    return (await request<{ note: TreasuryNote | null }>("/api/note")).note;
}

export function getOperations(): Promise<OperationsData> {
    return request<OperationsData>("/api/operations");
}

export async function getAnalystEnabled(): Promise<boolean> {
    return (await request<{ enabled: boolean }>("/api/analyst")).enabled;
}

export function askAnalyst(question: string): Promise<AnalystAnswer> {
    return request<AnalystAnswer>("/api/analyst", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ question }),
        signal: AbortSignal.timeout(180_000),
    });
}
