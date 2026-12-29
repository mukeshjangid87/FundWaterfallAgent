from __future__ import annotations

import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "tests/test_access_control.py"


def main() -> None:
    content = TARGET.read_text(encoding="utf-8")

    old_block = "with pytest.raises((RuntimeError, OSError, ValueError)):"
    new_block = "with pytest.raises(sqlite3.OperationalError):"

    if old_block in content:
        if "import sqlite3" not in content:
            content = "import sqlite3\n" + content
        content = content.replace(old_block, new_block, 1)
        TARGET.write_text(content, encoding="utf-8")
        print("[OK] Updated test_closed_periods_db_error_propagates to expect sqlite3.OperationalError")
    else:
        print("[SKIP] Target pytest.raises block not found; inspect test_closed_periods_db_error_propagates.")

    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-v", "tests/test_access_control.py"],
        cwd=ROOT,
        check=False,
    )
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
