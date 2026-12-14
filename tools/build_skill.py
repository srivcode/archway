#!/usr/bin/env python3
"""Package the skill as dist/archway.skill (a zip with the skill folder at the top),
ready to upload to claude.ai or attach to a GitHub release.

Usage:  python tools/build_skill.py [--out dist]
"""
import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "plugins" / "archway" / "skills" / "archway"
SKIP_DIRS = {"__pycache__", ".pytest_cache", "evals"}


def build(out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    target = out / "archway.skill"
    files = sorted(p for p in SKILL.rglob("*")
                   if p.is_file() and not (set(p.relative_to(SKILL).parts) & SKIP_DIRS) and p.suffix != ".pyc")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:  # fixed timestamps and permissions: the same commit always builds the same bytes
            info = zipfile.ZipInfo(str(Path("archway") / p.relative_to(SKILL)), date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    return target


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    t = build(Path(ap.parse_args().out))
    print(f"Built {t} ({t.stat().st_size // 1024} KB)")
