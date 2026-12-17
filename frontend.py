"""Front end: scan -> parse -> check. All errors are collected in one run."""
from scanner import scan
from parser import Parser
from semantic import Checker


def analyse(source):
    tokens, lex_errors = scan(source)
    parser = Parser(tokens)
    tree = parser.program()
    checker = Checker()
    syntax = lex_errors + parser.errors
    checker.check(tree)
    errors = sorted(set(syntax + checker.errors))
    return tokens, tree, checker, errors


def report(errors, warnings=()):
    lines = [f"Line {l}: error: {m}" for l, m in errors]
    lines += [f"Line {l}: warning: {m}" for l, m in sorted(set(warnings))]
    return "\n".join(lines)
