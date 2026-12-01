"""create_project: scaffold a multi-chapter project from a template."""

from __future__ import annotations

from pathlib import Path

from .errors import TypesetError

TEMPLATES = {
    "report": {
        "manifest": (
            "title: My Report\n"
            "author: Your Name\n"
            "date: \"2026-12-01\"\n"
            "theme: report\n"
            "lang: zh\n"
            "chapters:\n"
            "  - chapter1.md\n"
            "  - chapter2.md\n"
            "keywords:\n"
            "  - keyword1\n"
        ),
        "chapters": {
            "chapter1.md": (
                "# Chapter 1\n\n"
                "## Section 1.1\n\n"
                "Content here.\n\n"
                "## Section 1.2\n\n"
                "More content.\n"
            ),
            "chapter2.md": (
                "# Chapter 2\n\n"
                "## Section 2.1\n\n"
                "Content here.\n"
            ),
        },
    },
    "homework": {
        "manifest": (
            "title: Homework N\n"
            "author: Student Name (ID)\n"
            "theme: homework\n"
            "lang: zh\n"
            "chapters:\n"
            "  - problems.md\n"
        ),
        "chapters": {
            "problems.md": (
                "# Problem 1\n\n"
                "**a.** Your solution here.\n\n"
                "**b.** Your solution here.\n\n"
                "# Problem 2\n\n"
                "**a.** Your solution here.\n"
            ),
        },
    },
    "slides": {
        "manifest": (
            "title: Presentation Title\n"
            "subtitle: Subtitle\n"
            "author: Your Name\n"
            "theme: beamer\n"
            "lang: zh\n"
            "chapters:\n"
            "  - slides.md\n"
        ),
        "chapters": {
            "slides.md": (
                "## Slide 1 Title\n\n"
                "3-5 bullet points here.\n\n"
                "## Slide 2 Title\n\n"
                "Content here.\n"
            ),
        },
    },
}


def create_project(directory: Path, template_name: str = "report") -> dict:
    """Create a project skeleton from a named template."""
    if template_name not in TEMPLATES:
        available = ", ".join(sorted(TEMPLATES))
        raise TypesetError(
            "TEMPLATE_NOT_FOUND",
            f"template '{template_name}' not found (available: {available})",
        )
    if not directory.exists():
        directory.mkdir(parents=True, exist_ok=True)
    elif any(directory.iterdir()):
        raise TypesetError("DIRECTORY_NOT_EMPTY", f"{directory} is not empty")

    template = TEMPLATES[template_name]
    manifest_name = "book.yaml" if template_name == "report" else "project.yaml"
    (directory / manifest_name).write_text(template["manifest"], encoding="utf-8")
    created = [manifest_name]
    for filename, content in template["chapters"].items():
        (directory / filename).write_text(content, encoding="utf-8")
        created.append(filename)

    return {
        "directory": str(directory),
        "template": template_name,
        "manifest": manifest_name,
        "files": created,
        "next": f"Edit the chapter files, then call typeset_project on {manifest_name}",
    }
