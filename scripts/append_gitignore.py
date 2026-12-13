from pathlib import Path

p = Path(".gitignore")
lines = p.read_text().splitlines() if p.exists() else []
add = [".cobertura", ".coverage", "coverage.xml", "htmlcov/"]
changed = False
for a in add:
    if a not in lines:
        lines.append(a)
        changed = True
if changed:
    p.write_text("\n".join(lines) + "\n")
    print("gitignore-updated")
else:
    print("gitignore-ok")
print("\n".join(lines))
