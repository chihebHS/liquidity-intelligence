import type { ScenarioId } from "@/lib/types";

const LOCALE = "fr-FR";

/** 16 786 064 -> "16,8 M€"; 950 -> "950 €". */
export function eurCompact(value: number, digits = 1): string {
    const abs = Math.abs(value);
    if (abs >= 1e6) {
        return `${(value / 1e6).toLocaleString(LOCALE, {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
        })} M€`;
    }
    if (abs >= 1e4) {
        return `${Math.round(value / 1e3).toLocaleString(LOCALE)} k€`;
    }
    return `${Math.round(value).toLocaleString(LOCALE)} €`;
}

export function eurSigned(value: number, digits = 1): string {
    const sign = value > 0 ? "+" : value < 0 ? "−" : "";
    return `${sign}${eurCompact(Math.abs(value), digits)}`;
}

export function pct(value: number, digits = 1): string {
    return `${(value * 100).toLocaleString(LOCALE, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
    })} %`;
}

export function days(value: number): string {
    return `${value.toLocaleString(LOCALE, { maximumFractionDigits: 1, minimumFractionDigits: 1 })} j`;
}

export function dateLong(iso: string): string {
    return new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(LOCALE, {
        day: "numeric",
        month: "long",
        year: "numeric",
    });
}

export function dateShort(iso: string): string {
    return new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(LOCALE, {
        day: "numeric",
        month: "short",
    });
}

export const SCENARIOS: Record<ScenarioId, { label: string; detail: string; color: string }> = {
    base: {
        label: "Scénario de base",
        detail: "Les délais de paiement observés et la tendance des ventes se poursuivent.",
        color: "var(--scenario-base)",
    },
    late_payers: {
        label: "Clients +10 jours",
        detail: "Chaque client paie dix jours plus tard qu'aujourd'hui.",
        color: "var(--scenario-late)",
    },
    sales_down_15: {
        label: "Ventes −15 %",
        detail: "Les nouvelles ventes reculent de 15 % par rapport au scénario de base.",
        color: "var(--scenario-sales)",
    },
    key_account_default: {
        label: "Défaut du grand client",
        detail: "Le premier débiteur paie la moitié de ses factures avec 60 jours de retard, ne paie jamais le reste et cesse de commander.",
        color: "var(--scenario-default)",
    },
};

export const CATEGORY_LABELS: Record<string, string> = {
    customer_receipt: "Encaissements clients",
    supplier_payment: "Paiements fournisseurs",
    payroll: "Salaires et charges",
    tax: "TVA et impôt sur les sociétés",
    rent: "Loyer",
    debt_service: "Échéance d'emprunt",
    bank_fees: "Frais bancaires",
};

export const COMPONENT_LABELS: Record<string, string> = {
    open_ar: "factures déjà émises",
    future_sales: "ventes à venir",
    open_ap: "factures déjà reçues",
    future_purchases: "achats à venir",
    recurring: "échéancier",
};

/** "2026-10-01" -> "oct. 2026". */
export function monthLabel(iso: string): string {
    return new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(LOCALE, {
        month: "short",
        year: "numeric",
    });
}

/** "2026-10-01" -> "octobre 2026". */
export function monthLong(iso: string): string {
    return new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString(LOCALE, {
        month: "long",
        year: "numeric",
    });
}

/** "2026-11-30T17:53:06" -> "30 nov. 2026, 17:53". Timestamps are stored in UTC. */
export function dateTime(iso: string): string {
    return new Date(`${iso.slice(0, 19)}Z`).toLocaleString(LOCALE, {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "Europe/Paris",
    });
}

export function integer(value: number): string {
    return Math.round(value).toLocaleString(LOCALE);
}

export function seconds(ms: number): string {
    return `${(ms / 1000).toLocaleString(LOCALE, { maximumFractionDigits: 1, minimumFractionDigits: 1 })} s`;
}

export const RISK_LEVELS = {
    high: { label: "Élevé", tone: "text-sunrise-ink" },
    medium: { label: "Moyen", tone: "text-steel" },
    low: { label: "Faible", tone: "text-ink-muted" },
} as const;

export const SEGMENT_LABELS: Record<string, string> = {
    strategic: "Stratégique",
    core: "Cœur de clientèle",
    long_tail: "Petits comptes",
};

const REASON_LABELS: Record<string, string> = {
    "high overdue share": "Part échue élevée",
    "payment delays increasing": "Retards en hausse",
    "items overdue 90+ days": "Factures échues depuis plus de 90 jours",
    "concentration above 10% of AR": "Plus de 10 % des créances",
};

/** The risk mart writes its reasons in English, separated by semicolons. */
export function riskReasons(raw: string | null): string[] {
    if (!raw) return [];
    return raw
        .split(";")
        .map((r) => r.trim())
        .filter(Boolean)
        .map((r) => REASON_LABELS[r] ?? r);
}
