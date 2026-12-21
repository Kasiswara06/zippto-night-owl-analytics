"""Standalone test runner executing all test_* functions in tests/ (works with or without pytest)."""
from __future__ import annotations

import importlib.util
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

passed = 0
failed = 0

for tf in sorted((ROOT / "tests").glob("test_*.py")):
    spec = importlib.util.spec_from_file_location(tf.stem, tf)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name in dir(mod):
        if name.startswith("test_") and callable(getattr(mod, name)):
            try:
                getattr(mod, name)()
                print(f"PASS | {tf.name}::{name}")
                passed += 1
            except Exception:
                print(f"FAIL | {tf.name}::{name}")
                traceback.print_exc()
                failed += 1

print(f"\nSUMMARY: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
