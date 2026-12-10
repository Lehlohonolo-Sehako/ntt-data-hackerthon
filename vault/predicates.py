"""Financial claim predicates, evaluated in memory over Investec data.

Mirrors tshepo-vault's claim types. Raw transactions are never returned or stored;
only the threshold, operator and a met/not-met result leave this module.
"""

from collections import defaultdict

DEFAULTS = {
    "BALANCE": 50000.0,        # available balance >= threshold
    "INFLOW": 30000.0,         # average monthly credits >= threshold
    "SALARY": 3,               # months with a credit >= R20,000
    "NO_OVERDRAFT": 0,         # running balance never negative
}

LABELS = {
    "BALANCE": "Available balance of at least R{t:,.0f}",
    "INFLOW": "Average monthly inflow of at least R{t:,.0f}",
    "SALARY": "At least {t:.0f} months with a salary-sized credit of R20,000 or more",
    "NO_OVERDRAFT": "No overdraft in the period",
}

SALARY_MIN = 20000.0


def _month(txn):
    return (txn.get("transactionDate") or txn.get("postingDate") or "")[:7]


def evaluate(claim_type, threshold, balance, transactions):
    """Return a claim dict {type, operator, threshold, currency, met, label, period_months}."""
    claim_type = claim_type.upper()
    if claim_type not in DEFAULTS:
        raise ValueError(f"unknown claim type {claim_type}")
    t = float(DEFAULTS[claim_type] if threshold is None else threshold)
    credits = [t_ for t_ in transactions if t_.get("type") == "CREDIT"]
    months = sorted({_month(t_) for t_ in transactions if _month(t_)})
    period = max(len(months), 1)

    if claim_type == "BALANCE":
        met = float(balance.get("availableBalance", 0)) >= t
        operator = "GTE"
    elif claim_type == "INFLOW":
        per_month = defaultdict(float)
        for c in credits:
            per_month[_month(c)] += abs(float(c.get("amount") or 0))
        avg = sum(per_month.get(m, 0.0) for m in months) / period
        met = avg >= t
        operator = "GTE"
    elif claim_type == "SALARY":
        salary_months = {_month(c) for c in credits if abs(float(c.get("amount") or 0)) >= SALARY_MIN}
        met = len(salary_months) >= t
        operator = "GTE"
    else:  # NO_OVERDRAFT
        met = all(float(x.get("runningBalance", 0) or 0) >= 0 for x in transactions)
        operator = "EQ"

    return {
        "type": claim_type,
        "operator": operator,
        "threshold": t,
        "currency": "ZAR",
        "met": bool(met),
        "label": LABELS[claim_type].format(t=t),
        "period_months": period,
    }
