"""Chart of accounts, a subset of the French PCG (Plan Comptable Général).

``statement`` says where the account lands (balance sheet or P&L) and
``category`` is the analytical grouping the dbt models rely on.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Statement = Literal["BS", "PL"]


@dataclass(frozen=True)
class Account:
    number: str
    name: str
    statement: Statement
    category: str
    normal_balance: Literal["debit", "credit"]


CAPITAL = "101000"
RESERVES = "106000"
BANK_LOAN = "164000"
INVENTORY = "370000"
SUPPLIERS = "401000"
CUSTOMERS = "411000"
VAT_DEDUCTIBLE = "445660"
VAT_COLLECTED = "445710"
BANK = "512000"
UTILITIES = "606100"
PURCHASES_GOODS = "607000"
STOCK_VARIATION = "603700"
RENT = "613200"
FEES = "622600"
FREIGHT = "624100"
TELECOM = "626000"
BANK_CHARGES = "627000"
SALARIES = "641000"
SOCIAL_CHARGES = "645000"
BAD_DEBT = "654000"
INTEREST = "661100"
FX_LOSS = "666000"
INCOME_TAX = "695000"
SALES_GOODS = "707000"
FX_GAIN = "766000"

ACCOUNTS: tuple[Account, ...] = (
    Account(CAPITAL, "Capital social", "BS", "equity", "credit"),
    Account(RESERVES, "Réserves", "BS", "equity", "credit"),
    Account(BANK_LOAN, "Emprunts auprès des établissements de crédit", "BS", "debt", "credit"),
    Account(INVENTORY, "Stocks de marchandises", "BS", "inventory", "debit"),
    Account(SUPPLIERS, "Fournisseurs", "BS", "trade_payables", "credit"),
    Account(CUSTOMERS, "Clients", "BS", "trade_receivables", "debit"),
    Account(VAT_DEDUCTIBLE, "TVA déductible sur biens et services", "BS", "tax", "debit"),
    Account(VAT_COLLECTED, "TVA collectée", "BS", "tax", "credit"),
    Account(BANK, "Banque", "BS", "cash", "debit"),
    Account(UTILITIES, "Fournitures non stockables (eau, énergie)", "PL", "opex", "debit"),
    Account(STOCK_VARIATION, "Variation des stocks de marchandises", "PL", "cogs", "debit"),
    Account(PURCHASES_GOODS, "Achats de marchandises", "PL", "cogs", "debit"),
    Account(RENT, "Locations immobilières", "PL", "opex", "debit"),
    Account(FEES, "Honoraires", "PL", "opex", "debit"),
    Account(FREIGHT, "Transports sur ventes", "PL", "opex", "debit"),
    Account(TELECOM, "Frais postaux et de télécommunications", "PL", "opex", "debit"),
    Account(BANK_CHARGES, "Services bancaires et assimilés", "PL", "opex", "debit"),
    Account(SALARIES, "Rémunérations du personnel", "PL", "payroll", "debit"),
    Account(SOCIAL_CHARGES, "Cotisations de sécurité sociale", "PL", "payroll", "debit"),
    Account(BAD_DEBT, "Pertes sur créances irrécouvrables", "PL", "opex", "debit"),
    Account(INTEREST, "Intérêts des emprunts et dettes", "PL", "financial", "debit"),
    Account(FX_LOSS, "Pertes de change", "PL", "financial", "debit"),
    Account(INCOME_TAX, "Impôts sur les bénéfices", "PL", "tax", "debit"),
    Account(SALES_GOODS, "Ventes de marchandises", "PL", "revenue", "credit"),
    Account(FX_GAIN, "Gains de change", "PL", "financial", "credit"),
)

ACCOUNT_NUMBERS: frozenset[str] = frozenset(a.number for a in ACCOUNTS)
