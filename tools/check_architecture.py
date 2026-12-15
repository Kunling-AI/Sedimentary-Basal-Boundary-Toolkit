"""Enforce local Python layer dependencies without importing application modules.

This is a static import check, not a Python sandbox. Dynamic imports and runtime
state access require normal code review. Run from any working directory.
"""
from __future__ import annotations
import ast
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def owner(relative, policy):
    exact = [layer["id"] for layer in policy["layers"] if relative in layer["paths"]]
    matches = exact or [layer["id"] for layer in policy["layers"]
                        if any(path.endswith("/") and relative.startswith(path) for path in layer["paths"])]
    if len(matches) != 1:
        raise ValueError(f"Source needs exactly one layer: {relative} ({matches})")
    return matches[0]


def dependency_errors(edges, policy):
    allowed = {layer["id"]: set(layer["depends_on"]) for layer in policy["layers"]}
    issues = []
    for source, target, location in edges:
        if source != target and target not in allowed[source]:
            issues.append(f"Forbidden dependency {source} -> {target}: {location}")
    # A future policy edit must not quietly allow circular layer dependencies.
    def visit(node, path):
        if node in path:
            issues.append("Layer cycle: " + " -> ".join(path + [node]))
            return
        for child in sorted(allowed[node]):
            if child not in allowed:
                issues.append(f"Unknown layer {child}")
            else:
                visit(child, path + [node])
    for node in sorted(allowed):
        visit(node, [])
    return sorted(set(issues))


def check(root=ROOT):
    policy = json.loads((root / "config/architecture.json").read_text(encoding="utf-8"))
    files = sorted((root / "src").rglob("*.py"))
    modules = {}
    layers = {}
    for path in files:
        relative = path.relative_to(root).as_posix()
        layer = owner(relative, policy)
        module = path.relative_to(root / "src").with_suffix("").as_posix().replace("/", ".")
        if module.endswith(".__init__"):
            module = module[:-9]
        modules[module] = layer
        layers[path] = (module, layer)
        if relative.startswith("src/engine/") and path.name != "__init__.py":
            modules[path.stem] = layer  # unchanged legacy sibling imports
    edges = []
    for path, (module, layer) in layers.items():
        tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                prefix = node.module or ""
                if node.level:
                    parts = package.split(".") if package else []
                    prefix = ".".join(parts[:len(parts) - node.level + 1] + ([prefix] if prefix else []))
                names = [prefix] + [prefix + "." + alias.name for alias in node.names]
            for name in names:
                candidate = name
                while candidate and candidate not in modules:
                    candidate = candidate.rpartition(".")[0]
                if candidate:
                    edges.append((layer, modules[candidate], f"{path.relative_to(root).as_posix()}:{node.lineno}"))
    issues = dependency_errors(edges, policy)
    for path in policy["entrypoints"].values():
        if not (root / path).is_file():
            issues.append("Missing entrypoint: " + path)
    return {"passed": not issues, "python_files": len(files), "layers": len(policy["layers"]),
            "import_edges": len(edges), "issues": issues}


if __name__ == "__main__":
    result = check()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["passed"] else 1)
