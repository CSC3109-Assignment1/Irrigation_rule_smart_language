"""Simulator for AquaRISC-4. Runs target code and logs every pump action."""
from codegen import COST

REST = 5                     # minutes of rest that reset a pump's running time
OPS = {"ADD": lambda a, b: a + b, "SUB": lambda a, b: a - b, "MUL": lambda a, b: a * b,
       "DIV": lambda a, b: a / b, "CLT": lambda a, b: int(a < b), "CLE": lambda a, b: int(a <= b),
       "CGT": lambda a, b: int(a > b), "CGE": lambda a, b: int(a >= b),
       "CEQ": lambda a, b: int(a == b), "CNE": lambda a, b: int(a != b),
       "AND": lambda a, b: int(bool(a and b)), "OR": lambda a, b: int(bool(a or b))}


class Controller:
    def __init__(self, checker, scenario):
        self.checker = checker
        h, m = scenario.get("time", "06:00").split(":")
        self.now = int(h) * 60 + int(m)
        # each sensor has a list of readings: one value is used up per read
        self.feed = {k: list(v) if isinstance(v, list) else [v]
                     for k, v in scenario.get("sensors", {}).items()}
        self.running = {p: 0 for p in checker.pumps}
        self.locked = {}
        self.log = []
        self.stats = {"executed": 0, "cost": 0, "reads": 0}

    def note(self, rule, text):
        self.log.append(f"[{self.now//60%24:02d}:{self.now%60:02d}] {rule}: {text}")

    def sample(self, name):
        self.stats["reads"] += 1
        values = self.feed.get(name, [None])
        raw = values.pop(0) if len(values) > 1 else values[0]
        s = self.checker.sensors[name]
        if raw is None:
            return None, "no reading"
        value = raw * s["scale"]
        if not s["low"] <= value <= s["high"]:
            return None, f"impossible value {raw:g}"
        return value, ""

    def passing(self, amount, busy=None):
        self.now += int(round(amount))
        if amount >= REST:
            for p in self.running:
                if p != busy:
                    self.running[p] = 0

    def execute(self, rule, field, asm):
        regs, memory, pc = {}, {}, 0
        labels = {m.args[0]: k for k, m in enumerate(asm) if m.op == "LABEL"}
        val = lambda x: regs[x] if isinstance(x, str) else x
        steps = 0
        while pc < len(asm) and steps < 20000:
            m = asm[pc]
            pc += 1
            if m.op == "LABEL":
                continue
            steps += 1
            self.stats["executed"] += 1
            self.stats["cost"] += COST[m.op]
            op, a = m.op, m.args
            if op in ("LDI", "MOV"):
                regs[a[0]] = val(a[1])
            elif op == "LD":
                regs[a[0]] = memory[a[1]]
            elif op == "ST":
                memory[a[0]] = val(a[1])
            elif op in OPS:
                regs[a[0]] = OPS[op](val(a[1]), val(a[2]))
            elif op == "NOT":
                regs[a[0]] = int(not val(a[1]))
            elif op == "SENS":
                value, why = self.sample(a[1])
                if value is None:                  # fail safe
                    self.note(rule, f"FAULT sensor {a[1]} ({why})")
                    for p, info in self.checker.pumps.items():
                        if info["field"] == field:
                            self.note(rule, f"STOP {p} (fail-safe)")
                            self.locked[p] = rule
                    return
                regs[a[0]] = value
            elif op == "FLT":
                regs[a[0]] = int(self.sample(a[1])[0] is None)
            elif op == "CLK":
                regs[a[0]] = self.now % 1440
            elif op == "JMP":
                pc = labels[a[0]]
            elif op == "JZ":
                if not val(a[0]):
                    pc = labels[a[1]]
            elif op == "RUN":
                pump, want = a[0], val(a[1])
                if self.locked.get(pump, rule) != rule:
                    self.note(rule, f"BLOCKED run {pump} (stopped by {self.locked[pump]})")
                    continue
                allowed = max(0, min(want, self.checker.pumps[pump]["max"] - self.running[pump]))
                if allowed < want:
                    self.note(rule, f"LIMIT {pump}: asked {want:g} min, allowed {allowed:g} min")
                if allowed > 0:
                    self.note(rule, f"RUN {pump} for {allowed:g} min")
                    self.running[pump] += allowed
                    self.passing(allowed, busy=pump)
            elif op == "STOP":
                self.locked.setdefault(a[0], rule)
                self.note(rule, f"STOP {a[0]}")
            elif op == "WAIT":
                amount = max(0, val(a[0]))
                self.passing(amount)
            elif op == "ALERT":
                self.note(rule, f"ALERT {a[0]}")
            elif op == "HALT":
                return
        if steps >= 20000:
            self.note(rule, "ALERT watchdog stopped a rule that ran too long")


def simulate(checker, programs, scenario):
    """programs = [(rule, field, asm)] already in priority order."""
    c = Controller(checker, scenario)
    for rule, field, asm in programs:
        c.execute(rule, field, asm)
    return c.log, c.stats
