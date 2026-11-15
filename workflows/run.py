"""Portable entrypoint for the existing deterministic extraction workflow."""
from pathlib import Path
import subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
if __name__=='__main__':
    raise SystemExit(subprocess.call([sys.executable,'-X','utf8','-B',str(ROOT/'src/services/adaptive_runner.py'),*sys.argv[1:]]))
