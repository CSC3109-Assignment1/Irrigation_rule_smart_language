"""Runs every test program and compares expected output with actual output."""
import glob
import json
import os
from compiler import compile_source, CompileError
from frontend import analyse, report
from simulator import simulate


def main():
    passed = total = 0
    out = []
    for path in sorted(glob.glob("tests/valid/*.irr") + glob.glob("tests/invalid/*.irr")):
        name = os.path.basename(path)[:-4]
        with open(path, encoding="utf-8") as f:
            source = f.read()
        with open(path[:-4] + ".json", encoding="utf-8") as f:
            spec = json.load(f)
        if "scenario" in spec:                                  # valid program
            ok = True
            actual = []
            try:
                for opt in (False, True):
                    for strategy in ("local", "colour"):
                        checker, units, _ = compile_source(source, opt, strategy)
                        log, _ = simulate(checker, units, spec["scenario"])
                        ok = ok and log == spec["expected"]
                        actual = log
            except CompileError as e:
                ok, actual = False, str(e).splitlines()
        else:                                                    # invalid program
            _, _, checker, errors = analyse(source)
            text = report(errors, checker.warnings)
            actual = text.splitlines()
            ok = bool(errors) and all(x in text for x in spec["expected"])
        total += 1
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
        out += [f"=== {name}: {'PASS' if ok else 'FAIL'}", "expected:"]
        out += ["   " + x for x in spec["expected"]] + ["actual:"] + ["   " + x for x in actual] + [""]
    print(f"\n{passed}/{total} tests passed")
    os.makedirs("output", exist_ok=True)
    with open("output/test_results.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(out) + f"\n{passed}/{total} tests passed\n")
    raise SystemExit(passed != total)


if __name__ == "__main__":
    main()
