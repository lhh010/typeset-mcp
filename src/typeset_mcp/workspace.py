from __future__ import annotations

from pathlib import Path

from .errors import TypesetError

_roots: tuple[Path, ...] = ()
_restrict = False


def configure(roots: tuple[Path, ...], restrict: bool) -> None:
    global _roots, _restrict
    _roots = tuple(Path(root).expanduser().resolve() for root in roots)
    _restrict = restrict


def roots() -> tuple[Path, ...]:
    return _roots


def resolve(path: str) -> Path:
    """Resolve a possibly relative path against the first root; enforce roots."""
    resolved = Path(path).expanduser()
    if not resolved.is_absolute() and _roots:
        resolved = _roots[0] / resolved
    resolved = resolved.resolve()
    if _restrict and _roots:
        for root in _roots:
            try:
                resolved.relative_to(root)
                break
            except ValueError:
                continue
        else:
            raise TypesetError(
                "PATH_OUTSIDE_ROOT",
                f"{resolved} is outside the configured workspace roots",
            )
    return resolved
