"""Reader-facing projection of an ASKCOS condition candidate."""

from decimal import Decimal, ROUND_HALF_UP


def askcos_report_display(row):
    kelvin = Decimal(str(row["temperature_k"]))
    precision = Decimal("0.01")
    return {
        "rank": row["rank"],
        "score": row["reagents_score"],
        "temperature_k": float(kelvin.quantize(precision, rounding=ROUND_HALF_UP)),
        "temperature_c": float((kelvin - Decimal("273.15")).quantize(precision, rounding=ROUND_HALF_UP)),
        "component_smiles": list(row["reagents"]),
        "source_locator": row["source_locator"],
        "amounts_omitted_reason": "Raw amount units are unknown.",
        "roles_unassigned": True,
    }
