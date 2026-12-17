"""Intermediate code: three-address code, basic blocks and flow graph."""
from dataclasses import dataclass
from semantic import UNIT_TABLE, minutes


@dataclass
class Instr:
    op: str
    dest: str = None
    args: tuple = ()
    line: int = 0          # source line, so every instruction can be traced

    def text(self):
        a = [fmt(x) for x in self.args]
        o = self.op
        if o == "label":
            return f"{a[0]}:"
        if o == "copy":
            return f"{self.dest} = {a[0]}"
        if o in ("read", "faulty", "load"):
            return f"{self.dest} = {o} {a[0]}"
        if o == "clock":
            return f"{self.dest} = clock"
        if o == "not":
            return f"{self.dest} = not {a[0]}"
        if self.dest and len(a) == 3:
            return f"{self.dest} = {a[1]} {a[0]} {a[2]}"
        if o == "ifz":
            return f"ifFalse {a[0]} goto {a[1]}"
        if o == "alert":
            return f'alert "{a[0]}"'
        return (o + " " + ", ".join(a)).strip()


def fmt(x):
    return f"{x:g}" if isinstance(x, (int, float)) else str(x)


class Generator:
    def __init__(self, checker):
        self.checker = checker
        self.t = self.l = 0

    def temp(self):
        self.t += 1
        return f"t{self.t}"

    def label(self):
        self.l += 1
        return f"L{self.l}"

    def emit(self, op, dest=None, *args, line=0):
        self.code.append(Instr(op, dest, args, line))

    def rule(self, node):
        self.code, self.scope, self.count = [], [{}], 0
        # shared values become local copies; the optimizer removes the extra work
        for name, c in self.checker.constants.items():
            if uses(node, name):
                self.emit("copy", name + ".g", self.checker.constant(c["node"]), line=c["node"].line)
                self.scope[0][name] = name + ".g"
        self.block(node.children[2])
        self.emit("halt", line=node.line)
        return self.code

    def block(self, block):
        self.scope.append({})
        for s in block.children:
            self.statement(s)
        self.scope.pop()

    def lookup(self, name):
        for level in reversed(self.scope):
            if name in level:
                return level[name]

    def statement(self, s):
        ln = s.line
        if s.kind in ("let", "set"):
            value = self.value(s.children[0])
            if s.kind == "let":
                self.count += 1
                self.scope[-1][s.value] = f"{s.value}.{self.count}"
            self.emit("copy", self.lookup(s.value), value, line=ln)
        elif s.kind == "when":
            other, done = self.label(), self.label()
            self.emit("ifz", None, self.value(s.children[0]), other, line=ln)
            self.block(s.children[1])
            self.emit("goto", None, done, line=ln)
            self.emit("label", None, other, line=ln)
            if len(s.children) == 3:
                self.block(s.children[2])
            self.emit("label", None, done, line=ln)
        elif s.kind == "repeat":
            top, body, fail, done = (self.label() for _ in range(4))
            counter = self.temp()
            self.emit("copy", counter, 0, line=ln)
            self.emit("label", None, top, line=ln)
            cond = self.value(s.children[0])
            self.emit("ifz", None, cond, body, line=ln)
            self.emit("goto", None, done, line=ln)
            self.emit("label", None, body, line=ln)
            more = self.temp()
            self.emit("bin", more, "<", counter, s.value, line=ln)
            self.emit("ifz", None, more, fail, line=ln)
            self.block(s.children[1])
            self.emit("bin", counter, "+", counter, 1, line=ln)
            self.emit("goto", None, top, line=ln)
            self.emit("label", None, fail, line=ln)
            self.emit("alert", None, f"target not reached after {s.value} tries", line=ln)
            self.emit("label", None, done, line=ln)
        elif s.kind == "run":
            self.emit("run", None, s.value, self.value(s.children[0]), line=ln)
        elif s.kind == "stop":
            self.emit("stop", None, s.value, line=ln)
        elif s.kind == "wait":
            self.emit("wait", None, self.value(s.children[0]), line=ln)
        elif s.kind == "alert":
            self.emit("alert", None, s.value, line=ln)

    def value(self, n):
        """Generate code for an expression and return where the answer is."""
        ln = n.line
        if n.kind == "number":
            return n.amount * (UNIT_TABLE[n.written_unit][1] if n.written_unit else 1)
        if n.kind == "clocktime":
            return minutes(n.value)
        if n.kind == "name":
            found = self.lookup(n.value)
            if found:
                return found
            t = self.temp()
            self.emit("read", t, n.value, line=ln)       # every mention = one real read
            return t
        t_args = None
        if n.kind == "now":
            t = self.temp()
            self.emit("clock", t, line=ln)
        elif n.kind == "faulty":
            t = self.temp()
            self.emit("faulty", t, n.children[0].value, line=ln)
        elif n.kind == "not":
            a = self.value(n.children[0])
            t = self.temp()
            self.emit("not", t, a, line=ln)
        elif n.kind == "neg":
            a = self.value(n.children[0])
            t = self.temp()
            self.emit("bin", t, "-", 0, a, line=ln)
        elif n.kind == "between":
            x, low, high = (self.value(c) for c in n.children)
            p, q, t = self.temp(), self.temp(), self.temp()
            self.emit("bin", p, ">=", x, low, line=ln)
            self.emit("bin", q, "<=", x, high, line=ln)
            self.emit("bin", t, "and", p, q, line=ln)
        else:
            a, b = self.value(n.children[0]), self.value(n.children[1])
            t = self.temp()
            self.emit("bin", t, n.value, a, b, line=ln)
        return t


def uses(node, name):
    return (node.kind == "name" and node.value == name) or any(uses(c, name) for c in node.children)


def generate(checker):
    """One code list per rule, highest priority first."""
    gen = Generator(checker)
    rules = sorted(checker.rules, key=lambda r: -r.children[1].value)
    return [(r.value, r.children[0].value, gen.rule(r)) for r in rules]


# ---------- flow analysis ----------
def basic_blocks(code):
    leaders = {0}
    for i, ins in enumerate(code):
        if ins.op == "label":
            leaders.add(i)
        if ins.op in ("goto", "ifz", "halt") and i + 1 < len(code):
            leaders.add(i + 1)
    starts = sorted(leaders)
    return [code[a:b] for a, b in zip(starts, starts[1:] + [len(code)])]


def successors(blocks):
    where = {b[0].args[0]: i for i, b in enumerate(blocks) if b and b[0].op == "label"}
    result = []
    for i, b in enumerate(blocks):
        last = b[-1]
        if last.op == "goto":
            result.append([where[last.args[0]]])
        elif last.op == "ifz":
            nxt = [i + 1, where[last.args[1]]]
            result.append(sorted(set(nxt)))
        elif last.op == "halt":
            result.append([])
        else:
            result.append([i + 1] if i + 1 < len(blocks) else [])
    return result


def is_var(x):
    return isinstance(x, str)


def uses_of(ins):
    if ins.op == "bin":
        picked = ins.args[1:]
    elif ins.op in ("copy", "not", "wait", "store"):
        picked = ins.args[-1:]
    elif ins.op == "ifz":
        picked = ins.args[:1]
    elif ins.op == "run":
        picked = ins.args[1:]
    else:
        picked = ()
    return [x for x in picked if is_var(x)]


def liveness(blocks):
    """live_out[i] = values still needed after block i."""
    succ = successors(blocks)
    live_in = [set() for _ in blocks]
    live_out = [set() for _ in blocks]
    changed = True
    while changed:
        changed = False
        for i in reversed(range(len(blocks))):
            out = set().union(*[live_in[s] for s in succ[i]]) if succ[i] else set()
            live = set(out)
            for ins in reversed(blocks[i]):
                live.discard(ins.dest)
                live |= set(uses_of(ins))
            if out != live_out[i] or live != live_in[i]:
                live_out[i], live_in[i], changed = out, live, True
    return live_out


def listing(code):
    return "\n".join(("" if i.op == "label" else "    ") + i.text() for i in code)


def flow_text(code):
    blocks = basic_blocks(code)
    out = []
    for i, (b, s) in enumerate(zip(blocks, successors(blocks))):
        out.append(f"--- B{i} --> {', '.join(f'B{x}' for x in s) or 'exit'}")
        out.append(listing(b))
    return "\n".join(out)


def flow_dot(code):
    blocks = basic_blocks(code)
    lines = ["digraph flow {", 'node [shape=box, fontname="monospace"];']
    for i, b in enumerate(blocks):
        body = "\\l".join(x.text().replace('"', "'") for x in b)
        lines.append(f'B{i} [label="B{i}\\n{body}\\l"];')
    for i, s in enumerate(successors(blocks)):
        lines += [f"B{i} -> B{x};" for x in s]
    return "\n".join(lines + ["}"])
