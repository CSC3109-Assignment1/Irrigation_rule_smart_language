"""Optimizer. Golden rule: never touch read, faulty, clock, run, stop, wait, alert
that can actually execute. Only pure calculations may change."""
from tac import Instr, basic_blocks, successors, liveness, is_var

PURE = {"copy", "bin", "not"}


def calculate(op, a, b):
    table = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b,
             "<": lambda: a < b, "<=": lambda: a <= b, ">": lambda: a > b, ">=": lambda: a >= b,
             "=": lambda: a == b, "!=": lambda: a != b,
             "and": lambda: bool(a and b), "or": lambda: bool(a or b)}
    v = table[op]()
    return int(v) if isinstance(v, bool) else v


def constant_folding(code):
    """1. Calculate fixed expressions now, and pass constants on."""
    times = {}
    for i in code:
        if i.dest:
            times[i.dest] = times.get(i.dest, 0) + 1
    known, out = {}, []
    for i in code:
        args = tuple(known.get(a, a) if is_var(a) and k in positions(i) else a
                     for k, a in enumerate(i.args))
        new = Instr(i.op, i.dest, args, i.line)
        if new.op == "bin" and not is_var(args[1]) and not is_var(args[2]):
            new = Instr("copy", i.dest, (calculate(args[0], args[1], args[2]),), i.line)
        elif new.op == "not" and not is_var(args[0]):
            new = Instr("copy", i.dest, (int(not args[0]),), i.line)
        if new.op == "copy" and not is_var(new.args[0]) and times[new.dest] == 1:
            known[new.dest] = new.args[0]
        out.append(new)
    return out


def positions(i):
    return {"bin": (1, 2), "copy": (0,), "not": (0,), "ifz": (0,),
            "run": (1,), "wait": (0,)}.get(i.op, ())


def simplify(code):
    """2. Algebra: x+0, x*1, c and 1, c or 0 do nothing."""
    out = []
    for i in code:
        if i.op == "bin":
            op, a, b = i.args
            same = None
            if (op in "+-" and b == 0) or (op in "*/" and b == 1):
                same = a
            elif op == "+" and a == 0 or op == "*" and a == 1:
                same = b
            elif op == "and" and b == 1 or op == "or" and b == 0:
                same = a
            elif op == "and" and a == 1 or op == "or" and a == 0:
                same = b
            if same is not None:
                i = Instr("copy", i.dest, (same,), i.line)
        out.append(i)
    return out


def common_subexpressions(code):
    """3. Inside one block, do not calculate the same thing twice."""
    out = []
    for block in basic_blocks(code):
        seen, alias = {}, {}
        for i in block:
            args = tuple(alias.get(a, a) if k in positions(i) and is_var(a) else a
                         for k, a in enumerate(i.args))
            i = Instr(i.op, i.dest, args, i.line)
            key = (i.op, i.args) if i.op in ("bin", "not") else None
            if i.dest:                       # old facts about this name are now wrong
                seen = {k: v for k, v in seen.items() if v != i.dest and i.dest not in k[1]}
                alias = {k: v for k, v in alias.items() if i.dest not in (k, v)}
            if key and key in seen:
                i = Instr("copy", i.dest, (seen[key],), i.line)
                if i.dest.startswith("t") and seen[key].startswith("t"):
                    alias[i.dest] = seen[key]
            elif key and i.dest not in i.args:
                seen[key] = i.dest
            out.append(i)
    return out


def remove_unreachable(code):
    """4. Decide fixed branches, delete code that can never run, tidy jumps."""
    fixed = []
    for i in code:
        if i.op == "ifz" and not is_var(i.args[0]):
            if not i.args[0]:
                fixed.append(Instr("goto", None, (i.args[1],), i.line))
            continue
        fixed.append(i)
    blocks = basic_blocks(fixed)
    succ = successors(blocks)
    seen, todo = set(), [0]
    while todo:
        b = todo.pop()
        if b not in seen:
            seen.add(b)
            todo += succ[b]
    code = [i for n, b in enumerate(blocks) if n in seen for i in b]
    out = []
    for n, i in enumerate(code):
        if i.op == "goto":
            j = n + 1
            while j < len(code) and code[j].op == "label" and code[j].args[0] != i.args[0]:
                j += 1
            if j < len(code) and code[j].op == "label" and code[j].args[0] == i.args[0]:
                continue
        out.append(i)
    targets = {i.args[-1] for i in out if i.op in ("goto", "ifz")}
    return [i for i in out if i.op != "label" or i.args[0] in targets]


def remove_dead_code(code):
    """5. Delete calculations whose result is never used."""
    blocks = basic_blocks(code)
    out_sets = liveness(blocks)
    result = []
    from tac import uses_of
    for block, live in zip(blocks, out_sets):
        live, kept = set(live), []
        for i in reversed(block):
            if i.op in PURE and i.dest not in live:
                continue
            live.discard(i.dest)
            live |= set(uses_of(i))
            kept.append(i)
        result += reversed(kept)
    return result


PASSES = [("constant folding", constant_folding), ("algebraic simplification", simplify),
          ("common subexpression", common_subexpressions),
          ("unreachable code", remove_unreachable), ("dead code", remove_dead_code)]


def optimize(code, log=None):
    while True:
        before = [i.text() for i in code]
        for name, step in PASSES:
            old = [i.text() for i in code]
            code = step(code)
            if log is not None and old != [i.text() for i in code]:
                log[name] = log.get(name, 0) + 1
        if before == [i.text() for i in code]:
            return code
