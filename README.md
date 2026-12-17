# Irrigation Rule Language (IRL) compiler
Shumaila (2412144) - BSCS 5-A - CSC 3201 Compiler Construction

Needs Python 3.8 or newer. No extra packages.

## Run
    python main.py examples/wheat.irr --tokens --tree          # front end
    python main.py examples/wheat.irr --tac --flow --asm       # back end
    python main.py examples/wheat.irr --asm --no-opt           # without optimization
    python main.py examples/rice.irr --asm --alloc local       # other register allocator
    python main.py examples/rice.irr --run examples/rice.json  # simulator
    python main.py examples/mistakes.irr                       # error messages
    python grammar.py        # FIRST, FOLLOW, LL(1) table
    python run_tests.py      # 12 valid + 14 invalid tests
    python evaluate.py       # before/after measurements

## Files
scanner.py, parser.py, tree.py   scanner, parser, syntax tree
semantic.py, frontend.py         checks and error report
grammar.py                       grammar analysis
tac.py, optimizer.py             three-address code, flow graph, optimization
codegen.py, simulator.py         4-register target code and simulator
compiler.py, main.py             joins all phases, command line
tests/                           test programs with expected output (.json)
output/                          actual output, action logs, parsing table

## Tools declaration
An AI assistant (Claude) helped with design, code and report. No parser generator or compiler back end was used.
