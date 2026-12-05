import hashlib
import os
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import pymupdf4llm


def generate_local_paper_id(file_bytes: bytes, filename: str) -> str:
    """Create a deterministic local ID compatible with arXiv ID DB keys."""
    digest = hashlib.sha256(file_bytes).hexdigest()[:10]
    stem = re.sub(r"[^a-zA-Z0-9_-]", "", Path(filename).stem)[:20]
    return f"local-{stem}-{digest}"


def _find_main_tex(root_dir: Path) -> Path:
    """Locate the main .tex file containing \\documentclass."""
    tex_files = list(root_dir.rglob("*.tex"))
    if not tex_files:
        raise ValueError("No .tex file found in the uploaded archive.")

    for tex_path in tex_files:
        text = tex_path.read_text(encoding="utf-8", errors="ignore")
        if r"\documentclass" in text:
            return tex_path

    # Fallback to the largest .tex file if \documentclass is missing
    return max(tex_files, key=lambda p: p.stat().st_size)


def _resolve_tex_includes(
    tex_path: Path,
    base_dir: Path,
    visited: set[Path] | None = None,
) -> str:
    """Recursively inline \\input{} and \\include{} directives."""
    if visited is None:
        visited = set()

    resolved = tex_path.resolve()
    if resolved in visited:
        return ""
    visited.add(resolved)

    content = tex_path.read_text(encoding="utf-8", errors="ignore")
    # Strip LaTeX line comments while keeping escaped \%
    content = re.sub(r"(?<!\\)%.*$", "", content, flags=re.MULTILINE)

    include_pattern = re.compile(r"\\(?:input|include)\{([^}]+)\}")

    def _replace_match(match: re.Match) -> str:
        rel_target = match.group(1).strip()
        if not rel_target.endswith(".tex"):
            rel_target += ".tex"
        target_path = (base_dir / rel_target).resolve()
        if not target_path.exists():
            # Also try relative to the current file's parent directory
            target_path = (tex_path.parent / rel_target).resolve()
        if target_path.exists():
            return _resolve_tex_includes(target_path, base_dir, visited)
        return ""

    return include_pattern.sub(_replace_match, content)


def parse_tex_to_sections(merged_tex: str, fallback_title: str) -> dict[str, Any]:
    """Split merged LaTeX source into title, abstract, and structured sections."""
    title_match = re.search(r"\\title(?:\[[^\]]*\])?\{(.+?)\}", merged_tex, re.DOTALL)
    title = title_match.group(1).strip() if title_match else fallback_title

    abstract_match = re.search(
        r"\\begin\{abstract\}(.+?)\\end\{abstract\}", merged_tex, re.DOTALL
    )
    abstract = abstract_match.group(1).strip() if abstract_match else ""

    # Extract body between \begin{document} and \end{document} if present
    body_match = re.search(
        r"\\begin\{document\}(.+?)\\end\{document\}", merged_tex, re.DOTALL
    )
    body = body_match.group(1) if body_match else merged_tex

    # Split by \section or \subsection headings
    sec_pattern = re.compile(r"\\(section|subsection)\*?\{([^}]+)\}")
    matches = list(sec_pattern.finditer(body))

    sections = []
    skip_titles = {"references", "acknowledgments", "acknowledgements", "bibliography"}

    for idx, m in enumerate(matches):
        level = 1 if m.group(1) == "section" else 2
        heading = m.group(2).strip()
        if heading.lower() in skip_titles:
            continue

        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(body)
        sec_text = body[start:end].strip()

        if len(sec_text) < 50:
            continue

        # Collect display equations inside the section
        equations = re.findall(
            r"\\begin\{(?:equation|align|gather)\*?\}(.+?)\\end\{(?:equation|align|gather)\*?\}",
            sec_text,
            re.DOTALL,
        )

        sections.append(
            {
                "title": heading,
                "level": level,
                "content": sec_text,
                "equations": [eq.strip() for eq in equations],
                "figures": [],
                "tables": [],
            }
        )

    return {"title": title, "abstract": abstract, "sections": sections}


def parse_pdf_to_sections(pdf_path: Path, fallback_title: str) -> dict[str, Any]:
    """Parse a local PDF using pymupdf4llm and split by Markdown headings."""
    md_text = pymupdf4llm.to_markdown(str(pdf_path))
    heading_pattern = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)
    matches = list(heading_pattern.finditer(md_text))

    sections = []
    for idx, m in enumerate(matches):
        level = len(m.group(1))
        heading = m.group(2).strip()
        if heading.lower() in {"references", "acknowledgments", "acknowledgements"}:
            continue

        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(md_text)
        sec_text = md_text[start:end].strip()
        if len(sec_text) < 50:
            continue

        sections.append(
            {
                "title": heading,
                "level": level,
                "content": sec_text,
                "equations": [],
                "figures": [],
                "tables": [],
            }
        )

    # Fallback if no Markdown headings were detected
    if not sections:
        sections.append(
            {
                "title": "Full Paper",
                "level": 1,
                "content": md_text,
                "equations": [],
                "figures": [],
                "tables": [],
            }
        )

    return {"title": fallback_title, "abstract": "", "sections": sections}


def ingest_uploaded_file(file_bytes: bytes, filename: str) -> tuple[str, dict[str, Any]]:
    """Entry point for .pdf, .tex, and .zip uploads."""
    paper_id = generate_local_paper_id(file_bytes, filename)
    suffix = Path(filename).suffix.lower()
    fallback_title = Path(filename).stem

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        saved_path = tmp_dir / filename
        saved_path.write_bytes(file_bytes)

        if suffix == ".pdf":
            parsed = parse_pdf_to_sections(saved_path, fallback_title)
        elif suffix == ".tex":
            merged = _resolve_tex_includes(saved_path, tmp_dir)
            parsed = parse_tex_to_sections(merged, fallback_title)
        elif suffix == ".zip":
            extract_dir = tmp_dir / "extracted"
            with zipfile.ZipFile(saved_path, "r") as zf:
                zf.extractall(extract_dir)
            main_tex = _find_main_tex(extract_dir)
            merged = _resolve_tex_includes(main_tex, main_tex.parent)
            parsed = parse_tex_to_sections(merged, fallback_title)
        else:
            raise ValueError(f"Unsupported file type: {suffix}. Use .pdf, .tex, or .zip.")

    return paper_id, parsed
