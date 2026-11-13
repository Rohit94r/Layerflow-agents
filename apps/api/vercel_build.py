"""Vercel build step for the FastAPI service.

The service root is ``apps/api``, but the editorial content the API reads at runtime
(``prompts/``, ``config/``, ``templates/``, ``evals/``) lives at the repository root.
Vercel only deploys files under a service's root directory, so copy that content into
the service before the deployment is packaged. ``CONTENT_ROOT`` discovery in
``app/core/config.py`` then picks up ``apps/api`` itself.

Run automatically by Vercel via ``[tool.vercel.scripts] build`` in ``pyproject.toml``.
Copying is idempotent; a missing source directory is skipped so local builds still work.
"""

from __future__ import annotations

import shutil
from pathlib import Path

SERVICE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = SERVICE_ROOT.parents[1]
CONTENT_DIRS = ("prompts", "config", "templates", "evals")


def main() -> None:
    for name in CONTENT_DIRS:
        source = REPO_ROOT / name
        if not source.is_dir():
            print(f"vercel-build: {source} not found; skipping")
            continue
        target = SERVICE_ROOT / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(source, target)
        print(f"vercel-build: copied {source} -> {target}")


if __name__ == "__main__":
    main()
