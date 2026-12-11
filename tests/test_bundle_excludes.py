"""The installed app is built without the packages build.spec excludes, so
app code must never import them (a scipy import passed every test but
crashed Calculate in the installed app)."""

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _excluded_packages():
    spec = (ROOT / "build.spec").read_text(encoding="utf-8")
    block = re.search(r"^excludes = \[(.*?)^\]", spec, re.S | re.M).group(1)
    return set(re.findall(r'"([^"]+)"', block))


def test_app_code_does_not_import_excluded_packages():
    excluded = _excluded_packages()
    assert "scipy" in excluded
    offenders = []
    for path in (ROOT / "src" / "pps").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            else:
                continue
            for name in names:
                if any(name == e or name.startswith(e + ".") for e in excluded):
                    offenders.append(f"{path.relative_to(ROOT)}: {name}")
    assert offenders == []
