"""生成自动更新清单 update.json（Release 附件 + 仓库 main 分支镜像）。

用法（在仓库根目录）：
  python scripts/make_update_manifest.py --exe release/HextechMaster.exe --tag v1.1.0 --out update.json

- 版本号取 --version，或 --tag 去掉前缀 v，或 aramhelper.__version__
- sha256 / size 由 exe 现算；notes 取 --notes / --notes-file / 当前提交信息
- 下载地址默认 https://github.com/<REPO>/releases/download/<tag>/HextechMaster.exe
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REPO = "Ypchng/hextech-master"
ASSET = "HextechMaster.exe"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_text(*args: str) -> str:
    try:
        cp = subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
        return (cp.stdout or "").strip() if cp.returncode == 0 else ""
    except Exception:
        return ""


def build_manifest(*, exe: Path, version: str, notes: str = "", min_version: str | None = None,
                   tag: str | None = None, url: str | None = None, published_at: str | None = None) -> dict:
    ver = str(version).strip().lstrip("vV")
    tag_v = str(tag or f"v{ver}").strip()
    data = {
        "version": ver,
        "url": url or f"https://github.com/{REPO}/releases/download/{tag_v}/{ASSET}",
        "sha256": sha256_file(exe),
        "size": exe.stat().st_size,
        "notes": str(notes or "").strip(),
        "published_at": published_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "html_url": f"https://github.com/{REPO}/releases/tag/{tag_v}",
    }
    if min_version:
        data["min_version"] = str(min_version).strip().lstrip("vV")
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成 update.json 更新清单")
    ap.add_argument("--exe", required=True, help="打包好的单文件 exe 路径")
    ap.add_argument("--tag", default="", help="Release tag，如 v1.1.0")
    ap.add_argument("--version", default="", help="版本号（默认取 tag 或 aramhelper.__version__）")
    ap.add_argument("--notes", default="", help="更新说明（默认读 git 提交信息）")
    ap.add_argument("--notes-file", default="", help="从文件读取更新说明")
    ap.add_argument("--min-version", default="", help="低于此版本必须更新（强制更新）")
    ap.add_argument("--url", default="", help="覆盖下载地址（默认 GitHub Release 附件）")
    ap.add_argument("--published-at", default="", help="发布时间（默认当前 UTC）")
    ap.add_argument("--out", default=str(ROOT / "update.json"), help="输出路径（默认仓库根 update.json）")
    args = ap.parse_args(argv)

    exe = Path(args.exe)
    if not exe.exists():
        print(f"找不到 exe：{exe}", file=sys.stderr)
        return 2
    version = args.version.strip()
    if not version and args.tag:
        version = args.tag.strip().lstrip("vV")
    if not version:
        from aramhelper import __version__
        version = __version__
    tag = args.tag.strip() or f"v{version}"
    notes = args.notes
    if not notes and args.notes_file:
        notes = Path(args.notes_file).read_text(encoding="utf-8")
    if not notes:
        notes = _git_text("log", "-1", "--pretty=%B") or f"版本 {version}"
    data = build_manifest(exe=exe, version=version, notes=notes, min_version=args.min_version or None,
                          tag=tag, url=args.url or None, published_at=args.published_at or None)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"update.json -> {out}：v{data['version']} · {data['size'] / 1024 / 1024:.1f} MB · sha256={data['sha256'][:16]}…")
    return 0


if __name__ == "__main__":
    sys.exit(main())
