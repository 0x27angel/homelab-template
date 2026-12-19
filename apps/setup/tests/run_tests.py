"""Run the setup test suite the way the test files themselves document.

The image has no pytest, and this repo's tests are plain `unittest.TestCase` classes. An earlier
version of this file implemented a mini-pytest that only discovered module-level `test_*` functions,
so it silently skipped five of seven files (test_admin, test_clients, test_posters, test_provision,
test_receipt) and printed "7 passed, 0 failed" while the suite protecting the member journey was red.

Delegate to unittest instead: any file that fails to import is an error, not a skip.

    python3 tests/run_tests.py              # from docker/compose/setup
    python3 tests/run_tests.py tests
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path


def main(argv: list[str]) -> int:
    here = Path(__file__).resolve().parent
    start = Path(argv[1]).resolve() if len(argv) > 1 else here
    if not start.is_dir():
        print(f"no such test directory: {start}", file=sys.stderr)
        return 2
    top = str(start.parent)
    if top not in sys.path:
        sys.path.insert(0, top)
    suite = unittest.defaultTestLoader.discover(str(start), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    total = result.testsRun
    bad = len(result.failures) + len(result.errors)
    print(f"\n{total - bad} passed, {bad} failed (of {total})")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
