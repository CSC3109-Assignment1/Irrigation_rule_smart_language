"""Scanner (lexical analyser) - written by hand, no generator."""
from dataclasses import dataclass

KEYWORDS = {
    "field", "crop", "pump", "on", "max", "sensor", "unit", "from", "to",
    "let", "set", "rule", "for", "priority", "end", "when", "then",
    "otherwise", "repeat", "until", "times", "run", "stop", "wait", "alert",
    "and", "or", "not", "between", "is", "faulty", "time",
}
UNITS = {"%", "C", "cm", "mm", "min", "hr"}
SYMBOLS = ["<=", ">=", "!=", "<", ">", "=", "+", "-", "*", "/", "(", ")"]


@dataclass
class Token:
    kind: str      # keyword / symbol itself, or ID, NUMBER, UNIT, CLOCK, STRING, EOF
    text: str
    line: int


def scan(source):
    """Return (tokens, errors). Scanning continues after an error."""
    tokens, errors = [], []
    i, line, n = 0, 1, len(source)

    def digit(c):
        return "0" <= c <= "9"

    while i < n:
        c = source[i]
        if c == "\n":
            line += 1
            i += 1
        elif c in " \t\r":
            i += 1
        elif c == "#":                              # comment
            while i < n and source[i] != "\n":
                i += 1
        elif digit(c):
            j = i
            while j < n and digit(source[j]):
                j += 1
            if j < n and source[j] == ":":          # clock time hh:mm
                k = j + 1
                while k < n and digit(source[k]):
                    k += 1
                text = source[i:k]
                if k - j != 3 or int(source[i:j]) > 23 or int(source[j+1:k]) > 59:
                    errors.append((line, f"'{text}' is not a valid time. Write it like 06:30."))
                    text = "00:00"
                tokens.append(Token("CLOCK", text, line))
                i = k
                continue
            if j + 1 < n and source[j] == "." and digit(source[j+1]):
                j += 1
                while j < n and digit(source[j]):
                    j += 1
            tokens.append(Token("NUMBER", source[i:j], line))
            i = j
        elif c.isascii() and (c.isalpha() or c == "_"):
            j = i
            while j < n and source[j].isascii() and (source[j].isalnum() or source[j] == "_"):
                j += 1
            word = source[i:j]
            if word in UNITS:
                kind = "UNIT"
            elif word in KEYWORDS:
                kind = word
            else:
                kind = "ID"
            tokens.append(Token(kind, word, line))
            i = j
        elif c == "%":
            tokens.append(Token("UNIT", "%", line))
            i += 1
        elif c == '"':
            j = i + 1
            while j < n and source[j] not in '"\n':
                j += 1
            if j >= n or source[j] != '"':
                errors.append((line, 'A message is missing its closing quote (").'))
                tokens.append(Token("STRING", source[i+1:j], line))
                i = j
            else:
                tokens.append(Token("STRING", source[i+1:j], line))
                i = j + 1
        else:
            for s in SYMBOLS:
                if source.startswith(s, i):
                    tokens.append(Token(s, s, line))
                    i += len(s)
                    break
            else:
                errors.append((line, f"The character '{c}' is not part of the language."))
                i += 1
    tokens.append(Token("EOF", "end of file", line))
    return tokens, errors
