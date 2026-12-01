export type ScenarioId = "base" | "late_payers" | "sales_down_15" | "key_account_default";

export interface Position {
    month_start: string;
    period_end: string;
    cash_eur: number;
    total_liquidity_eur: number;
    rcf_undrawn_eur: number;
    net_debt_eur: number;
    liquidity_cover_months: number;
    dso_days: number;
    cash_conversion_cycle_days: number;
    trade_working_capital_eur: number;
    previous: Omit<Position, "previous">;
}

export interface Scenario {
    scenario: ScenarioId;
    description: string;
    ending_cash_eur: number;
    min_closing_cash_eur: number;
    min_cash_week: number;
    min_liquidity_eur: number;
    weeks_below_buffer: number;
    cash_buffer_eur: number;
}

export interface ForecastWeek {
    week: number;
    week_start: string;
    week_end: string;
    closing: Record<ScenarioId, number>;
    net_flow: Record<ScenarioId, number>;
}

export interface Component {
    category: string;
    component: string;
    amount_eur: number;
}

export interface ReliabilityRow {
    model: "seasonal" | "naive";
    receipts_wape: number;
    cash_ape_w13: number;
    bias_w13_eur: number;
    origins: number;
}

export interface TreasuryData {
    position: Position;
    forecast: {
        origin: string | null;
        created_at: string | null;
        cash_buffer_eur: number | null;
        scenarios: Scenario[];
        weeks: ForecastWeek[];
        components: Partial<Record<ScenarioId, Record<string, Component[]>>>;
    };
    reliability: ReliabilityRow[];
}

export interface WorkingCapitalMonth {
    month_start: string;
    dso_days: number;
    dpo_days: number;
    dio_days: number;
    cash_conversion_cycle_days: number;
    trade_working_capital_eur: number;
}

export interface IncomeMonth {
    month_start: string;
    revenue_eur: number;
    gross_margin_pct: number;
    ebitda_eur: number;
    net_income_eur: number;
}

export interface WorkingCapitalData {
    months: WorkingCapitalMonth[];
    income: IncomeMonth[];
}

export type RiskLevel = "high" | "medium" | "low";

export interface CustomerRisk {
    customer_id: string;
    customer_name: string;
    segment: string;
    risk_level: RiskLevel;
    open_amount_eur: number;
    overdue_eur: number;
    overdue_share_pct: number;
    share_of_total_ar_pct: number;
    delay_trend_days: number;
    risk_reasons: string;
}

export interface Aging {
    not_due: number;
    d01_30: number;
    d31_60: number;
    d61_90: number;
    d90_plus: number;
}

export interface RiskData {
    aging: Aging;
    customers: CustomerRisk[];
}

export interface TreasuryNote {
    created_at: string;
    origin: string | null;
    language: string;
    markdown: string;
    grounded: boolean;
    issues: string | null;
}

export interface EvalMetrics {
    items?: number;
    passed?: number;
    execution_accuracy?: number;
    answer_accuracy?: number;
    grounded_rate?: number;
    decline_pass_rate?: number;
    refuse_pass_rate?: number;
    judge_faithfulness_avg?: number;
    judge_attribution_avg?: number;
    judge_relevance_avg?: number;
    avg_tokens?: number;
    avg_latency_s?: number;
}

export interface EvalRun {
    created_at: string;
    mode: string;
    passed: boolean;
    metrics: EvalMetrics;
}

export interface IngestionRun {
    started_at: string;
    pipeline: string;
    source: string;
    status: string;
    rows_in: number;
    rows_valid: number;
    rows_quarantined: number;
    message: string | null;
}

export interface DqResult {
    started_at: string;
    dataset: string;
    rule_name: string;
    failed_rows: number;
}

export interface AgentRun {
    created_at: string;
    agent: string;
    status: string;
    grounded: boolean;
    question: string | null;
    tokens: number;
    latency_ms: number;
}

export interface OperationsData {
    evaluations: EvalRun[];
    ingestion_runs: IngestionRun[];
    dq_results: DqResult[];
    agent_runs: AgentRun[];
}

export interface AnalystAnswer {
    question: string;
    status: "answered" | "refused" | "unanswerable" | "failed";
    answer: string;
    grounded: boolean;
    ungrounded: string[];
    sql: string | null;
    columns: string[];
    rows: (string | number | boolean | null)[][];
    row_count: number;
    tokens: number;
    latency_ms: number;
}
