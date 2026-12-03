"""Formulas of the cost report: unit economics, a 12-month forecast and TCO.

Used by unit-economics.ipynb and tco.ipynb; every formula is a small function so that the
notebooks show the numbers and the tests check the arithmetic.
"""
HOURS_PER_MONTH = 730  # the hours AWS uses for a month in its price calculations


def unit_cost(usd, units, per=1):
    """Dollars per `per` units: unit_cost(1.2, 30_000, per=1000) is $ per 1 000 predictions."""
    if units <= 0:
        raise ValueError("units must be positive")
    return usd / units * per


def forecast(monthly_usd, growth_per_month, months=12):
    """Monthly costs for `months` months: the first month is monthly_usd, then it grows by
    growth_per_month (0.10 is +10% a month). Returns a list of floats."""
    return [monthly_usd * (1 + growth_per_month) ** m for m in range(months)]


def scenarios(fixed_usd, variable_usd, multipliers, months=12):
    """Three (or more) load scenarios: the fixed part stays, the variable part scales with the load.
    multipliers: {"low": 1, "base": 5, "high": 20}. Returns {name: total over the period}."""
    return {name: round((fixed_usd + variable_usd * k) * months, 2) for name, k in multipliers.items()}


def own_server_monthly(capex_usd, years, opex_monthly_usd):
    """Own hardware per month: the purchase spread over its life plus running costs
    (power, space, network, the share of an engineer's time)."""
    return capex_usd / (years * 12) + opex_monthly_usd


def break_even_utilization(own_monthly_usd, cloud_hourly_usd, hours=HOURS_PER_MONTH):
    """Share of the month the cloud instance may run before it costs as much as own hardware.
    Above it the own server is cheaper; below it the cloud is. Can exceed 1: then the cloud
    is cheaper even running all month."""
    return own_monthly_usd / (cloud_hourly_usd * hours)


def cloud_monthly(hourly_usd, utilization, hours=HOURS_PER_MONTH):
    """Pay-per-use cloud cost of a month at a utilisation (0-1). A Savings Plan is a commitment:
    pass utilization=1, it is paid whether used or not."""
    return hourly_usd * hours * utilization
