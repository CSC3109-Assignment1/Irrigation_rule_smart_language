"""Recursive-descent parser. One token of lookahead, no backtracking."""
from tree import Node

TOP = {"field", "pump", "sensor", "rule", "let"}
STMT = {"let", "set", "when", "repeat", "run", "stop", "wait", "alert"}
RELOPS = {"<", "<=", ">", ">=", "=", "!="}


class ParseError(Exception):
    pass


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.errors = []

    # ---------- helpers ----------
    @property
    def look(self):
        return self.tokens[self.pos]

    def advance(self):
        token = self.look
        if token.kind != "EOF":
            self.pos += 1
        return token

    def expect(self, kind, what=None):
        if self.look.kind == kind:
            return self.advance()
        self.fail(what or f"'{kind}'")

    def fail(self, wanted):
        t = self.look
        found = "the end of the file" if t.kind == "EOF" else f"'{t.text}'"
        line = t.line
        if self.pos > 0 and self.tokens[self.pos-1].line < t.line:
            line = self.tokens[self.pos-1].line      # something missing on earlier line
        self.errors.append((line, f"Expected {wanted} but found {found}."))
        raise ParseError()

    def skip_to(self, stop_words):
        """Panic-mode recovery: throw tokens away until a safe word."""
        while self.look.kind != "EOF" and self.look.kind not in stop_words:
            self.advance()

    # ---------- program and declarations ----------
    def program(self):
        root = Node("program", 1)
        while self.look.kind != "EOF":
            start = self.pos
            try:
                root.children.append(self.item())
            except ParseError:
                if self.pos == start:
                    self.advance()
                self.skip_to(TOP)
        return root

    def item(self):
        k = self.look.kind
        if k == "field":
            return self.field_decl()
        if k == "pump":
            return self.pump_decl()
        if k == "sensor":
            return self.sensor_decl()
        if k == "let":
            return self.let_stmt()
        if k == "rule":
            return self.rule()
        self.fail("field, pump, sensor, let or rule")

    def name(self, what):
        return self.expect("ID", what).text

    def field_decl(self):
        line = self.advance().line
        field = self.name("a field name")
        self.expect("crop")
        crop = self.name("a crop name")
        return Node("field", line, field, [Node("crop", line, crop)])

    def pump_decl(self):
        line = self.advance().line
        pump = self.name("a pump name")
        self.expect("on")
        field = self.name("a field name")
        self.expect("max", "'max' (every pump needs a safety limit)")
        number = self.expect("NUMBER", "a number").text
        unit = self.expect("UNIT", "a time unit (min or hr)").text
        return Node("pump", line, pump, [Node("on", line, field),
                                         Node("max", line, (float(number), unit))])

    def sensor_decl(self):
        line = self.advance().line
        sensor = self.name("a sensor name")
        self.expect("on")
        field = self.name("a field name")
        self.expect("unit")
        unit = self.expect("UNIT", "a unit such as %, C or cm").text
        self.expect("from")
        low = self.signed()
        self.expect("to")
        high = self.signed()
        return Node("sensor", line, sensor, [Node("on", line, field),
                                             Node("unit", line, unit),
                                             Node("range", line, (low, high))])

    def signed(self):
        sign = 1
        if self.look.kind == "-":
            self.advance()
            sign = -1
        return sign * float(self.expect("NUMBER", "a number").text)

    # ---------- rules and statements ----------
    def rule(self):
        line = self.advance().line
        try:
            name = self.name("a rule name")
            self.expect("for")
            field = self.name("a field name")
            priority = 1
            if self.look.kind == "priority":
                self.advance()
                priority = int(float(self.expect("NUMBER", "a priority number").text))
        except ParseError:
            self.skip_to(STMT | {"end", "rule"})
            name, field, priority = "?", "?", 1
        body = self.block({"end"})
        self.close("rule", line)
        return Node("rule", line, name, [Node("for", line, field),
                                         Node("priority", line, priority), body])

    def close(self, opener, line):
        if self.look.kind == "end":
            self.advance()
        else:
            self.errors.append((self.look.line,
                                f"The '{opener}' started on line {line} has no matching 'end'."))

    def block(self, closers):
        node = Node("block", self.look.line)
        while self.look.kind not in closers | {"EOF", "rule", "field", "pump", "sensor"}:
            start = self.pos
            try:
                node.children.append(self.statement())
            except ParseError:
                if self.pos == start:
                    self.advance()
                self.skip_to(STMT | closers | {"rule"})
        return node

    def statement(self):
        k = self.look.kind
        if k == "let":
            return self.let_stmt()
        if k == "set":
            line = self.advance().line
            var = self.name("a variable name")
            self.expect("=")
            return Node("set", line, var, [self.expr()])
        if k == "when":
            return self.when_stmt()
        if k == "repeat":
            return self.repeat_stmt()
        if k == "run":
            line = self.advance().line
            pump = self.name("a pump name")
            self.expect("for", "'for' followed by a duration")
            return Node("run", line, pump, [self.expr()])
        if k == "stop":
            line = self.advance().line
            return Node("stop", line, self.name("a pump name"))
        if k == "wait":
            line = self.advance().line
            return Node("wait", line, None, [self.expr()])
        if k == "alert":
            line = self.advance().line
            return Node("alert", line, self.expect("STRING", "a message in quotes").text)
        self.fail("an instruction (when, repeat, run, stop, wait, alert, let, set)")

    def let_stmt(self):
        line = self.advance().line
        var = self.name("a variable name")
        self.expect("=")
        return Node("let", line, var, [self.expr()])

    def when_stmt(self):
        line = self.advance().line
        try:
            cond = self.expr()
            self.expect("then")
        except ParseError:
            self.skip_to(STMT | {"then", "otherwise", "end", "rule"})
            if self.look.kind == "then":
                self.advance()
            cond = Node("bad", line)
        node = Node("when", line, None, [cond, self.block({"otherwise", "end"})])
        if self.look.kind == "otherwise":
            self.advance()
            node.children.append(self.block({"end"}))
        self.close("when", line)
        return node

    def repeat_stmt(self):
        line = self.advance().line
        try:
            self.expect("until")
            cond = self.expr()
            self.expect("max", "'max N times' (every loop needs a limit)")
            count = int(float(self.expect("NUMBER", "a number").text))
            self.expect("times")
        except ParseError:
            self.skip_to(STMT | {"end", "rule"})
            cond, count = Node("bad", line), 1
        body = self.block({"end"})
        self.close("repeat", line)
        return Node("repeat", line, count, [cond, body])

    # ---------- expressions (lowest priority first) ----------
    def expr(self):                       # or
        node = self.and_expr()
        while self.look.kind == "or":
            line = self.advance().line
            node = Node("op", line, "or", [node, self.and_expr()])
        return node

    def and_expr(self):
        node = self.not_expr()
        while self.look.kind == "and":
            line = self.advance().line
            node = Node("op", line, "and", [node, self.not_expr()])
        return node

    def not_expr(self):
        if self.look.kind == "not":
            line = self.advance().line
            return Node("not", line, None, [self.not_expr()])
        return self.comparison()

    def comparison(self):
        left = self.sum()
        k = self.look.kind
        if k in RELOPS:
            token = self.advance()
            return Node("op", token.line, token.kind, [left, self.sum()])
        if k == "between":
            line = self.advance().line
            low = self.sum()
            self.expect("and")
            return Node("between", line, None, [left, low, self.sum()])
        if k == "is":
            line = self.advance().line
            self.expect("faulty")
            return Node("faulty", line, None, [left])
        return left

    def sum(self):
        node = self.term()
        while self.look.kind in ("+", "-"):
            token = self.advance()
            node = Node("op", token.line, token.kind, [node, self.term()])
        return node

    def term(self):
        node = self.factor()
        while self.look.kind in ("*", "/"):
            token = self.advance()
            node = Node("op", token.line, token.kind, [node, self.factor()])
        return node

    def factor(self):
        t = self.look
        if t.kind == "NUMBER":
            self.advance()
            unit = self.advance().text if self.look.kind == "UNIT" else None
            node = Node("number", t.line, t.text + (" " + unit if unit else ""))
            node.amount, node.written_unit = float(t.text), unit
            return node
        if t.kind == "CLOCK":
            self.advance()
            return Node("clocktime", t.line, t.text)
        if t.kind == "ID":
            self.advance()
            return Node("name", t.line, t.text)
        if t.kind == "time":
            self.advance()
            return Node("now", t.line)
        if t.kind == "-":
            self.advance()
            return Node("neg", t.line, None, [self.factor()])
        if t.kind == "(":
            self.advance()
            node = self.expr()
            self.expect(")")
            return node
        self.fail("a value (number, time, name or '(')")

