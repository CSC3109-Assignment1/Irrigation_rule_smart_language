"""Syntax tree: one small class for every node."""


class Node:
    def __init__(self, kind, line, value=None, children=None):
        self.kind = kind
        self.line = line
        self.value = value
        self.children = children or []
        self.unit = None          # filled by the semantic checker

    def show(self, prefix="", last=True, root=True):
        label = self.kind if self.value is None else f"{self.kind}: {self.value}"
        text = label + "\n" if root else prefix + ("└── " if last else "├── ") + label + "\n"
        new_prefix = "" if root else prefix + ("    " if last else "│   ")
        for i, child in enumerate(self.children):
            text += child.show(new_prefix, i == len(self.children) - 1, False)
        return text
