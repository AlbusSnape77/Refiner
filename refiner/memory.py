"""Build the experience library from the catalogue and optional visible outcomes."""
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

NEW = {"74", "75", "76", "77"}


def fold(family):
    return int(sha256(family.encode()).hexdigest()[:8], 16) % 5


def symptom(observations):
    if any(x.get("status") == "compile failed" for x in observations):
        return "compile"
    if any(x.get("actual") == "runtime error" for x in observations):
        return "runtime"
    return "mismatch" if any(not x.get("passed") for x in observations) else "not_reproduced"


def library(records=()):
    """Each record summarizes one task family. Exclude its entire fold during lookup."""
    bank = json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))
    groups = [defaultdict(Counter) for _ in range(5)]
    seen = set()
    for record in records:
        family = record["family"]
        if not family or family in seen:
            raise ValueError("Expected one record per nonempty family")
        seen.add(family)
        signal = symptom(record["observations"])
        for axis, table in (("why", "causes"), ("where", "sites"), ("how", "operations")):
            for label in set(record.get(axis, [])):
                if label not in bank[table]:
                    raise ValueError(f"Unknown {axis} label")
                for held_out, group in enumerate(groups):
                    if fold(family) != held_out:
                        group[f"{signal}/{axis}/{label}"].update(
                            families=1, visible_pass=int(record["visible_pass"]),
                            unchanged_failure=int(record["unchanged_failure"]))
    return dict(bank, groups=groups)


def retrieve(bank, family, signal, axis, previous):
    counts = bank["groups"][fold(family)]
    prefix = signal + "/" + axis + "/"
    support = {key[len(prefix):]: val for key, val in counts.items()
               if key.startswith(prefix) and val["families"] >= 2}
    if axis == "why":
        rules = {k: [v["name"], bank["cause_probes"][k]] for k, v in bank["causes"].items()}
    elif axis == "where":
        rules = {k: [v["name"], *bank["site_checks"][k]] for k, v in bank["sites"].items()}
    else:
        causes = {x["cause"] for x in previous.get("why", []) if x}
        sites = {x["site"] for x in previous.get("where", []) if x}
        rules = {k: v["name"] for k, v in bank["operations"].items()}
        relevant = [k for k, v in bank["operations"].items()
                    if (not causes or v["cause"] in causes) and (not sites or v["site"] in sites)]
        ranked = sorted(relevant, key=lambda k: (k not in NEW, -support.get(k, {}).get("families", 0), k))
        for k in ranked[:6]:
            rules[k] = [rules[k], *bank["checks"][k]]
    return {"rules": rules, "visible_history_by_label": support}
