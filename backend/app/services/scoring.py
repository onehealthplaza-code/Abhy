"""Explainable opportunity scoring.

Each factor is scored 0–10 by a person or an agent, with a written rationale. Factors where a
high raw value is bad (competition, production cost, IP risk) are inverted. The final score is a
weighted average on a 0–100 scale, and the breakdown shows each factor's contribution so the
result can be challenged line by line.
"""
from __future__ import annotations

FACTORS: dict[str, dict] = {
    "demand_evidence": {"label": "Evidence of customer demand", "weight": 0.22, "invert": False},
    "competition": {"label": "Competition intensity", "weight": 0.12, "invert": True},
    "differentiation": {"label": "Product differentiation", "weight": 0.14, "invert": False},
    "margin_potential": {"label": "Potential margins", "weight": 0.14, "invert": False},
    "production_cost": {"label": "Production cost", "weight": 0.10, "invert": True},
    "purchasing_power": {"label": "Customer purchasing power", "weight": 0.10, "invert": False},
    "distribution": {"label": "Distribution feasibility", "weight": 0.10, "invert": False},
    "ip_risk": {"label": "Intellectual-property risk", "weight": 0.08, "invert": True},
}
assert abs(sum(f["weight"] for f in FACTORS.values()) - 1.0) < 1e-9


def validate_factors(factors: dict) -> dict:
    clean = {}
    for key, meta in FACTORS.items():
        entry = factors.get(key)
        if entry is None:
            raise ValueError(f"Missing factor: {key}")
        score = float(entry.get("score")) if isinstance(entry, dict) else float(entry)
        if not 0 <= score <= 10:
            raise ValueError(f"{key} must be between 0 and 10")
        rationale = entry.get("rationale", "") if isinstance(entry, dict) else ""
        clean[key] = {"score": score, "rationale": str(rationale)[:2000]}
    unknown = set(factors) - set(FACTORS)
    if unknown:
        raise ValueError(f"Unknown factors: {', '.join(sorted(unknown))}")
    return clean


def score(factors: dict) -> tuple[float, list[dict]]:
    breakdown = []
    total = 0.0
    for key, meta in FACTORS.items():
        raw = float(factors[key]["score"])
        effective = 10 - raw if meta["invert"] else raw
        contribution = effective * meta["weight"] * 10
        total += contribution
        breakdown.append(
            {
                "factor": key,
                "label": meta["label"],
                "raw_score": raw,
                "inverted": meta["invert"],
                "effective_score": effective,
                "weight": meta["weight"],
                "contribution": round(contribution, 2),
                "rationale": factors[key].get("rationale", ""),
            }
        )
    return round(total, 1), breakdown


def confidence(evidence_type: str, sources: list[dict]) -> str:
    """Confidence follows the evidence: hypotheses are never more than 'low';
    verified claims need dated sources."""
    if evidence_type != "verified":
        return "low"
    dated = [s for s in sources if s.get("url") and s.get("published_at")]
    if len(dated) >= 3:
        return "high"
    if dated:
        return "medium"
    return "low"
