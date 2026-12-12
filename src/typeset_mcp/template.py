"""create_project: scaffold a multi-chapter project from a template."""

from __future__ import annotations

from pathlib import Path

from .errors import TypesetError

TEMPLATES = {
    "academic": {
        "manifest": (
            "title: 论文标题\n"
            "author: [作者甲, 作者乙]\n"
            "affiliation: 研究机构\n"
            "abstract: 请概述问题、研究方法、主要结果和局限性。\n"
            "keywords: [关键词一, 关键词二]\n"
            "theme: academic\n"
            "style: mono\n"
            "lang: zh\n"
            "pagination: balanced\n"
            "imageLayout: auto\n"
            "chapters: [paper.md]\n"
        ),
        "chapters": {
            "paper.md": (
                "# 引言\n\n说明研究问题和已有工作的局限。\n\n"
                "# 方法\n\n给出实验设计与数据来源。\n\n"
                "# 结果\n\n报告主要发现和不确定性。\n\n"
                "# 讨论\n\n解释结果并说明适用范围。\n"
            ),
        },
    },
    "report": {
        "manifest": (
            "title: My Report\n"
            "author: Your Name\n"
            "date: \"2026-12-01\"\n"
            "theme: report\n"
            "style: modern\n"
            "accent: teal\n"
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
            "style: modern\n"
            "accent: teal\n"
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
    "exam": {
        "manifest": (
            "title: Course Exam\n"
            "author: Instructor\n"
            "theme: homework\n"
            "lang: zh\n"
            "chapters:\n"
            "  - exam.md\n"
        ),
        "chapters": {
            "exam.md": (
                "## 一、选择题（每题 2 分）\n\n"
                "1. 问题描述...\n\n"
                "   - A. 选项 A\n"
                "   - B. 选项 B\n"
                "   - C. 选项 C\n"
                "   - D. 选项 D\n\n"
                "## 二、填空题（每空 2 分）\n\n"
                "1. ______ 是 TCP 的三次握手中的第一步。\n\n"
                "## 三、简答题\n\n"
                "1. 简述滑动窗口协议的工作原理。\n\n"
                "## 四、计算题\n\n"
                "1. 已知 RTT = 20ms，传播时延 = 10ms，求...\n"
            ),
        },
    },
    "cheatsheet": {
        "manifest": (
            "title: Subject Cheatsheet\n"
            "author: Your Name\n"
            "theme: homework\n"
            "lang: zh\n"
            "chapters:\n"
            "  - sheet.md\n"
        ),
        "chapters": {
            "sheet.md": (
                "## Core Concepts\n\n"
                "::: columns\n\n"
                "**Definition 1**: explanation\n\n"
                "**Formula**: $E = mc^2$\n\n"
                "::: column-break\n\n"
                "**Key Property**: description\n\n"
                "**Common Pitfall**: warning\n\n"
                ":::\n\n"
                "## Quick Reference Table\n\n"
                "| Concept | Formula | Notes |\n"
                "|---|---|---|\n"
                "| Item 1 | $a^2 + b^2$ | note |\n"
                "| Item 2 | $\\sum x_i$ | note |\n"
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
