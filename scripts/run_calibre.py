#!/usr/bin/env python3
"""Build magazine issues with Calibre recipes listed in calibre.yaml.

  run_calibre.py [--send] [--test]

Logins come from the CALIBRE_LOGINS environment variable (JSON, see
calibre.yaml). One failing recipe does not stop the others.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, slug
from epub_tools import send_files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--send", action="store_true")
    ap.add_argument("--test", action="store_true", help="fetch only a couple of articles each")
    args = ap.parse_args()

    recipes = [r for r in yaml.safe_load((ROOT / "calibre.yaml").read_text()) if r.get("enabled")]
    logins = json.loads(os.environ.get("CALIBRE_LOGINS") or "{}")
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    built, failed = [], []
    for r in recipes:
        name = r["recipe"]
        path = out / f"{slug(name)}-{dt.date.today().isoformat()}.epub"
        cmd = ["ebook-convert", f"{name}.recipe", str(path), "--output-profile", "generic_eink"]
        if args.test:
            cmd.append("--test")
        if r.get("login"):
            cred = logins.get(r["login"])
            if not cred:
                failed.append(f"{name} (no login '{r['login']}' in CALIBRE_LOGINS)")
                continue
            cmd += ["--username", cred["username"], "--password", cred["password"]]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=1500)
            ok = p.returncode == 0 and path.exists() and path.stat().st_size > 20000
            reason = (p.stdout + p.stderr).strip().splitlines()[-1:] or ["no output"]
        except subprocess.TimeoutExpired:
            ok, reason = False, ["timed out"]
        if ok:
            built.append(path)
            print(f"built {path.name} ({path.stat().st_size // 1024} KB)")
        else:
            failed.append(f"{name} ({reason[0][:120]})")
    if args.send and built and not send_files(built, subject="New issue"):
        sys.exit(1)
    if failed:
        print("Failed: " + "; ".join(failed))
    if recipes and not built:
        sys.exit(1)


if __name__ == "__main__":
    main()
