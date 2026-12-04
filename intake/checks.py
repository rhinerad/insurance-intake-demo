"""Business checks, in plain code (no AI): the warnings an office manager actually wants.

Run on the final values (after review). Requirements come from config.REQUIRE.
"""
import datetime as dt

from . import compare, config

CHECKS = {
    "expiring_soon": "Certificate expires within {days} days",
    "expired": "Certificate has already expired",
    "low_limit": "A limit is below what you require",
    "no_additional_insured": "You are not listed as additional insured",
    "bad_dates": "Dates do not make sense",
}


def _d(v):
    s = compare.date(str(v)) if v else None
    return dt.date.fromisoformat(s) if s else None


def run(doc_type, values, as_of=None, req=None):
    """values: field -> value. Returns a list of {"check", "message", "fields"}."""
    as_of, req = as_of or config.AS_OF, req or config.REQUIRE
    flags = []

    def add(check, message, *fields):
        flags.append({"check": check, "message": message, "fields": list(fields)})

    if doc_type == "certificate":
        for exp_f, name in [("gl_expiration_date", "General liability"), ("auto_expiration_date", "Auto")]:
            exp = _d(values.get(exp_f))
            if not exp:
                continue
            days = (exp - as_of).days
            if days < 0:
                add("expired", f"{name} expired {exp.isoformat()} ({-days} days ago)", exp_f)
            elif days <= req["expiry_warning_days"]:
                add("expiring_soon", f"{name} expires {exp.isoformat()} (in {days} days)", exp_f)
        for f, label in [("gl_each_occurrence", "GL each occurrence"), ("gl_aggregate", "GL aggregate"),
                         ("auto_combined_single_limit", "Auto combined single limit")]:
            v = compare.money(values.get(f))
            if v is not None and v < req[f]:
                add("low_limit", f"{label} ${v:,.0f} is below the required ${req[f]:,.0f}", f)
        if req.get("additional_insured") and compare.yesno(values.get("additional_insured")) == "no":
            add("no_additional_insured", "Additional insured is not provided", "additional_insured")
        eff, exp = _d(values.get("gl_effective_date")), _d(values.get("gl_expiration_date"))
        if eff and exp and not (300 <= (exp - eff).days <= 400):
            add("bad_dates", f"GL policy period {eff.isoformat()} to {exp.isoformat()} is not about one year",
                "gl_effective_date", "gl_expiration_date")
    elif doc_type == "declarations":
        eff, exp = _d(values.get("effective_date")), _d(values.get("expiration_date"))
        if eff and exp and not (300 <= (exp - eff).days <= 400):
            add("bad_dates", f"Policy period {eff.isoformat()} to {exp.isoformat()} is not about one year",
                "effective_date", "expiration_date")
        if exp and (exp - as_of).days < 0:
            add("expired", f"Policy expired {exp.isoformat()}", "expiration_date")
    return flags


def kinds(flags):
    return sorted({f["check"] for f in flags})
