"use server";

import { ApiError, askAnalyst } from "@/lib/api";
import type { AnalystAnswer } from "@/lib/types";

export type AskResult = { ok: true; answer: AnalystAnswer } | { ok: false; error: string };

/** Runs on the Next.js server: the browser never calls the API or the model directly. */
export async function ask(question: string): Promise<AskResult> {
    const q = question.trim();
    if (q.length < 3 || q.length > 500) {
        return { ok: false, error: "La question doit compter entre 3 et 500 caractères." };
    }
    try {
        return { ok: true, answer: await askAnalyst(q) };
    } catch (e) {
        if (e instanceof ApiError) return { ok: false, error: e.message };
        return { ok: false, error: "L'agent est indisponible pour le moment." };
    }
}
