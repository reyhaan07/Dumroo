"""Did the worker really do the work? The network runs these, not the requester.

Re-doing a whole job to check it would make hiring pointless. So the worker first
hands in a signed answer, and only then does the network pick, at random, which
parts to recompute. New agents get every part checked; trusted agents get a sample.
"""
import re

SAMPLE_SIZE = 4  # how many of the totals are recomputed for a trusted agent


def check(skill: str, payload: dict, result: dict, check_everything: bool, rng) -> list[str]:
    """Return the problems found. An empty list means the work passed."""
    try:
        if skill == "analyse":
            return _check_analysis(payload["rows"], result, check_everything, rng)
        if skill == "write":
            return _check_report(payload["facts"], result["text"])
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        return [f"the result is not in the agreed format ({type(error).__name__})"]
    return [f"there is no check for the skill '{skill}'"]


def _check_analysis(rows: list, result: dict, check_everything: bool, rng) -> list[str]:
    problems = []
    if result["row_count"] != len(rows):
        problems.append(f"says {result['row_count']} rows, but was given {len(rows)}")

    # Cheap checks that always run: right groups, and the parts add up to the whole.
    groups = []
    for field in ("region", "product"):
        totals = result[f"by_{field}"]
        expected_names = {row[field] for row in rows}
        if set(totals) != expected_names:
            problems.append(f"the list of {field}s does not match the data")
            continue
        if sum(totals.values()) != result["total"]:
            problems.append(f"the {field} totals do not add up to the grand total")
        groups += [(field, name) for name in sorted(expected_names)]

    # Surprise check: recompute groups the worker could not predict.
    chosen = groups if check_everything else rng.sample(groups, min(SAMPLE_SIZE, len(groups)))
    for field, name in chosen:
        correct = sum(row["amount"] for row in rows if row[field] == name)
        claimed = result[f"by_{field}"][name]
        if claimed != correct:
            problems.append(f"{name} is {correct:,} but the worker said {claimed:,}")
    if check_everything and result["total"] != sum(row["amount"] for row in rows):
        problems.append("the grand total is wrong")
    return problems


def _check_report(facts: dict, text: str) -> list[str]:
    """Every number in the report must come from the analysis. Wording is NOT checked."""
    allowed = {facts["total"], facts["row_count"]}
    allowed |= set(facts["by_region"].values()) | set(facts["by_product"].values())
    used = {int(number.replace(",", "")) for number in re.findall(r"\d[\d,]*", text)}

    problems = [f"the report has a number that is not in the analysis: {n:,}" for n in sorted(used - allowed)]
    best_region = max(facts["by_region"], key=facts["by_region"].get)
    if facts["total"] not in used:
        problems.append("the report leaves out the grand total")
    if best_region not in text:
        problems.append(f"the report leaves out the best region, {best_region}")
    return problems
