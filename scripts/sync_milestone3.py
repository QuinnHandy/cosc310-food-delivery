"""Copies the M3 release files into docs/milestone3 (#196).

The TA looks for every release file in docs/milestone3, but the build uses the copies at the
repository root. Run this after changing any of them, then commit both:

    python scripts/sync_milestone3.py

tests/test_milestone3_docs.py fails if a copy no longer matches its source, so CI catches a
forgotten sync.
"""

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "docs" / "milestone3"

# Copy in docs/milestone3 -> source, both relative to their folder / the repository root.
FILES: dict[str, str] = {
    "Dockerfile.backend": "Dockerfile.backend",
    "Dockerfile.frontend": "Dockerfile.frontend",
    "docker-compose.yml": "docker-compose.yml",
    "docker-compose.build.yml": "docker-compose.build.yml",
    "config/nginx.conf.template": "docker/nginx.conf.template",
    "config/requirements.txt": "requirements.txt",
    **{f"demo-data/{p.name}": f"demo-data/{p.name}" for p in sorted((ROOT / "demo-data").glob("*.json"))},
}


def main() -> None:
    for copy, source in FILES.items():
        target = DEST / copy
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, target)
        print(f"{source} -> docs/milestone3/{copy}")


if __name__ == "__main__":
    main()
