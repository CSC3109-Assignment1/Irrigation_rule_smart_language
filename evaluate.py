"""Measures code before/after optimization and checks that action logs are identical."""
import glob
import os
import random
from compiler import compile_source
from codegen import static_stats
from simulator import simulate
import json

PROGRAMS = ["v01_wheat", "v03_rice_topup", "v08_priority_overlap", "v09_variables_units",
            "v10_nested", "v11_test_mode_removed", "v12_many_sensors"]


def build(source, opt, strategy):
    checker, units, spills = compile_source(source, opt, strategy)
    stats = {"spills": spills, "instructions": 0, "memory": 0, "static_reads": 0}
    for _, _, asm in units:
        for k, v in static_stats(asm).items():
            stats[k] += v
    return checker, units, stats


def random_scenario(checker, rng):
    sensors = {}
    for name, s in checker.sensors.items():
        low, high = s["low"] / s["scale"], s["high"] / s["scale"]
        values = []
        for _ in range(12):                 # a new value on every read
            p = rng.random()
            values.append(None if p < 0.03 else high + 50 if p < 0.05 else rng.randint(int(low), int(high)))
        sensors[name] = values
    return {"time": f"{rng.randrange(24):02d}:{rng.randrange(60):02d}", "sensors": sensors}


def main():
    rows, alloc, same, total = [], [], 0, 0
    for name in PROGRAMS:
        with open(f"tests/valid/{name}.irr", encoding="utf-8") as f:
            source = f.read()
        with open(f"tests/valid/{name}.json", encoding="utf-8") as f:
            scenario = json.load(f)["scenario"]
        result = {}
        for opt in (False, True):
            for strategy in ("local", "colour"):
                checker, units, st = build(source, opt, strategy)
                log, run = simulate(checker, units, scenario)
                st.update(run, log=log, units=units)
                result[opt, strategy] = st
        b, a = result[False, "colour"], result[True, "colour"]
        rows.append((name[4:], b, a))
        alloc.append((name[4:], result[True, "local"], result[True, "colour"]))
        rng = random.Random(3201)
        for _ in range(300):
            sc = random_scenario(checker, rng)
            runs = [simulate(checker, r["units"], sc) for r in result.values()]
            total += 1
            same += all(x[0] == runs[0][0] and x[1]["reads"] == runs[0][1]["reads"] for x in runs)

    print("BEFORE -> AFTER optimization (graph colouring)")
    print(f"{'program':<20}{'instr':>10}{'cost':>12}{'spills':>9}{'reads':>8}  log")
    for name, b, a in rows:
        pair = lambda k: f"{b[k]}->{a[k]}"
        print(f"{name:<20}{pair('instructions'):>10}{pair('cost'):>12}{pair('spills'):>9}"
              f"{pair('reads'):>8}  {'same' if b['log'] == a['log'] else 'DIFFERENT'}")
    print("\nRegister allocation (optimized code): local vs colouring")
    print(f"{'program':<20}{'instr':>10}{'LD+ST':>10}{'cost':>12}{'spills':>9}")
    for name, l, c in alloc:
        pair = lambda k: f"{l[k]} / {c[k]}"
        print(f"{name:<20}{pair('instructions'):>10}{pair('memory'):>10}{pair('cost'):>12}{pair('spills'):>9}")
    print(f"\nRandom field test: {same}/{total} scenarios gave identical action logs and read counts")
    print("(4 builds each: not optimized / optimized x local / colouring)")
    os.makedirs("output", exist_ok=True)
    with open("output/action_logs.txt", "w", encoding="utf-8") as f:
        for name, b, a in rows:
            f.write(f"=== {name}\n-- before optimization\n" + "\n".join(b["log"]) +
                    "\n-- after optimization\n" + "\n".join(a["log"]) + "\n\n")


if __name__ == "__main__":
    main()
