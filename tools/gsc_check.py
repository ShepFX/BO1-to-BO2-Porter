"""Quick GSC sanity check: brace/paren balance and doubled '{' lines (the game compiles GSC)."""
import sys

src = open(sys.argv[1], encoding="utf-8").read()

unterminated = []  # string literals with a raw line break (the game rejects them)
# Strip // comments and "strings" without regexes.
out, i, n = [], 0, len(src)
while i < n:
    c = src[i]
    if c == "/" and i + 1 < n and src[i + 1] == "/":
        while i < n and src[i] != "\n":
            i += 1
        continue
    if c == '"':
        i += 1
        while i < n and src[i] != '"':
            if src[i] == "\n":
                unterminated.append(src.count("\n", 0, i) + 1)
            i += 2 if src[i] == "\\" else 1
        i += 1
        out.append('""')
        continue
    out.append(c)
    i += 1
code = "".join(out)

depth, line, problems = 0, 1, []
for c in code:
    if c == "\n":
        line += 1
    elif c == "{":
        depth += 1
    elif c == "}":
        depth -= 1
        if depth < 0:
            problems.append(f"line {line}: unmatched }}")
            depth = 0
lines = code.split("\n")
for k in range(1, len(lines)):
    if lines[k].strip() == "{" and lines[k - 1].strip() == "{":
        problems.append(f"line {k + 1}: doubled {{")
parens = code.count("(") - code.count(")")
problems += [f"line {l}: line break inside a string" for l in sorted(set(unterminated))]
SP_ONLY = ("vectortoyaw", "getentarray_sp")  # builtins missing from T6 multiplayer GSC
for name in SP_ONLY:
    for k, ln in enumerate(code.split("\n")):
        if name + "(" in ln.replace(" ", ""):
            problems.append(f"line {k + 1}: {name} does not exist in T6 MP")
print("depth", depth, "parens", parens, "problems", problems or "none")
sys.exit(1 if depth or problems or parens else 0)
