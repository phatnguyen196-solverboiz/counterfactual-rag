from .engine import DATA, DEFAULT_K, DEFAULT_QUERY, Lab, decide, load_json


def rank_first(sources):
    decision = decide(sources, rank_first=True)
    if decision.verdict == "ineligible":
        witness = next(criterion.against_ids for criterion in decision.criteria if criterion.against_ids)
        return decision, {witness}
    if decision.verdict == "eligible":
        witness = tuple(sorted(criterion.for_ids[0] for criterion in decision.criteria))
        return decision, {witness}
    return decision, set()


def evaluate(lab: Lab) -> dict:
    rows = load_json(DATA / "benchmark.json")
    detailed = []
    for row in rows:
        removed = tuple(row.get("remove", ()))
        flipped = tuple(row.get("flip", ()))
        report = lab.audit(row["case"], row.get("query", DEFAULT_QUERY), row.get("top_k", DEFAULT_K), removed, flipped)
        original = tuple(hit.source for hit in report.hits)
        modified = tuple(source.flipped() if source.id in flipped else source
                         for source in original if source.id not in removed)
        naive_before, _ = rank_first(original)
        naive, naive_proofs = rank_first(modified)
        expected_proofs = {tuple(sorted(proof)) for proof in row["proofs"]}
        expected_breaks = {tuple(sorted(group)) for group in row["breaks"]}
        detailed.append({
            "id": row["id"],
            "expected_verdict": row["verdict"],
            "audit_verdict": report.current.verdict,
            "baseline_verdict": naive.verdict,
            "audit_proofs_exact": set(report.proofs) == expected_proofs,
            "baseline_proofs_exact": naive_proofs == expected_proofs,
            "audit_breaks_exact": set(report.breaks) == expected_breaks,
            "audit_impact_exact": (report.current.verdict != report.baseline.verdict) == row["changed"]
            if "changed" in row else None,
            "baseline_impact_exact": (naive.verdict != naive_before.verdict) == row["changed"]
            if "changed" in row else None,
        })
    metrics = {}
    for prefix in ("audit", "baseline"):
        tracked = {
            "verdict": [row[f"{prefix}_verdict"] == row["expected_verdict"] for row in detailed],
            "proof_family": [row[f"{prefix}_proofs_exact"] for row in detailed],
            "verdict_change": [row[f"{prefix}_impact_exact"] for row in detailed
                               if row[f"{prefix}_impact_exact"] is not None],
        }
        if prefix == "audit":
            tracked["smallest_break_family"] = [row["audit_breaks_exact"] for row in detailed]
        metrics[prefix] = {metric: {"correct": sum(results), "total": len(results)}
                           for metric, results in tracked.items()}
    return {"metrics": metrics, "rows": detailed}
