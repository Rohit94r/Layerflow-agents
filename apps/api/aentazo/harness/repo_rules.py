"""Hard rules for code patches (`repo.read` / `repo.patch`). Agents may only touch SEO surface files, never
dependencies, secrets, migrations or binaries; a patch is a reviewed unified diff, dry run by default, applied only
after a human approves it (or, when the owner switched it on, automatically for a tiny metadata-only change: see
`Patch.low_risk`), through a pull request branch (never a shell command, never a direct push to main, never merged)."""

from __future__ import annotations

import difflib
import fnmatch
import hashlib
from dataclasses import dataclass, field
from typing import Any

ALLOW = (
    "app/**/page.tsx", "app/page.tsx", "app/layout.tsx", "app/**/layout.tsx", "app/sitemap.ts", "app/robots.ts",
    "sitemap.ts", "robots.ts", "src/app/**/page.tsx", "src/app/page.tsx", "src/app/layout.tsx", "src/app/sitemap.ts",
    "src/app/robots.ts", "next.config.js", "next.config.mjs", "next.config.ts", "content/**/*.mdx", "content/**/*.md",
)
DENY = (
    "package.json", "**/package.json", "pnpm-lock.yaml", "package-lock.json", "yarn.lock", "bun.lockb", "**/*.lock",
    ".env", ".env*", "**/.env*", "**/secrets/**", "**/*secret*", "**/migrations/**", "**/alembic/**", "node_modules/**",
    "**/node_modules/**", "**/*.png", "**/*.jpg", "**/*.jpeg", "**/*.gif", "**/*.webp", "**/*.ico", "**/*.pdf", "**/*.zip",
    "**/*.woff", "**/*.woff2", ".git/**", "**/.git/**", ".github/**",
)
MAX_FILES = 10
MAX_DIFF_LINES = 200
# A workspace owner can let a patch this small and this plain be opened as a pull request without waiting (never merged).
LOW_RISK_MAX_FILES = 3
LOW_RISK_MAX_LINES = 40


class PatchRejected(ValueError):
    pass


def _match(path: str, patterns: tuple[str, ...]) -> bool:
    p = path.replace("\\", "/").lstrip("/")
    for pat in patterns:
        if fnmatch.fnmatchcase(p, pat):
            return True
        # "app/**/page.tsx" should also match "app/page.tsx"
        if "/**/" in pat and fnmatch.fnmatchcase(p, pat.replace("/**/", "/")):
            return True
    return False


def check_path(path: str) -> None:
    p = (path or "").replace("\\", "/").lstrip("/")
    if not p or ".." in p.split("/"):
        raise PatchRejected(f"'{path}': not a safe relative path")
    if _match(p, DENY):
        raise PatchRejected(f"'{p}' is on the deny list (dependencies, secrets, migrations, binaries are never patched)")
    if not _match(p, ALLOW):
        raise PatchRejected(f"'{p}' is not on the SEO allowlist ({', '.join(ALLOW[:6])}, …)")


@dataclass
class FileChange:
    path: str
    before: str
    after: str
    sha: str | None = None  # blob sha of `before` in the repository (needed to update the file through the API)

    def diff(self) -> str:
        return "".join(difflib.unified_diff(self.before.splitlines(keepends=True), self.after.splitlines(keepends=True),
                                            fromfile=f"a/{self.path}", tofile=f"b/{self.path}"))

    def reverse_diff(self) -> str:
        return "".join(difflib.unified_diff(self.after.splitlines(keepends=True), self.before.splitlines(keepends=True),
                                            fromfile=f"a/{self.path}", tofile=f"b/{self.path}"))


@dataclass
class Patch:
    title: str
    changes: list[FileChange] = field(default_factory=list)

    def validate(self) -> list[str]:
        problems = []
        if not self.changes:
            problems.append("The patch changes no files")
        if len(self.changes) > MAX_FILES:
            problems.append(f"The patch touches {len(self.changes)} files (max {MAX_FILES})")
        for c in self.changes:
            try:
                check_path(c.path)
            except PatchRejected as exc:
                problems.append(str(exc))
        lines = self.diff_lines()
        if lines > MAX_DIFF_LINES:
            problems.append(f"The diff has {lines} changed lines (max {MAX_DIFF_LINES})")
        return problems

    def diff(self) -> str:
        return "".join(c.diff() for c in self.changes)

    def rollback(self) -> str:
        return "".join(c.reverse_diff() for c in self.changes)

    def diff_lines(self) -> int:
        return sum(1 for ln in self.diff().splitlines() if (ln.startswith("+") or ln.startswith("-"))
                   and not ln.startswith("+++") and not ln.startswith("---"))

    def low_risk(self) -> str | None:
        """None when the patch is low-risk, else the reason it is not. Low risk = a few `page.tsx` files whose only change is
        inside their existing `export const metadata` object, within the size limits, and valid under every other rule."""
        from aentazo.seo.nextjs import metadata_only_change

        if self.validate():
            return "it breaks a repository rule"
        if len(self.changes) > LOW_RISK_MAX_FILES:
            return f"it touches {len(self.changes)} files (low risk is up to {LOW_RISK_MAX_FILES})"
        if self.diff_lines() > LOW_RISK_MAX_LINES:
            return f"it changes {self.diff_lines()} lines (low risk is up to {LOW_RISK_MAX_LINES})"
        for c in self.changes:
            if not c.path.endswith("/page.tsx") and c.path != "page.tsx":
                return f"{c.path} is not a page file"
            if not metadata_only_change(c.before, c.after):
                return f"{c.path} changes more than its existing metadata block"
        return None

    def hash(self) -> str:
        return hashlib.sha256(self.diff().encode("utf-8")).hexdigest()[:16]

    def summary(self) -> dict[str, Any]:
        return {"title": self.title, "files": [c.path for c in self.changes], "diff_hash": self.hash(), "diff_lines": self.diff_lines(),
                "diff": self.diff()[:20000], "rollback_diff": self.rollback()[:20000]}
