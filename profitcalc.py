"""Profit Calculator: investment, finance cost, revenue, net profit, ROI, break-even, sensitivity."""
from . import models
from .config import CITIES, CROPS

SPLIT = dict(seed=0.08, fertilizer=0.22, pesticide=0.10, labour=0.35, irrigation=0.10, machinery=0.10, other=0.05)  # generic split of crop cost
COST_KEYS = list(SPLIT)


def defaults(crop, city, area, irrigated):
    if crop not in CROPS:
        raise ValueError("Unknown crop.")
    if city not in CITIES:
        raise ValueError("Unknown location.")
    c = CROPS[crop]
    y10, y50, y90 = models.predict_yield(crop, city, 0.5, 6.7, bool(irrigated))
    pf = models.price_forecast(crop)
    hw = min(models.HORIZON, c["duration_weeks"])
    return dict(crop=crop, area=area, duration_weeks=c["duration_weeks"],
                costs_per_acre={k: round(c["cost"] * v) for k, v in SPLIT.items()},
                yield_per_acre=dict(p10=round(y10, 2), p50=round(y50, 2), p90=round(y90, 2)),
                price=dict(now=round(pf["hist"][-1]), at_harvest=round(pf["mid"][hw]), lo=round(pf["lo"][hw]), hi=round(pf["hi"][hw]), source=pf["source"]),
                notes=["Cost split is a generic assumption - replace each line with your own spending.",
                       "Yield and price are model estimates (soil pH 6.7 and medium nitrogen assumed) - use your own numbers if you have better ones."])


def _num(d, key, lo=0, hi=1e9, default=0.0):
    v = d.get(key, default)
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"'{key}' must be a number.")
    if not lo <= v <= hi:
        raise ValueError(f"'{key}' must be between {lo:g} and {hi:g}.")
    return v


def calculate(inp):
    area = _num(inp, "area", 0.1, 1000)
    costs = inp.get("costs_per_acre") or {}
    cost_acre = {k: _num(costs, k, 0, 1e7) for k in COST_KEYS if k in costs}
    cost_acre.update({k: _num(costs, k, 0, 1e7) for k in costs if k not in COST_KEYS and k == "rent"})
    if not cost_acre:
        raise ValueError("Enter at least one cost item.")
    yld = _num(inp, "yield_per_acre", 0, 5000)
    price = _num(inp, "price_per_q", 0, 500000)
    other_income = _num(inp, "other_income", 0, 1e9)
    loan, rate, months = _num(inp, "loan_amount", 0, 1e9), _num(inp, "loan_rate", 0, 60), _num(inp, "loan_months", 0, 60)
    invest = sum(cost_acre.values()) * area
    finance = loan * rate / 100.0 * months / 12.0
    total_cost = invest + finance
    qty = yld * area
    revenue = qty * price + other_income
    net = revenue - total_cost
    roi = net / total_cost * 100 if total_cost else 0.0
    grid = []
    for dy in (-20, -10, 0, 10, 20):
        row = []
        for dp in (-20, -10, 0, 10, 20):
            r = qty * (1 + dy / 100) * price * (1 + dp / 100) + other_income
            row.append(round(r - total_cost))
        grid.append(dict(yield_change=dy, profit=row))
    if net < 0:
        verdict = "At these numbers you would make a loss. Check whether you can lower cost, raise yield, or sell later at a better price."
    elif roi < 15:
        verdict = "Profit is thin - a small fall in price or yield could turn it into a loss (see the sensitivity table)."
    else:
        verdict = "Healthy margin at these numbers. The sensitivity table shows how much price or yield can fall before you lose money."
    return dict(investment=round(invest), finance_cost=round(finance), total_cost=round(total_cost), quantity_q=round(qty, 1),
                revenue=round(revenue), net_profit=round(net), roi_pct=round(roi, 1), profit_per_acre=round(net / area),
                margin_pct=round(net / revenue * 100, 1) if revenue else 0.0,
                break_even_price=round(max(0.0, (total_cost - other_income)) / qty, 1) if qty else None,
                break_even_yield=round(max(0.0, (total_cost - other_income)) / (price * area), 2) if price else None,
                price_axis=[-20, -10, 0, 10, 20], sensitivity=grid, verdict=verdict,
                cost_lines={k: round(v * area) for k, v in cost_acre.items()})
