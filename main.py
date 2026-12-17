"""Command line:  python main.py FILE.irr [--tokens --tree --tac --flow --asm --run SCENARIO.json]"""
import argparse
import json
import sys
from frontend import analyse, report
from tac import generate, listing, flow_text, flow_dot
from optimizer import optimize
from codegen import STRATEGIES, listing as asm_listing, static_stats
from simulator import simulate


def main():
    p = argparse.ArgumentParser(description="Irrigation Rule Language compiler")
    p.add_argument("file")
    for flag in ("tokens", "tree", "tac", "flow", "dot", "asm", "no-opt"):
        p.add_argument("--" + flag, action="store_true")
    p.add_argument("--alloc", choices=STRATEGIES, default="colour")
    p.add_argument("--run", metavar="SCENARIO.json")
    a = p.parse_args()

    with open(a.file, encoding="utf-8") as f:
        tokens, tree, checker, errors = analyse(f.read())
    if a.tokens:
        for t in tokens:
            print(f"{t.line:>3}  {t.kind:<10} {t.text}")
    if errors or checker.warnings:
        print(report(errors, checker.warnings))
    if errors:
        print(f"\n{len(errors)} error(s). Nothing was sent to the pumps.")
        sys.exit(1)
    print(f"OK: {a.file} passed all checks ({len(checker.rules)} rule(s)).")
    if a.tree:
        print(tree.show())
    units = []
    for rule, field, code in generate(checker):
        if not a.no_opt:
            code = optimize(code)
        asm, spills = STRATEGIES[a.alloc](code)
        units.append((rule, field, asm))
        title = f"\n===== rule {rule} ({'not optimized' if a.no_opt else 'optimized'}) ====="
        if a.tac or a.flow or a.dot or a.asm:
            print(title)
        if a.tac:
            print(listing(code))
        if a.flow:
            print(flow_text(code))
        if a.dot:
            print(flow_dot(code))
        if a.asm:
            print(asm_listing(asm))
            print(f"; {static_stats(asm)}  spills={spills}")
    if a.run:
        with open(a.run, encoding="utf-8") as f:
            log, stats = simulate(checker, units, json.load(f))
        print("\n===== pump action log =====")
        print("\n".join(log) or "(no pump action)")
        print(f"\nexecuted={stats['executed']}  cost={stats['cost']}  sensor reads={stats['reads']}")


if __name__ == "__main__":
    main()
