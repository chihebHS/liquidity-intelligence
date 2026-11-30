"""Liquidity Intelligence: interface for the CFO office (Streamlit).

    uv run liquidity ui        (or: streamlit run src/liquidity/ui/app.py)

Pages: treasury overview and 13-week forecast, working capital and profitability,
customer risk, the analyst agent, the treasury note, data quality and operations.
"""

from __future__ import annotations

import json
from typing import Any

import altair as alt
import polars as pl
import streamlit as st

from liquidity.common.config import Settings, get_settings
from liquidity.ui.data import AUDIT_QUERIES, QUERIES, read, read_audit

st.set_page_config(page_title="Liquidity Intelligence", page_icon="💶", layout="wide")

SCENARIO_LABELS = {
    "base": "Base",
    "late_payers": "Clients +10 jours",
    "sales_down_15": "Ventes −15 %",
    "key_account_default": "Défaut du grand client",
}


def eur(value: float | None, unit: str = "M") -> str:
    if value is None:
        return "–"
    if unit == "M":
        return f"{value / 1e6:,.1f} M€".replace(",", " ").replace(".", ",")
    return f"{value / 1e3:,.0f} k€".replace(",", " ")


@st.cache_resource
def settings() -> Settings:
    return get_settings()


@st.cache_data(ttl=300, show_spinner=False)
def load(name: str) -> pl.DataFrame:
    return read(settings(), QUERIES[name])


@st.cache_data(ttl=60, show_spinner=False)
def load_audit(name: str) -> pl.DataFrame:
    try:
        return read_audit(settings(), AUDIT_QUERIES[name])
    except Exception:  # table not created yet (no run of that kind so far)
        return pl.DataFrame()


# ------------------------------------------------------------------ pages
def page_treasury() -> None:
    st.title("Trésorerie et prévision à 13 semaines")
    position = load("position")
    run = load("run")
    now, before = position.row(0, named=True), position.row(1, named=True)
    origin = run["origin"][0] if run.height else None
    st.caption(f"Position au {now['period_end']} · prévision établie au {origin}")

    c = st.columns(6)
    c[0].metric("Trésorerie", eur(now["cash_eur"]), eur(now["cash_eur"] - before["cash_eur"]))
    c[1].metric(
        "Liquidité totale",
        eur(now["total_liquidity_eur"]),
        help="Trésorerie + ligne de crédit non tirée",
    )
    c[2].metric("Dette nette", eur(now["net_debt_eur"]), help="Négatif = trésorerie nette positive")
    c[3].metric(
        "DSO",
        f"{now['dso_days']:.1f} j",
        f"{now['dso_days'] - before['dso_days']:+.1f} j",
        delta_color="inverse",
    )
    c[4].metric("BFR", eur(now["trade_working_capital_eur"]))
    c[5].metric(
        "Couverture",
        f"{now['liquidity_cover_months']:.1f} mois",
        help="Liquidité totale / sorties opérationnelles mensuelles moyennes",
    )

    forecast = load("forecast").with_columns(
        pl.col("scenario")
        .replace_strict(SCENARIO_LABELS, default=pl.col("scenario"))
        .alias("Scénario")
    )
    scenarios = load("scenarios")
    buffer = float(scenarios["cash_buffer_eur"][0]) if scenarios.height else 0.0
    chart = (
        alt.Chart(forecast.to_pandas())
        .mark_line(point=True)
        .encode(
            x=alt.X("week_start:T", title="Semaine"),
            y=alt.Y(
                "closing_cash_eur:Q",
                title="Trésorerie de fin de semaine (€)",
                scale=alt.Scale(zero=False),
                axis=alt.Axis(format="~s"),
            ),
            color=alt.Color("Scénario:N"),
            tooltip=[
                "Scénario",
                "week",
                "week_start:T",
                alt.Tooltip("closing_cash_eur:Q", format=",.0f"),
            ],
        )
    )
    rule = (
        alt.Chart(pl.DataFrame({"y": [buffer]}).to_pandas())
        .mark_rule(strokeDash=[6, 4], color="#c0392b")
        .encode(y="y:Q")
    )
    st.altair_chart(chart + rule, use_container_width=True)
    st.caption(f"Ligne rouge : coussin de trésorerie minimum ({eur(buffer)}).")

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Scénarios")
        table = scenarios.select(
            pl.col("scenario")
            .replace_strict(SCENARIO_LABELS, default=pl.col("scenario"))
            .alias("Scénario"),
            (pl.col("ending_cash_eur") / 1e6).round(2).alias("Fin S13 (M€)"),
            (pl.col("min_closing_cash_eur") / 1e6).round(2).alias("Point bas (M€)"),
            pl.col("min_cash_week").alias("Semaine du point bas"),
            pl.col("weeks_below_buffer").alias("Semaines sous le coussin"),
        )
        st.dataframe(table, hide_index=True, use_container_width=True)
    with right:
        st.subheader("Fiabilité de la prévision")
        bt = load("backtest")
        for row in bt.iter_rows(named=True):
            st.write(
                f"**{'Modèle saisonnier' if row['model'] == 'seasonal' else 'Référence naïve'}** "
                f"· encaissements : {row['receipts_wape']:.1%} d'erreur · trésorerie S13 : "
                f"{row['cash_ape_w13']:.1%} · biais {eur(row['bias_w13_eur'], 'k')}"
            )
        st.caption("Backtest sur 12 dates passées, avec uniquement les données connues alors.")

    with st.expander("Détail hebdomadaire du scénario de base"):
        base = forecast.filter(pl.col("scenario") == "base").drop("scenario", "Scénario")
        st.dataframe(base, hide_index=True, use_container_width=True)


def page_working_capital() -> None:
    st.title("BFR et rentabilité")
    wc = load("working_capital").to_pandas()
    ratios = wc.melt(
        id_vars="month_start",
        value_vars=["dso_days", "dpo_days", "dio_days"],
        var_name="Indicateur",
        value_name="Jours",
    )
    st.subheader("DSO, DPO, DIO (jours, fenêtre glissante 90 jours)")
    st.altair_chart(
        alt.Chart(ratios)
        .mark_line()
        .encode(x=alt.X("month_start:T", title=None), y="Jours:Q", color="Indicateur:N"),
        use_container_width=True,
    )
    income = load("income").to_pandas()
    left, right = st.columns(2)
    with left:
        st.subheader("Chiffre d'affaires mensuel")
        st.altair_chart(
            alt.Chart(income)
            .mark_bar()
            .encode(x=alt.X("month_start:T", title=None), y=alt.Y("revenue_eur:Q", title="€")),
            use_container_width=True,
        )
    with right:
        st.subheader("Marge brute")
        st.altair_chart(
            alt.Chart(income)
            .mark_line(point=True)
            .encode(
                x=alt.X("month_start:T", title=None),
                y=alt.Y(
                    "gross_margin_pct:Q",
                    title="Marge brute",
                    axis=alt.Axis(format="%"),
                    scale=alt.Scale(zero=False),
                ),
            ),
            use_container_width=True,
        )
        st.caption("La baisse de septembre 2025 suit la hausse des prix fournisseurs.")


def page_risk() -> None:
    st.title("Risque clients")
    aging = load("aging").row(0, named=True)
    labels = {
        "not_due": "Non échu",
        "d01_30": "1-30 j",
        "d31_60": "31-60 j",
        "d61_90": "61-90 j",
        "d90_plus": "> 90 j",
    }
    cols = st.columns(5)
    for col, (key, label) in zip(cols, labels.items(), strict=True):
        col.metric(label, eur(aging[key]))
    risk = load("risk")
    level = st.segmented_control(
        "Niveau de risque",
        ["high", "medium", "low"],
        default="high",
        format_func=lambda x: {"high": "Élevé", "medium": "Moyen", "low": "Faible"}[x],
    )
    view = risk.filter(pl.col("risk_level") == level).sort("open_amount_eur", descending=True)
    st.dataframe(
        view.select(
            pl.col("customer_name").alias("Client"),
            pl.col("segment").alias("Segment"),
            (pl.col("open_amount_eur") / 1e3).round(0).alias("Encours (k€)"),
            (pl.col("overdue_eur") / 1e3).round(0).alias("Échu (k€)"),
            (pl.col("overdue_share_pct") * 100).round(1).alias("% échu"),
            (pl.col("share_of_total_ar_pct") * 100).round(1).alias("% des créances"),
            pl.col("delay_trend_days").round(1).alias("Dérive retard (j)"),
            pl.col("risk_reasons").alias("Motifs"),
        ),
        hide_index=True,
        use_container_width=True,
    )


def page_analyst() -> None:
    st.title("Analyste financier (agent)")
    st.caption(
        "Posez une question : l'agent écrit une requête SQL en lecture seule sur les "
        "marts, lit le résultat et vérifie chaque chiffre de sa réponse."
    )
    s = settings()
    if not s.llm.enabled:
        st.warning("Aucune clé LLM configurée (LIQ_LLM__API_KEY) : l'agent est désactivé.")
        return
    examples = [
        "Quel est le DSO actuel et son évolution sur 3 mois ?",
        "Quels sont les 3 clients avec le plus de créances en retard ?",
        "Quel est le point bas de trésorerie dans le scénario de base ?",
    ]
    picked = st.pills("Exemples", examples)
    question = st.chat_input("Votre question") or picked
    if not question:
        return
    from liquidity.agents.audit import log_answer
    from liquidity.agents.catalog import load_catalog
    from liquidity.agents.llm import LlmClient
    from liquidity.agents.sql_agent import SqlAnalyst

    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"), st.spinner("Analyse en cours…"):
        answer = SqlAnalyst(s, LlmClient(s.llm), load_catalog(s)).ask(question)
        log_answer(s, "sql_analyst_ui", answer)
        st.markdown(answer.answer)
        badge = (
            (
                "✅ chiffres vérifiés"
                if answer.grounded
                else f"⚠️ chiffres non vérifiés : {answer.ungrounded}"
            )
            if answer.status == "answered"
            else f"statut : {answer.status}"
        )
        st.caption(
            f"{badge} · {answer.prompt_tokens + answer.completion_tokens} tokens · "
            f"{answer.latency_ms / 1000:.1f} s"
        )
        if answer.sql:
            with st.expander("Requête SQL et résultat"):
                st.code(answer.sql, language="sql")
                if answer.rows:
                    st.dataframe(
                        pl.DataFrame(
                            [list(r) for r in answer.rows],
                            schema=answer.columns,
                            orient="row",
                            infer_schema_length=None,
                        ),
                        hide_index=True,
                    )


def page_note() -> None:
    st.title("Note de trésorerie hebdomadaire")
    note = load_audit("note")
    if note.is_empty():
        st.info("Aucune note générée. Lancez `liquidity brief`.")
        return
    row = note.row(0, named=True)
    status = "✅ vérifiée" if row["grounded"] else f"⚠️ {row['issues']}"
    st.caption(f"Rédigée le {row['created_at']} pour la prévision du {row['origin']} · {status}")
    st.markdown(row["markdown"])


def page_operations() -> None:
    st.title("Qualité des données et opérations")
    evals = load_audit("eval_runs")
    if evals.height:
        last = evals.row(0, named=True)
        metrics: dict[str, Any] = json.loads(last["metrics"])
        m = metrics["metrics"]
        st.subheader(f"Évaluation des agents : {'✅ seuil franchi' if last['passed'] else '❌'}")
        c = st.columns(4)
        c[0].metric("Questions réussies", f"{m['passed']}/{m['items']}")
        c[1].metric("Exactitude SQL", f"{m['execution_accuracy']:.0%}")
        c[2].metric("Réponses vérifiées", f"{m['grounded_rate']:.0%}")
        c[3].metric("Juge (fidélité)", f"{m['judge_faithfulness_avg']}/5")
    st.subheader("Exécutions d'ingestion")
    st.dataframe(load_audit("ingestion_runs"), hide_index=True, use_container_width=True)
    left, right = st.columns(2)
    with left:
        st.subheader("Règles de qualité en échec")
        st.dataframe(load_audit("dq_results"), hide_index=True, use_container_width=True)
    with right:
        st.subheader("Activité des agents")
        st.dataframe(load_audit("agent_runs"), hide_index=True, use_container_width=True)


pages = [
    st.Page(page_treasury, title="Trésorerie", icon="💶", url_path="tresorerie", default=True),
    st.Page(page_working_capital, title="BFR et rentabilité", icon="📈", url_path="bfr"),
    st.Page(page_risk, title="Risque clients", icon="⚠️", url_path="risque"),
    st.Page(page_analyst, title="Analyste (agent)", icon="💬", url_path="analyste"),
    st.Page(page_note, title="Note de trésorerie", icon="📝", url_path="note"),
    st.Page(page_operations, title="Qualité et opérations", icon="🛠️", url_path="operations"),
]
st.sidebar.markdown("**Arvel Distribution SAS**  \nDirection financière")
st.navigation(pages).run()
