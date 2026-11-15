"""Refresh derived reading indexes and provenance after reviewing source changes.

The catalog and source snapshot are inputs, never rewritten here. Optionally
refresh MANIFEST only for a deliberately accepted new delivery snapshot.
"""
import argparse
import ast
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from package_toolkit import include

ROOT = Path(__file__).resolve().parents[1]


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def refresh():
    catalog = json.loads((ROOT / "config/tool_catalog.json").read_text(encoding="utf-8"))
    groups = catalog["groups"]
    lines = ["# 工具功能与文件位置", "",
             f"当前共 {len(groups)} 类、{sum(len(g['tools']) for g in groups)} 个功能入口。"
             "此表由 tools/update_indexes.py 根据 config/tool_catalog.json 生成。结构说明见《11_程序结构与维护规范.md》。"]
    for group in groups:
        lines += ["", f"## {group['id']} {group['title']}", "", group['description'], "",
                  "| 功能 | 说明 | 文件 |", "|---|---|---|"]
        lines.extend(f"| {t['name']} | {t['description']} | {t['path']} |" for t in group['tools'])
    lines += ["", "历史脚本另存 archive/history_tools/，不作为当前运行入口。"]
    (ROOT / "docs/08_工具功能与文件位置.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    symbols = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbols.append({"path": path.relative_to(ROOT).as_posix(), "symbol": node.name,
                                "line": node.lineno, "kind": type(node).__name__})
    save(ROOT / "docs/模块符号索引.json", symbols)
    snapshot = json.loads((ROOT / "config/SOURCE_SNAPSHOT.json").read_text(encoding="utf-8"))
    previous = {row['path']: row for row in snapshot['copied_files']}
    records = []
    for path in sorted(ROOT.rglob("*")):
        if not include(path) or path.name in ("MANIFEST.json", "SOURCE_MAP.json"):
            continue
        relative = path.relative_to(ROOT).as_posix()
        before = previous.get(relative)
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        status = ("unchanged_copy" if before and before['source_sha256'] == sha
                  else "adapted" if before else "new_or_historical_collection")
        records.append({"path": relative, "status": status,
                        "source": before['source'] if before else None, "sha256": sha})
    save(ROOT / "SOURCE_MAP.json", {
        "created_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "source_root": snapshot['source_root'], "collection_root": str(ROOT), "files": records,
    })
    return {"symbols": len(symbols), "source_files": len(records)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-manifest", action="store_true",
                        help="Accept reviewed changes as a new delivery snapshot")
    args = parser.parse_args()
    print(json.dumps(refresh(), ensure_ascii=False))
    if args.refresh_manifest:
        subprocess.run([sys.executable, "-B", str(ROOT / "tools/generate_manifest.py")], check=True)
