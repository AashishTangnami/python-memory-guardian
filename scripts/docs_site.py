"""MkDocs hooks for files shared with the repository and Marketplace."""

import re
from pathlib import Path

from mkdocs.exceptions import PluginError
from mkdocs.structure.files import File

ROOT = Path(__file__).resolve().parents[1]


def on_files(files, config):
    # The original Markdown lives one level above docs/.
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    files.append(File.generated(config, "changelog.md", content=changelog.replace("](docs/", "](")))
    files.append(File.generated(config, "images/icon.png", abs_src_path=str(ROOT / "images/icon.png")))


def on_page_markdown(markdown, page, config, files):
    """Keep relative links useful in a checkout and point outside-site links at GitHub."""
    # Markdown otherwise treats an unmatched fence as ordinary text.
    fence = None
    for number, line in enumerate(markdown.splitlines(), 1):
        stripped = line.strip()
        if fence is None:
            marker = re.match(r"`{3,}|~{3,}", stripped)
            if marker:
                fence = marker[0], number
        elif stripped.startswith(fence[0]) and not stripped.strip(fence[0][0]):
            fence = None
    if fence:
        raise PluginError(f"{page.file.src_uri}:{fence[1]}: unclosed code fence")

    docs = Path(config.docs_dir)
    source = docs / page.file.src_uri

    def repository_link(match):
        path, _, fragment = match[1].partition("#")
        target = (source.parent / path).resolve()
        if target.is_relative_to(docs):
            return match[0]
        if not target.is_relative_to(ROOT) or not target.exists():
            raise PluginError(f"{page.file.src_uri}: missing repository target {match[1]}")
        kind = "tree" if target.is_dir() else "blob"
        url = f"{config.repo_url}/{kind}/main/{target.relative_to(ROOT).as_posix()}"
        return "](" + url + ("#" + fragment if fragment else "") + ")"

    return re.sub(r"\]\((\.\./[^\s)]+)\)", repository_link, markdown)
