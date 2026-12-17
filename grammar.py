"""Grammar analysis: FIRST, FOLLOW, LL(1) table and conflict check."""
import csv

GRAMMAR = """
program    -> item program | eps
item       -> field_decl | pump_decl | sensor_decl | let_stmt | rule_decl
field_decl -> field ID crop ID
pump_decl  -> pump ID on ID max NUMBER UNIT
sensor_decl-> sensor ID on ID unit UNIT from signed to signed
signed     -> NUMBER | - NUMBER
rule_decl  -> rule ID for ID prio block end
prio       -> priority NUMBER | eps
block      -> stmt block | eps
stmt       -> let_stmt | set_stmt | when_stmt | repeat_stmt | run_stmt | stop_stmt | wait_stmt | alert_stmt
let_stmt   -> let ID = expr
set_stmt   -> set ID = expr
when_stmt  -> when expr then block else_part end
else_part  -> otherwise block | eps
repeat_stmt-> repeat until expr max NUMBER times block end
run_stmt   -> run ID for expr
stop_stmt  -> stop ID
wait_stmt  -> wait expr
alert_stmt -> alert STRING
expr       -> and_expr expr'
expr'      -> or and_expr expr' | eps
and_expr   -> not_expr and_expr'
and_expr'  -> and not_expr and_expr' | eps
not_expr   -> not not_expr | comparison
comparison -> sum cmp_tail
cmp_tail   -> relop sum | between sum and sum | is faulty | eps
relop      -> < | <= | > | >= | = | !=
sum        -> term sum'
sum'       -> + term sum' | - term sum' | eps
term       -> factor term'
term'      -> * factor term' | / factor term' | eps
factor     -> NUMBER unit_part | CLOCK | ID | time | - factor | ( expr )
unit_part  -> UNIT | eps
"""

# A first idea that we rejected: no 'end' word, and separate rules for conditions.
REJECTED = """
stmt       -> when cond then stmt else_part | stop ID
else_part  -> otherwise stmt | eps
cond       -> ( cond ) | arith < arith
arith      -> ( arith ) | NUMBER
"""

EPS, END = "eps", "$"


def load(text):
    rules = {}
    for line in text.strip().splitlines():
        left, right = line.split("->")
        rules[left.strip()] = [alt.split() for alt in right.split(" | ")]
    return rules


def first_of(symbols, first, rules):
    result = set()
    for s in symbols:
        if s == EPS:
            continue
        f = first[s] if s in rules else {s}
        result |= f - {EPS}
        if EPS not in f:
            return result
    return result | {EPS}


def analyse(text):
    rules = load(text)
    first = {n: set() for n in rules}
    follow = {n: set() for n in rules}
    follow[next(iter(rules))].add(END)
    changed = True
    while changed:
        changed = False
        for left, alts in rules.items():
            for alt in alts:
                new = first_of(alt, first, rules)
                if not new <= first[left]:
                    first[left] |= new
                    changed = True
                for i, s in enumerate(alt):
                    if s not in rules:
                        continue
                    rest = first_of(alt[i+1:], first, rules)
                    new = rest - {EPS}
                    if EPS in rest:
                        new |= follow[left]
                    if not new <= follow[s]:
                        follow[s] |= new
                        changed = True
    table, conflicts = {}, []
    for left, alts in rules.items():
        for alt in alts:
            f = first_of(alt, first, rules)
            look = (f - {EPS}) | (follow[left] if EPS in f else set())
            for t in sorted(look):
                if (left, t) in table and table[left, t] != alt:
                    conflicts.append((left, t, table[left, t], alt))
                table[left, t] = alt
    return rules, first, follow, table, conflicts


def main():
    rules, first, follow, table, conflicts = analyse(GRAMMAR)
    print(f"Non-terminals: {len(rules)}   Productions: {sum(map(len, rules.values()))}")
    print(f"Table entries: {len(table)}   LL(1) conflicts: {len(conflicts)}")
    print("=> The grammar is LL(1)\n" if not conflicts else "=> NOT LL(1)\n")
    show = lambda s: "{ " + "  ".join(sorted(s)) + " }"
    for n in rules:
        print(f"FIRST({n}) = {show(first[n])}\nFOLLOW({n}) = {show(follow[n])}")
    terms = sorted({t for _, t in table})
    with open("output/parsing_table.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["non-terminal"] + terms)
        for n in rules:
            w.writerow([n] + [f"{n} -> {' '.join(table[n, t])}" if (n, t) in table else "" for t in terms])
    print("\nFull parsing table saved in output/parsing_table.csv")
    bad = analyse(REJECTED)[4]
    print(f"\nRejected design: {len(bad)} conflicts")
    for n, t, a, b in bad:
        print(f"  [{n}, {t}]  {' '.join(a)}   vs   {' '.join(b)}")


if __name__ == "__main__":
    main()
