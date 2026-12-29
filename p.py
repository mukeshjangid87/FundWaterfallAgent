from __future__ import annotations

from pathlib import Path

CI_PATH = Path(".github/workflows/ci.yml")

REPLACEMENTS = {
    "actions/checkout@v4": "actions/checkout@v5",
    "actions/setup-python@v5": "actions/setup-python@v6",
}


def main() -> None:
    content = CI_PATH.read_text(encoding="utf-8")
    updated = content
    for old, new in REPLACEMENTS.items():
        if old in updated:
            updated = updated.replace(old, new)
    if updated == content:
        print("[SKIP] No action version updates needed.")
        return
    CI_PATH.write_text(updated, encoding="utf-8")
    print("[OK] Updated GitHub Actions versions in .github/workflows/ci.yml")


if __name__ == "__main__":
    main()
