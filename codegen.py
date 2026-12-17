"""Code generator for AquaRISC-4 (our own target machine, registers R0..R3)."""
from dataclasses import dataclass
from tac import Instr, basic_blocks, successors, liveness, uses_of, is_var

REGS = ["R0", "R1", "R2", "R3"]
ALU = {"+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV", "<": "CLT", "<=": "CLE", ">": "CGT",
       ">=": "CGE", "=": "CEQ", "!=": "CNE", "and": "AND", "or": "OR"}
SWAP = {"+": "+", "*": "*", "=": "=", "!=": "!=", "and": "and", "or": "or",
        "<": ">", ">": "<", "<=": ">=", ">=": "<="}
COST = {"LDI": 1, "MOV": 1, "LD": 3, "ST": 3, "ADD": 1, "SUB": 1, "MUL": 3, "DIV": 6,
        "CLT": 1, "CLE": 1, "CGT": 1, "CGE": 1, "CEQ": 1, "CNE": 1, "AND": 1, "OR": 1,
        "NOT": 1, "SENS": 20, "FLT": 20, "CLK": 2, "JMP": 2, "JZ": 2, "RUN": 5, "STOP": 5,
        "WAIT": 1, "ALERT": 5, "HALT": 1, "LABEL": 0}


@dataclass
class Machine:
    op: str
    args: tuple
    line: int

    def text(self):
        if self.op == "LABEL":
            return f"{self.args[0]}:"
        shown = []
        for a in self.args:
            if isinstance(a, (int, float)):
                shown.append(f"#{a:g}")
            elif self.op == "ALERT":
                shown.append(f'"{a}"')
            else:
                shown.append(a)
        return f"    {self.op:<6}{', '.join(shown):<26}; line {self.line}"


def legalize(code):
    """Make sure constants only appear where the machine allows them."""
    out, n = [], 0

    def into_temp(value, line):
        nonlocal n
        n += 1
        out.append(Instr("copy", f"k{n}", (value,), line))
        return f"k{n}"

    for i in code:
        if i.op == "bin":
            op, a, b = i.args
            if not is_var(a) and is_var(b) and op in SWAP:
                op, a, b = SWAP[op], b, a
            if not is_var(a):
                a = into_temp(a, i.line)
            i = Instr("bin", i.dest, (op, a, b), i.line)
        elif i.op == "ifz" and not is_var(i.args[0]):
            i = Instr("ifz", None, (into_temp(i.args[0], i.line), i.args[1]), i.line)
        elif i.op == "not" and not is_var(i.args[0]):
            i = Instr("not", i.dest, (into_temp(i.args[0], i.line),), i.line)
        out.append(i)
    return out


def select(i, reg, emit):
    """Instruction selection: one TAC line -> machine instruction(s)."""
    r = lambda x: reg[x] if is_var(x) else x
    a = i.args
    if i.op == "label":
        emit("LABEL", a[0])
    elif i.op == "copy":
        if not is_var(a[0]):
            emit("LDI", reg[i.dest], a[0])
        elif reg[i.dest] != reg[a[0]]:
            emit("MOV", reg[i.dest], reg[a[0]])
    elif i.op == "bin":
        emit(ALU[a[0]], reg[i.dest], r(a[1]), r(a[2]))
    elif i.op == "not":
        emit("NOT", reg[i.dest], r(a[0]))
    elif i.op == "read":
        emit("SENS", reg[i.dest], a[0])
    elif i.op == "faulty":
        emit("FLT", reg[i.dest], a[0])
    elif i.op == "clock":
        emit("CLK", reg[i.dest])
    elif i.op == "load":
        emit("LD", reg[i.dest], f"[{a[0]}]")
    elif i.op == "store":
        emit("ST", f"[{a[0]}]", r(a[1]))
    elif i.op == "goto":
        emit("JMP", a[0])
    elif i.op == "ifz":
        emit("JZ", r(a[0]), a[1])
    elif i.op == "run":
        emit("RUN", a[0], r(a[1]))
    elif i.op == "wait":
        emit("WAIT", r(a[0]))
    elif i.op == "stop":
        emit("STOP", a[0])
    elif i.op == "alert":
        emit("ALERT", a[0])
    elif i.op == "halt":
        emit("HALT")


# ---------- strategy A: local allocation, evict the value used farthest away ----------
def local_allocation(code):
    code = legalize(code)
    blocks = basic_blocks(code)
    live_out = liveness(blocks)
    asm, spills = [], 0
    for block, out in zip(blocks, live_out):
        holds, dirty = {}, set()                   # variable -> register
        line = 0

        def emit(op, *args):
            asm.append(Machine(op, args, line))

        def next_use(v, at):
            for k in range(at, len(block)):
                if v in uses_of(block[k]):
                    return k
                if block[k].dest == v:
                    return 999
            return 998 if v in out else 999

        def get_register(at, locked):
            nonlocal spills
            for r in REGS:
                if r not in holds.values():
                    return r
            victim = max((v for v in holds if v not in locked), key=lambda v: next_use(v, at))
            r = holds.pop(victim)
            if victim in dirty and next_use(victim, at) < 999:
                emit("ST", f"[{victim}]", r)
                spills += 1
            dirty.discard(victim)
            return r

        def flush():
            for v in sorted(dirty):
                if v in out:
                    emit("ST", f"[{v}]", holds[v])
            dirty.clear()

        for k, i in enumerate(block):
            line = i.line
            used = uses_of(i)
            for v in used:
                if v not in holds:
                    holds[v] = get_register(k, used)
                    emit("LD", holds[v], f"[{v}]")
            reg = dict(holds)
            for v in used:                          # free registers of finished values
                if next_use(v, k + 1) == 999:
                    holds.pop(v, None)
                    dirty.discard(v)
            if i.dest:
                if i.dest not in holds:
                    holds[i.dest] = get_register(k + 1, [])
                reg[i.dest] = holds[i.dest]
            if i.op in ("goto", "ifz", "halt"):
                flush()
            select(i, reg, emit)
            if i.dest:
                dirty.add(i.dest)
                if next_use(i.dest, k + 1) == 999:
                    holds.pop(i.dest)
                    dirty.discard(i.dest)
        flush()
    return asm, spills


# ---------- strategy B: graph colouring with spilling ----------
def interference(code):
    blocks = basic_blocks(code)
    graph = {}
    for block, out in zip(blocks, liveness(blocks)):
        live = set(out)
        for i in reversed(block):
            for v in uses_of(i) + ([i.dest] if i.dest else []):
                graph.setdefault(v, set())
            if i.dest:
                for other in live - {i.dest}:
                    if not (i.op == "copy" and other == i.args[0]):
                        graph.setdefault(other, set()).add(i.dest)
                        graph[i.dest].add(other)
                live.discard(i.dest)
            live |= set(uses_of(i))
    return graph


def colour(graph, protected):
    work = {v: set(n) for v, n in graph.items()}
    stack = []
    while work:
        easy = sorted(v for v in work if len(work[v]) < len(REGS))
        if easy:
            v = easy[0]
        else:                       # choose a spill candidate: most neighbours
            pool = [v for v in work if v not in protected] or list(work)
            v = max(sorted(pool), key=lambda x: len(work[x]))
        stack.append(v)
        for other in work.pop(v):
            work[other].discard(v)
    colours, failed = {}, []
    for v in reversed(stack):
        taken = {colours.get(n) for n in graph[v]}
        free = [r for r in REGS if r not in taken]
        if free:
            colours[v] = free[0]
        else:
            failed.append(v)
    return colours, failed


def insert_spill_code(code, victim, counter):
    out = []
    for i in code:
        args = i.args
        if victim in uses_of(i):
            counter[0] += 1
            small = f"s{counter[0]}"
            out.append(Instr("load", small, (victim,), i.line))
            args = tuple(small if a == victim else a for a in args)
        if i.dest == victim:
            counter[0] += 1
            small = f"s{counter[0]}"
            out.append(Instr(i.op, small, args, i.line))
            out.append(Instr("store", None, (victim, small), i.line))
        else:
            out.append(Instr(i.op, i.dest, args, i.line))
    return out


def graph_colouring(code):
    code = legalize(code)
    counter, spilled = [0], 0
    while True:
        graph = interference(code)
        protected = {v for v in graph if v.startswith("s") and v[1:].isdigit()}
        colours, failed = colour(graph, protected)
        if not failed:
            break
        candidates = [v for v in failed if v not in protected] or \
                     [v for v in graph if v not in protected]
        victim = max(sorted(candidates), key=lambda v: len(graph[v]))
        code = insert_spill_code(code, victim, counter)
        spilled += 1
    asm = []
    for i in code:
        select(i, colours, lambda op, *a, i=i: asm.append(Machine(op, a, i.line)))
    return asm, spilled


STRATEGIES = {"local": local_allocation, "colour": graph_colouring}


def listing(asm):
    return "\n".join(m.text() for m in asm)


def static_stats(asm):
    real = [m for m in asm if m.op != "LABEL"]
    return {"instructions": len(real),
            "memory": sum(m.op in ("LD", "ST") for m in real),
            "static_reads": sum(m.op in ("SENS", "FLT") for m in real)}
