"""Connects all phases: source -> tree -> TAC -> optimized TAC -> machine code."""
from frontend import analyse, report
from tac import generate
from optimizer import optimize
from codegen import STRATEGIES


class CompileError(Exception):
    pass


def compile_source(source, opt=True, strategy="colour"):
    tokens, tree, checker, errors = analyse(source)
    if errors:
        raise CompileError(report(errors, checker.warnings))
    units, spills = [], 0
    for rule, field, code in generate(checker):
        if opt:
            code = optimize(code)
        asm, s = STRATEGIES[strategy](code)
        spills += s
        units.append((rule, field, asm))
    return checker, units, spills
