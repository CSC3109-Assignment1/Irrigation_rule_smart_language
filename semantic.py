"""Semantic checks: names, units, safety limits and contradictions."""
import itertools
from tree import Node

# unit written by user -> (base unit, multiply by)
UNIT_TABLE = {"%": ("percent", 1), "C": ("celsius", 1), "cm": ("length", 1),
              "mm": ("length", 0.1), "min": ("duration", 1), "hr": ("duration", 60)}
NICE = {"percent": "percent (%)", "celsius": "temperature (C)", "length": "length (cm/mm)",
        "duration": "duration (min/hr)", "clock": "clock time", "number": "plain number",
        "bool": "yes/no condition", "?": "unknown"}
COMPARE = {"<", "<=", ">", ">=", "=", "!="}


def minutes(text):
    h, m = text.split(":")
    return int(h) * 60 + int(m)


class Checker:
    def __init__(self):
        self.errors, self.warnings = [], []
        self.fields, self.pumps, self.sensors, self.constants = {}, {}, {}, {}
        self.rules = []

    def error(self, line, message):
        self.errors.append((line, message))

    # ---------- main ----------
    def check(self, root):
        names = set()
        for item in root.children:
            if item.value in names and item.value != "?":
                self.error(item.line, f"The name '{item.value}' is declared twice.")
            names.add(item.value)
            if item.kind == "field":
                self.fields[item.value] = item.children[0].value
            elif item.kind == "pump":
                field = item.children[0].value
                amount, unit = item.children[1].value
                base, factor = UNIT_TABLE[unit]
                self.need_field(item.line, field)
                if base != "duration" or amount <= 0:
                    self.error(item.line, f"Pump '{item.value}' needs a positive time limit (min or hr).")
                    amount, factor = 1, 1
                self.pumps[item.value] = {"field": field, "max": amount * factor}
            elif item.kind == "sensor":
                field = item.children[0].value
                base, factor = UNIT_TABLE[item.children[1].value]
                low, high = item.children[2].value
                self.need_field(item.line, field)
                if low >= high:
                    self.error(item.line, f"Sensor '{item.value}' has an empty range.")
                self.sensors[item.value] = {"field": field, "unit": base,
                                            "low": low * factor, "high": high * factor,
                                            "scale": factor}
            elif item.kind == "let":
                value = self.constant(item.children[0])
                unit = self.expr(item.children[0], {}, None)
                if value is None:
                    self.error(item.line, f"The shared value '{item.value}' must be a fixed value.")
                node = item.children[0] if value is not None else Node("bad", item.line)
                self.constants[item.value] = {"unit": unit, "node": node}
            elif item.kind == "rule":
                self.rule(item)
        if not self.errors:
            self.conflicts()

    def need_field(self, line, field):
        if field not in self.fields:
            self.error(line, f"Field '{field}' has not been declared.")

    def rule(self, node):
        field = node.children[0].value
        if field == "?":
            return
        self.need_field(node.line, field)
        self.rules.append(node)
        self.block(node.children[2], {}, field)

    def block(self, block, outer, field):
        scope = dict(outer)
        for s in block.children:
            self.statement(s, scope, field)

    def statement(self, s, scope, field):
        if s.kind == "let":
            unit = self.expr(s.children[0], scope, field)
            if s.value in scope or s.value in self.constants or s.value in self.sensors:
                self.error(s.line, f"The name '{s.value}' is already used.")
            scope[s.value] = unit
        elif s.kind == "set":
            unit = self.expr(s.children[0], scope, field)
            if s.value not in scope:
                what = "is shared and cannot be changed" if s.value in self.constants else "has not been declared"
                self.error(s.line, f"'{s.value}' {what}.")
            else:
                self.same(s.line, scope[s.value], unit, f"store into '{s.value}'")
        elif s.kind == "when":
            self.condition(s.children[0], scope, field)
            for b in s.children[1:]:
                self.block(b, scope, field)
        elif s.kind == "repeat":
            self.condition(s.children[0], scope, field)
            if not 1 <= s.value <= 50:
                self.error(s.line, "A loop may repeat from 1 to 50 times only.")
            self.block(s.children[1], scope, field)
            self.loop_safety(s)
        elif s.kind in ("run", "stop"):
            pump = self.pumps.get(s.value)
            if pump is None:
                self.error(s.line, f"Pump '{s.value}' has not been declared.")
            elif pump["field"] != field:
                self.error(s.line, f"UNSAFE: pump '{s.value}' belongs to field "
                                   f"'{pump['field']}', but this rule is for '{field}'.")
            if s.kind == "run":
                self.duration(s, scope, field)
                amount = self.constant(s.children[0])
                if pump and amount is not None and amount > pump["max"]:
                    self.error(s.line, f"UNSAFE: pump '{s.value}' would run {amount:g} min, "
                                       f"but its limit is {pump['max']:g} min.")
        elif s.kind == "wait":
            self.duration(s, scope, field)

    def duration(self, s, scope, field):
        unit = self.expr(s.children[0], scope, field)
        if unit not in ("duration", "?"):
            self.error(s.line, f"'{s.kind}' needs a time such as 10 min, not a {NICE[unit]}.")
        amount = self.constant(s.children[0])
        if amount is not None and amount <= 0:
            self.error(s.line, "A duration must be more than zero.")

    def loop_safety(self, loop):
        """A loop without a rest must not keep a pump on beyond its limit."""
        body = loop.children[1].children
        if any(x.kind == "wait" and (self.constant(x.children[0]) or 0) >= 5 for x in body):
            return
        total = {}
        for x in body:
            if x.kind == "run" and x.value in self.pumps:
                total[x.value] = total.get(x.value, 0) + (self.constant(x.children[0]) or 0)
        for pump, once in total.items():
            if once * loop.value > self.pumps[pump]["max"]:
                self.error(loop.line, f"UNSAFE: this loop can keep pump '{pump}' on for "
                                      f"{once * loop.value:g} min without a rest (limit "
                                      f"{self.pumps[pump]['max']:g} min). Add 'wait 5 min'.")

    def condition(self, node, scope, field):
        unit = self.expr(node, scope, field)
        if unit not in ("bool", "?"):
            self.error(node.line, f"A condition must be yes/no, but this is a {NICE[unit]}.")

    def same(self, line, a, b, action):
        if "?" not in (a, b) and a != b:
            self.error(line, f"Unit mismatch: cannot {action} using {NICE[a]} and {NICE[b]}.")
            return False
        return True

    # ---------- expression units ----------
    def expr(self, n, scope, field):
        n.unit = self._expr(n, scope, field)
        return n.unit

    def _expr(self, n, scope, field):
        k = n.kind
        if k == "number":
            return UNIT_TABLE[n.written_unit][0] if n.written_unit else "number"
        if k == "clocktime":
            return "clock"
        if k == "now":
            return "clock"
        if k == "name":
            if n.value in scope:
                return scope[n.value]
            if n.value in self.constants:
                return self.constants[n.value]["unit"]
            if n.value in self.sensors:
                if field is not None and self.sensors[n.value]["field"] != field:
                    self.error(n.line, f"Sensor '{n.value}' belongs to another field.")
                return self.sensors[n.value]["unit"]
            self.error(n.line, f"'{n.value}' has not been declared.")
            return "?"
        if k == "faulty":
            child = n.children[0]
            self.expr(child, scope, field)
            if child.kind != "name" or child.value not in self.sensors:
                self.error(n.line, "'is faulty' can only be used after a sensor name.")
            return "bool"
        if k == "not":
            self.condition(n.children[0], scope, field)
            return "bool"
        if k == "neg":
            return self.expr(n.children[0], scope, field)
        if k == "between":
            a, b, c = (self.expr(x, scope, field) for x in n.children)
            self.same(n.line, a, b, "compare")
            self.same(n.line, a, c, "compare")
            self.range_check(n.children[0], n.children[1:])
            low, high = self.constant(n.children[1]), self.constant(n.children[2])
            if low is not None and high is not None and low > high:
                self.error(n.line, "'between' needs the smaller value first. "
                                   "For a night time range use two conditions joined by 'or'.")
            return "bool"
        if k == "op":
            a = self.expr(n.children[0], scope, field)
            b = self.expr(n.children[1], scope, field)
            if n.value in ("and", "or"):
                for x in n.children:
                    if x.unit not in ("bool", "?"):
                        self.error(x.line, f"'{n.value}' joins two conditions, not a {NICE[x.unit]}.")
                return "bool"
            if n.value in COMPARE:
                self.same(n.line, a, b, "compare")
                self.range_check(n.children[0], n.children[1:])
                self.range_check(n.children[1], n.children[:1])
                return "bool"
            if "bool" in (a, b) or "clock" in (a, b):
                self.error(n.line, f"Arithmetic '{n.value}' cannot be used on times or conditions.")
                return "?"
            if n.value in "+-":
                self.same(n.line, a, b, "add or subtract")
                return a if a != "?" else b
            if n.value == "/" and not self.constant(n.children[1]):
                self.error(n.line, "You may only divide by a fixed number that is not zero.")
            if a == "number":
                if n.value == "/" and b != "number":
                    self.error(n.line, "A plain number cannot be divided by a measured value.")
                return b
            if b == "number":
                return a
            self.error(n.line, f"Unit mismatch: cannot use '{n.value}' on {NICE[a]} and {NICE[b]}.")
            return "?"
        return "?"

    def range_check(self, side, others):
        """Comparing a sensor with a value it can never reach is a mistake."""
        if side.kind != "name" or side.value not in self.sensors:
            return
        s = self.sensors[side.value]
        for other in others:
            value = self.constant(other)
            if value is not None and other.unit == s["unit"] and not s["low"] <= value <= s["high"]:
                self.error(other.line, f"UNSAFE: sensor '{side.value}' can only read "
                                       f"{s['low']:g} to {s['high']:g}, so comparing it with {value:g} is wrong.")

    def constant(self, n):
        """Value of an expression if it is fixed, else None."""
        if n.kind == "number":
            return n.amount * (UNIT_TABLE[n.written_unit][1] if n.written_unit else 1)
        if n.kind == "clocktime":
            return minutes(n.value)
        if n.kind == "neg":
            v = self.constant(n.children[0])
            return None if v is None else -v
        if n.kind == "name" and n.value in self.constants:
            return self.constant(self.constants[n.value]["node"])
        if n.kind == "op" and n.value in ("+", "-", "*", "/"):
            a, b = self.constant(n.children[0]), self.constant(n.children[1])
            if a is None or b is None or (n.value == "/" and b == 0):
                return None
            return {"+": a + b, "-": a - b, "*": a * b, "/": a / b if b else 0}[n.value]
        return None

    # ---------- contradictions between rules ----------
    def actions(self, block, conditions, out):
        """Collect (kind, pump, path of conditions, line) for every pump action."""
        for s in block.children:
            if s.kind in ("run", "stop"):
                out.append((s.kind, s.value, conditions, s.line))
            elif s.kind == "when":
                self.actions(s.children[1], conditions + [(s.children[0], True)], out)
                if len(s.children) == 3:
                    self.actions(s.children[2], conditions + [(s.children[0], False)], out)
            elif s.kind == "repeat":
                self.actions(s.children[1], conditions + [(s.children[0], False)], out)

    def evaluate(self, n, world):
        """Evaluate a condition for one imagined set of readings. None = cannot tell."""
        v = self.constant(n)
        if v is not None:
            return v
        if n.kind == "now":
            return world.get("time")
        if n.kind == "name":
            return world.get(n.value)
        if n.kind == "faulty":
            return False
        if n.kind == "bad":
            return None
        if n.kind == "not":
            v = self.evaluate(n.children[0], world)
            return None if v is None else not v
        values = [self.evaluate(c, world) for c in n.children]
        if None in values:
            return None
        if n.kind == "between":
            return values[1] <= values[0] <= values[2]
        a, b = values
        ops = {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "=": a == b, "!=": a != b,
               "and": bool(a and b), "or": bool(a or b), "+": a + b, "-": a - b, "*": a * b}
        return ops.get(n.value)

    def points(self, conditions):
        """Interesting test values: each limit used, just below it and just above it."""
        used, limits = set(), {}

        def walk(n):
            if n.kind == "name" and n.value in self.sensors:
                used.add(n.value)
            if n.kind == "now":
                used.add("time")
            if n.kind == "between" or (n.kind == "op" and n.value in COMPARE):
                for side in n.children:
                    key = "time" if side.kind == "now" else side.value if side.kind == "name" else None
                    for other in n.children:
                        v = self.constant(other)
                        if key and other is not side and v is not None:
                            limits.setdefault(key, set()).update({v - 0.5, v, v + 0.5})
            for c in n.children:
                walk(c)

        for cond, _ in conditions:
            walk(cond)
        result = {}
        for key in sorted(used):
            low, high = (0, 1439) if key == "time" else (self.sensors[key]["low"], self.sensors[key]["high"])
            values = {low, high} | {v for v in limits.get(key, set()) if low <= v <= high}
            result[key] = sorted(values)
        return result

    def witness(self, conditions):
        """Find readings that make every condition on both paths come true."""
        points = self.points(conditions)
        total = 1
        for v in points.values():
            total *= len(v)
        if total > 20000:
            return {}
        for combo in itertools.product(*points.values()):
            world = dict(zip(points, combo))
            # an answer of None means "cannot tell", so we assume it may happen
            if all((r := self.evaluate(c, world)) is None or bool(r) == want
                   for c, want in conditions):
                return world
        return None

    def conflicts(self):
        for first, second in itertools.combinations(self.rules, 2):
            if first.children[0].value != second.children[0].value:
                continue
            a, b = [], []
            self.actions(first.children[2], [], a)
            self.actions(second.children[2], [], b)
            for (k1, p1, c1, l1), (k2, p2, c2, l2) in itertools.product(a, b):
                if p1 != p2 or k1 == k2:
                    continue
                world = self.witness(c1 + c2)
                if world is None:
                    continue
                example = ", ".join(
                    f"{k}={int(v)//60:02d}:{int(v)%60:02d}" if k == "time" else f"{k}={v:g}"
                    for k, v in world.items()) or "any readings"
                text = (f"rules '{first.value}' and '{second.value}' disagree about pump '{p1}' "
                        f"(lines {l1} and {l2}), for example when {example}.")
                if first.children[1].value == second.children[1].value:
                    self.error(second.line, "CONTRADICTION: " + text + " Give them different priorities.")
                else:
                    winner = max(first, second, key=lambda r: r.children[1].value).value
                    self.warnings.append((second.line, "Overlap: " + text +
                                          f" Rule '{winner}' has higher priority."))
                break
