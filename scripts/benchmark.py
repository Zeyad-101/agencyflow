"""Compare one workflow at a time. Savings are manual minus automated seconds."""
from math import isfinite
from statistics import median as median_seconds


def summarize(trials: list[dict]) -> dict:
    clocks = ("hands_on_seconds", "elapsed_seconds")
    groups = {mode: [] for mode in ("manual", "automated")}
    result = {"comparable": False, "savings": None}
    for row in trials:
        groups[row["mode"]].append(row)
        for field in clocks:
            value = row.get(field)
            if value is not None and (not isfinite(value) or value < 0):
                raise ValueError(f"Invalid {field}")

    identity = ("workflow", "sample_size", "environment", "fixture")
    if not trials or any(row.get(key) != trials[0].get(key)
                         for key in identity for row in trials):
        return result
    for mode, rows in groups.items():
        result[mode] = {}
        for field in clocks:
            values = [r.get(field) for r in rows]
            result[mode][field] = median_seconds(values) if values and None not in values else None

    if (all(len(rows) == 3 for rows in groups.values())
            and all(trials[0].get(key) for key in identity[:3])
            and all(result[mode][field] is not None for mode in groups for field in clocks)):
        result["comparable"] = True
        result["savings"] = {
            field: result["manual"][field] - result["automated"][field] for field in clocks
        }
    return result
