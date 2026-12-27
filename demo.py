"""Offline fixture. All model replies and execution observations are scripted."""
import json

from refiner import repair

TASK = "Read a nonnegative integer n and print its remainder modulo 7."
DRAFT = "mod = 8\nprint(int(input()) % mod)\n"
FIXED = DRAFT.replace("mod = 8", "mod = 7")

ITEMS = {
    "why": dict(cause="C5", requirement="Compute n modulo 7.",
                mechanism="The program reduces n modulo 8.",
                prediction="At n=7 the program prints 7 instead of 0.", witness=1),
    "where": dict(site="L3", origin=1, quote="mod = 8", symptom=2, linked=[], variables=["mod"]),
    "how": dict(operation="56", mode="local", strategy="Use the modulus in the statement.",
                edits=[dict(start=1, end=1, action="replace", replacement="mod = 7")],
                probe_input="7", predicted_output="0", check="The remainder on a multiple of 7 is zero."),
}


def generate(stage, messages):
    if stage == "coder":
        plan = json.loads(messages[1]["content"])["guidance"]["how"][0]
        return DRAFT.replace("mod = 8", plan["edits"][0]["replacement"])
    return json.dumps(dict(diagnosis=stage, items=[ITEMS[stage]]))


def observe(code):
    actual = {DRAFT: "7", FIXED: "0"}[code]
    return [dict(input="7", expected="0", actual=actual, passed=actual == "0")]


def accept(code):
    return code == FIXED


if __name__ == "__main__":
    result = repair(TASK, "python", DRAFT, family="demo", generate=generate, observe=observe, accept=accept)
    print(result["history"][0]["review"]["counts"])
    print(result["program"])
