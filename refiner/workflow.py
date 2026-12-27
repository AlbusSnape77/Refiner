"""Run a draft through Refiner using caller-provided generation and isolated execution."""
from collections import Counter
from difflib import SequenceMatcher

from .diagnosis import diagnose, handoff, require
from .memory import library


def edit_evidence(before, after, edits):
    if after is None:
        return {'file_changed':None, 'sites':['no_delivery'] * len(edits)}
    changes = [op for op in SequenceMatcher(None,before.splitlines(),after.splitlines(),
                                             autojunk=False).get_opcodes() if op[0]!='equal']
    states = []
    for edit in edits:
        start, end = edit['start']-1, edit['end']
        if any(a < end and b > start and a != b for _,a,b,_,_ in changes):
            state = 'original_span_changed'
        elif any(kind=='insert' and start<a<end for kind,a,_,_,_ in changes):
            state = 'inserted_inside_span'
        elif any(kind=='insert' and ((a==start and edit['action']=='insert_before')
                                     or (a==end and edit['action']=='insert_after'))
                 for kind,a,_,_,_ in changes):
            state = 'insertion_at_requested_boundary'
        elif any(kind=='insert' and a in (start,end) for kind,a,_,_,_ in changes):
            state = 'anchor_intact_adjacent_insertion'
        else:
            state = 'unchanged'
        states.append(state)
    return {'file_changed':before!=after,'sites':states}


def alignment(before, after, stages, previous, current):
    edits = [e for item in stages.get("how", []) if item for e in item["edits"]]
    evidence = edit_evidence(before, after, edits)
    # Textual compliance is a diagnostic, never an acceptance criterion.
    evidence["replacement_present"] = [
        e["replacement"].strip() in after if after and e["action"] != "delete" else None for e in edits]
    comparisons = []
    for old, new in zip(previous, current, strict=True):
        require((old["input"], old["expected"]) == (new["input"], new["expected"]), "复测对象不一致")
        if old.get("passed"):
            change = "preserved" if new.get("passed") else "regressed"
        elif new.get("passed"):
            change = "fixed"
        else:
            change = "unchanged_failure" if old == new else "changed_failure"
        comparisons.append(dict(input=old["input"], expected=old["expected"], change=change,
                                before=old.get("actual", old.get("status")), after=new.get("actual", new.get("status"))))
    return dict(edit_evidence=evidence, observations=comparisons, counts=dict(Counter(x["change"] for x in comparisons)))


def repair(statement, language, draft, *, family, generate, observe, accept, bank=None, rounds=3):
    """Repair a draft. Only observe() supplies visible cases. accept() returns a boolean."""
    require(type(rounds) is int and 1 <= rounds <= 3, "Expected one to three rounds")
    require(isinstance(draft, str) and draft.strip(), "Empty draft")
    require(isinstance(family, str) and family.strip(), "Missing task family")
    require(language in ("python", "cpp", "java"), "Unsupported language")

    def judge(code):
        passed = accept(code)
        require(type(passed) is bool, "Acceptance must return True or False")
        return passed

    def visible(code):
        rows = []
        for obs in observe(code):
            require(type(obs["passed"]) is bool, "Expected a visible verdict")
            require(isinstance(obs["input"], str) and isinstance(obs["expected"], str),
                    "Expected text input and output")
            rows.append({k: obs[k] for k in ("input", "expected", "actual", "status", "passed") if k in obs})
        return rows

    history = []
    if judge(draft):
        return dict(program=draft, passed=True, history=history)
    if bank is None:
        bank = library()
    public = dict(statement=statement, language=language, program=draft, observations=visible(draft))
    for n in range(1, rounds + 1):
        stages = diagnose(public, bank, family, history, generate)
        code = generate("coder", handoff(public, stages))
        if not isinstance(code, str) or not code.strip():
            history.append({"round": n, "guidance": stages, "status": "no program delivered"})
            continue
        passed = judge(code)
        updated = visible(code)
        review = alignment(public["program"], code, stages, public["observations"], updated)
        history.append(dict(round=n, guidance=stages, review=review))
        public.update(program=code, observations=updated)
        if passed:
            return dict(program=code, passed=True, history=history)
    return dict(program=public["program"], passed=False, history=history)
