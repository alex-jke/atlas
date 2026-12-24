#!/usr/bin/env python3
"""Build, archive and index review pages for local commits before the user pushes them.

The page shows each change (one commit, or consecutive commits that belong together) with why/what, the evidence
(command output read from files, never retyped), what was not verified, the fresh reviewer's report, and the diff
ordered for reading: files with notes first, mechanical files last and collapsed.

Subcommands (run from anywhere; paths are resolved against the repository root):
  new <name> <rev-range>   create notes/review_pages/<date>-<name>/ with a notes.json skeleton, then run `checks`.
                           The range must end at HEAD because the checks run on the working tree.
  checks <folder>          run the standard checks, save each full output as ev_*.txt in the folder.
  build <folder>           write <folder>/review.html from <folder>/notes.json; refuses unfinished notes.
  doc <name> <file.md>... [--reference <file.md>...]
                           create notes/review_pages/<date>-<name>/ for markdown documents (plans, drafts): the
                           files are copied to sources/, every `## ` section gets a verdict box, reference
                           files are collapsed and have none. A section whose heading ends in ` [info]`
                           (state, measurements, context) is shown without a verdict box and is not counted.
                           Builds review.html right away. Needs the Python package `markdown` (with uv: `uv run
                           --no-project --with markdown python .claude/tools/review_page.py doc ...`).
  index                    rewrite notes/review_pages/INDEX.md from all folders.

The page works as a local file; verdict buttons save only when it is published as a private Claude artifact (the agent
does that when the user wants it, not the tool), with
  capabilities = {"db": {}, "user": {}, "comments": {"composer_only": true}}
then store the page URL in notes.json as "url". After the push, store the pushed hash as "pushed", then run
`index`. Verdicts (db collection `verdicts`) are copied to <folder>/verdicts/verdicts/<id>.json.

Comments made on the page live on the artifact only: the page cannot read them back and there is no export. Open the
page link to read them; the archive holds the verdicts and their notes.

The notes.json format: `new` writes a skeleton with every field; replace each TODO.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
REVIEW_ROOT = REPO_ROOT / "notes" / "review_pages"
TEMPLATE = Path(__file__).parent / "review_page_template.html"
INDEX_NAME = "INDEX.md"
NOTES_NAME = "notes.json"
SOURCES_SUBDIR = "sources"
DOC_KIND = "doc"
SECTION_MARK = "## "
INFO_MARK = " [info]"
CODE_FENCE = "```"
PAGE_NAME = "review.html"
VERDICTS_SUBDIR = Path("verdicts") / "verdicts"
TODO = "TODO"
NO_VALUE = "-"

TESTS_ALL_FILE = "ev_tests_all.txt"


@dataclass(frozen=True)
class Check:
    name: str
    cmd: tuple[str, ...]
    file: str
    in_tests_all: bool = False


CHECKS: tuple[Check, ...] = (
    Check("tests", ("bash", "-c", "{{TEST_COMMAND}}"), "ev_tests.txt", in_tests_all=True),
)

PUSH_FOOTER = """<section class="push">
      <h2>Push</h2>
      <p>From the repository root, once every change is approved:</p>
      <div class="cmdrow"><pre id="pushcmd">{{PUSH}}</pre><button type="button" id="copy">Copy</button></div>
      <h3>After the push</h3>{{AFTER}}
    </section>"""
PUSH_SCRIPT = r"""document.getElementById("copy").addEventListener("click", async (ev) => {
  const text = document.getElementById("pushcmd").textContent;
  try { await navigator.clipboard.writeText(text); ev.target.textContent = "Copied"; }
  catch {
    const range = document.createRange(); range.selectNodeContents(document.getElementById("pushcmd"));
    const sel = getSelection(); sel.removeAllRanges(); sel.addRange(range); ev.target.textContent = "Selected";
  }
});

"""
DOC_FOOTER = '<section class="push"><p>Reply in the terminal when done.</p></section>'
DOC_STATUS = ["Select text in a section to comment on it, then approve the section or ask a question."]
DOC_CSS = """/* Rendered markdown inside document sections. */
.md { max-width: 90ch; }
.md > :first-child { margin-top: 0; }
.md ul, .md ol { margin: 0 0 10px; padding-left: 22px; display: grid; gap: 4px; }
.md table { display: block; overflow-x: auto; border-collapse: collapse; margin: 0 0 12px; font-size: 14px; }
.md th, .md td { border: 1px solid var(--line); padding: 5px 10px; text-align: left; vertical-align: top; }
.md th { background: var(--hunk); }
.md pre { background: var(--hunk); border-radius: 6px; margin: 0 0 12px; }
.md pre code { background: none; padding: 0; }
.md blockquote { margin: 0 0 10px; padding-left: 14px; border-left: 3px solid var(--line); color: var(--muted); }
.reference-text { padding: 4px 16px 12px; max-width: 90ch; overflow-wrap: anywhere; }
"""

EVIDENCE_TAIL_LINES = 40
HUNK_HEADER = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$")
BEHAVIOUR_KINDS = {"unchanged", "loud", "results"}


@dataclass
class Line:
    kind: str  # "add", "del" or "ctx"
    old: int | None
    new: int | None
    text: str


@dataclass
class Hunk:
    header: str
    lines: list[Line] = field(default_factory=list)


@dataclass
class FileDiff:
    path: str
    hunks: list[Hunk] = field(default_factory=list)

    def counts(self) -> tuple[int, int]:
        lines = [ln for h in self.hunks for ln in h.lines]
        return sum(ln.kind == "add" for ln in lines), sum(ln.kind == "del" for ln in lines)


def git(args: Sequence[str], repo: Path = REPO_ROOT) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, cwd=repo).stdout


def git_diff(commits: list[str], repo: Path) -> str:
    return git(["diff", "-U3", f"{commits[0]}^..{commits[-1]}"], repo)


def parse_diff(text: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    old_no = new_no = 0
    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            files.append(FileDiff(path=raw.split(" b/", 1)[1]))
        elif raw.startswith(("--- ", "+++ ", "index ", "new file", "deleted file", "similarity", "rename ")):
            continue
        elif m := HUNK_HEADER.match(raw):
            old_no, new_no = int(m[1]), int(m[2])
            files[-1].hunks.append(Hunk(header=raw))
        elif files and files[-1].hunks:
            hunk = files[-1].hunks[-1]
            if raw.startswith("+"):
                hunk.lines.append(Line("add", None, new_no, raw[1:]))
                new_no += 1
            elif raw.startswith("-"):
                hunk.lines.append(Line("del", old_no, None, raw[1:]))
                old_no += 1
            elif raw.startswith("\\"):
                continue
            else:
                hunk.lines.append(Line("ctx", old_no, new_no, raw[1:]))
                old_no += 1
                new_no += 1
    return files


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def inline(text: str) -> str:
    """Escape, then render `code` spans (the only markup the notes use)."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(text))


def bullets(items: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>"


def tail(path: Path, n: int = EVIDENCE_TAIL_LINES) -> str:
    return "\n".join(path.read_text().splitlines()[-n:])


def render_file(fd: FileDiff, notes: list[dict[str, str]], collapsed: bool, label: str) -> str:
    adds, dels = fd.counts()
    pending = list(notes)
    rows: list[str] = []
    for hunk in fd.hunks:
        hits = [n for n in pending if any(n["match"] in ln.text for ln in hunk.lines if ln.kind != "del")]
        for n in hits:
            pending.remove(n)
            rows.append(f'<tr class="note"><td colspan="3"><div class="notebox">{inline(n["note"])}</div></td></tr>')
        rows.append(f'<tr class="hunk"><td colspan="3">{esc(hunk.header)}</td></tr>')
        for ln in hunk.lines:
            hit = any(n["match"] in ln.text for n in hits) and ln.kind != "del"
            sign = {"add": "+", "del": "-", "ctx": " "}[ln.kind]
            rows.append(
                f'<tr class="{ln.kind}{" hit" if hit else ""}"><td class="ln">{ln.old or ""}</td>'
                f'<td class="ln">{ln.new or ""}</td><td class="code"><span class="sign">{sign}</span>'
                f"{esc(ln.text)}</td></tr>"
            )
    if pending:
        missing = ", ".join(n["match"] for n in pending)
        sys.exit(f"note text not found in {fd.path}: {missing!r}. Fix the 'match' strings in the notes file.")
    tag = f'<span class="tag">{esc(label)}</span>' if label else ""
    return (
        f'<details class="file"{"" if collapsed else " open"}><summary><span class="path">{esc(fd.path)}</span>'
        f'{tag}<span class="counts"><span class="plus">+{adds}</span> <span class="minus">−{dels}</span></span>'
        f'</summary><div class="diff"><table>{"".join(rows)}</table></div></details>'
    )


def verdict_box(cid: str) -> str:
    return f"""  <div class="verdict" data-id="{cid}">
    <div class="vbtns"><button type="button" data-v="approve">Approve</button>
      <button type="button" data-v="question">Question</button></div>
    <label for="note-{cid}">Note for Claude (optional)</label>
    <textarea id="note-{cid}" rows="2" placeholder="What should change, or what is unclear?"></textarea>
    <div class="vstate" aria-live="polite"></div>
  </div>"""


def render_change(index: int, change: dict[str, Any], base: Path) -> str:
    kind = change["behaviour"]["kind"]
    if kind not in BEHAVIOUR_KINDS:
        sys.exit(f"behaviour.kind of {change['id']} is {kind!r}; use one of {sorted(BEHAVIOUR_KINDS)}.")
    # A change in a submodule names it, e.g. "repo": "vendor/some-fork"; paths in focus/mechanical are then
    # relative to that repo.
    repo = change.get("repo", ".")
    files = parse_diff(git_diff(change["commits"], REPO_ROOT / repo))
    focus = change.get("focus", [])
    mechanical = set(change.get("mechanical", []))
    focus_order = list(dict.fromkeys(f["file"] for f in focus))
    by_path = {f.path: f for f in files}
    unknown = [p for p in focus_order + sorted(mechanical) if p not in by_path]
    if unknown:
        sys.exit(f"{change['id']}: files not in the diff: {unknown}")
    ordered = (
        [by_path[p] for p in focus_order]
        + [f for f in files if f.path not in focus_order and f.path not in mechanical]
        + [f for f in files if f.path in mechanical]
    )
    file_html = "".join(
        render_file(
            f,
            [n for n in focus if n["file"] == f.path],
            collapsed=f.path not in focus_order,
            label="mechanical" if f.path in mechanical else "",
        )
        for f in ordered
    )
    evidence = "".join(
        f'<details class="ev"><summary><span class="evlabel">{inline(e["label"])}</span>'
        f'<span class="evresult">{esc(tail(base / e["file"], 1))}</span></summary>'
        f'<pre class="cmd">$ {esc(e["cmd"])}</pre><pre class="out">{esc(tail(base / e["file"]))}</pre></details>'
        for e in change["evidence"]
    )
    review = change["review"]
    attachments = "".join(
        f'<details class="ev"><summary><span class="evlabel">{inline(a["label"])}</span></summary>'
        f'<pre class="prose">{esc((base / a["file"]).read_text())}</pre></details>'
        for a in change.get("attachments", [])
    )
    commits = " ".join(f"<code>{esc(c)}</code>" for c in change["commits"])
    if repo != ".":
        commits += f" in <code>{esc(repo)}</code>"
    cid = esc(change["id"])
    return f"""
<section class="change" id="{cid}">
  <header class="chead">
    <div class="eyebrow">Change {index} · {commits}</div>
    <h2>{inline(change["headline"])}</h2>
    <div class="chips"><span class="chip {kind}">{inline(change["behaviour"]["label"])}</span>
      {"".join(f'<span class="chip plain">{inline(c)}</span>' for c in change.get("chips", []))}</div>
  </header>
  <div class="grid">
    <div><h3>Why</h3>{bullets(change["why"])}</div>
    <div><h3>What changed</h3>{bullets(change["what"])}</div>
  </div>
  <h3>Evidence <span class="hint">command output from files, newest run</span></h3>{evidence}
  <h3>Not verified</h3>{bullets(change["unverified"])}
  <h3>Fresh review <span class="hint">{inline(review["summary"])}</span></h3>
  <div class="grid">
    <div><h4>Applied</h4>{bullets(review["applied"])}</div>
    <div><h4>Not applied</h4>{bullets(review["not_applied"]) if review["not_applied"] else "<p>None.</p>"}</div>
  </div>
  <details class="ev"><summary><span class="evlabel">Reviewer's report, unedited</span></summary>
    <pre class="prose">{esc((base / review["file"]).read_text())}</pre></details>
  {attachments}
  <h3>Diff <span class="hint">annotated files first, mechanical files last</span></h3>
  {file_html}
{verdict_box(cid)}
</section>"""


def unfinished_fields(node: Any, path: str) -> list[str]:
    """Paths of all values equal to TODO inside a JSON value."""
    if node == TODO:
        return [path]
    if isinstance(node, dict):
        return [p for key, value in node.items() for p in unfinished_fields(value, f"{path}.{key}" if path else key)]
    if isinstance(node, list):
        return [p for i, value in enumerate(node) for p in unfinished_fields(value, f"{path}[{i}]")]
    return []


def refuse_unfinished(notes: dict[str, Any]) -> None:
    top_level = {key: value for key, value in notes.items() if key != "changes"}
    problems = [f"top-level field {p}" for p in unfinished_fields(top_level, "")]
    for change in notes["changes"]:
        problems += [f"change {change['id']!r}, field {p}" for p in unfinished_fields(change, "")]
    if problems:
        sys.exit(f"{NOTES_NAME} is unfinished, replace every {TODO!r}:\n  " + "\n  ".join(problems))


def refuse_missing_review_files(notes: dict[str, Any], base: Path) -> None:
    for change in notes["changes"]:
        review_file = base / change["review"]["file"]
        if not review_file.is_file():
            sys.exit(
                f"change {change['id']!r}: review.file {review_file} does not exist yet. "
                "The reviewer writes its report there; run the review first."
            )


def fill_template(
    title: str, intro: str, status: list[str], ids: list[str], toc: str, body: str, footer: str, script: str, css: str
) -> str:
    return (
        TEMPLATE.read_text()
        .replace("{{TITLE}}", esc(title))
        .replace("{{INTRO}}", intro)
        .replace("{{STATUS}}", bullets(status))
        .replace("{{TOC}}", toc)
        .replace("{{CHANGES}}", body)
        .replace("{{FOOTER}}", footer)
        .replace("{{PUSH_SCRIPT}}", script)
        .replace("{{EXTRA_CSS}}", css)
        .replace("{{IDS}}", json.dumps(ids))
    )


def toc_item(index: int, section_id: str, text_html: str, has_verdict: bool) -> str:
    state = f'<span class="tstate" data-for="{esc(section_id)}">open</span>' if has_verdict else ""
    return (
        f'<li><a href="#{esc(section_id)}"><span class="tnum">{index}</span><span class="ttext">{text_html}'
        f"</span></a>{state}</li>"
    )


def build_diff_page(folder: Path, notes: dict[str, Any]) -> tuple[str, int]:
    refuse_unfinished(notes)
    refuse_missing_review_files(notes, folder)
    changes = notes["changes"]
    footer = PUSH_FOOTER.replace("{{PUSH}}", esc(notes["push"])).replace("{{AFTER}}", bullets(notes["after_push"]))
    page = fill_template(
        notes["title"],
        "".join(f"<p>{inline(p)}</p>" for p in notes["intro"]),
        notes["status"],
        [c["id"] for c in changes],
        "".join(toc_item(i, c["id"], inline(c["headline"]), True) for i, c in enumerate(changes, 1)),
        "".join(render_change(i, c, folder) for i, c in enumerate(changes, 1)),
        footer,
        PUSH_SCRIPT,
        "",
    )
    return page, len(changes)


@dataclass(frozen=True)
class DocSection:
    id: str
    file: str
    heading: str
    markdown: str
    info: bool


def split_sections(text: str) -> tuple[str, list[tuple[str, str]]]:
    """(intro, [(heading, body)]) of a markdown text, split at `## ` headings outside code fences."""
    intro: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    in_fence = False
    for line in text.splitlines():
        if line.startswith(CODE_FENCE):
            in_fence = not in_fence
        if not in_fence and line.startswith(SECTION_MARK):
            sections.append((line[len(SECTION_MARK):].strip(), []))
        else:
            (sections[-1][1] if sections else intro).append(line)
    return "\n".join(intro).strip(), [(heading, "\n".join(body).strip()) for heading, body in sections]


def doc_sources(folder: Path, notes: dict[str, Any]) -> list[tuple[Path, str, list[tuple[str, str]]]]:
    """(path, intro, sections) of every main file of a doc folder."""
    return [(folder / rel, *split_sections((folder / rel).read_text())) for rel in notes["sources"]]


def doc_sections(folder: Path, notes: dict[str, Any]) -> list[DocSection]:
    """All sections of the main files, with ids unique across the folder (file stem + heading slug)."""
    result: list[DocSection] = []
    used: set[str] = set()
    for path, _, sections in doc_sources(folder, notes):
        for raw_heading, body in sections:
            info = raw_heading.endswith(INFO_MARK)
            heading = raw_heading.removesuffix(INFO_MARK)
            base = f"{path.stem}-{slug(heading) or 'section'}"
            section_id, n = base, 1
            while section_id in used:
                n += 1
                section_id = f"{base}-{n}"
            used.add(section_id)
            result.append(DocSection(section_id, path.name, heading, body, info))
    return result


def render_markdown(text: str) -> str:
    import markdown  # not in the standard library; only doc pages need it

    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])


def render_doc_section(section: DocSection) -> str:
    return f"""
<section class="change" id="{esc(section.id)}">
  <header class="chead">
    <div class="eyebrow">{esc(section.file)}</div>
    <h2>{inline(section.heading)}</h2>
  </header>
  <div class="md">{render_markdown(section.markdown)}</div>
{'' if section.info else verdict_box(esc(section.id))}
</section>"""


def render_references(folder: Path, notes: dict[str, Any]) -> str:
    if not notes["references"]:
        return ""
    texts = "".join(
        f'<details class="ev"><summary><span class="evlabel">{esc(Path(rel).name)}</span></summary>'
        f'<div class="md reference-text">{render_markdown((folder / rel).read_text())}</div></details>'
        for rel in notes["references"]
    )
    return f'\n<section class="change"><header class="chead"><h2>Reference</h2></header>{texts}</section>'


def build_doc_page(folder: Path, notes: dict[str, Any]) -> tuple[str, int]:
    sections = doc_sections(folder, notes)
    decidable = [s for s in sections if not s.info]
    intro = "".join(
        f'<div class="md">{render_markdown(text)}</div>' for _, text, _ in doc_sources(folder, notes) if text
    )
    page = fill_template(
        notes["title"],
        intro,
        DOC_STATUS,
        [s.id for s in decidable],
        "".join(toc_item(i, s.id, inline(s.heading), not s.info) for i, s in enumerate(sections, 1)),
        "".join(render_doc_section(s) for s in sections) + render_references(folder, notes),
        DOC_FOOTER,
        "",
        DOC_CSS,
    )
    return page, len(decidable)


def build(folder: Path) -> None:
    out_path = folder / PAGE_NAME
    notes = json.loads((folder / NOTES_NAME).read_text())
    if notes.get("kind") == DOC_KIND:
        page, count = build_doc_page(folder, notes)
        unit = "sections"
    else:
        page, count = build_diff_page(folder, notes)
        unit = "changes"
    out_path.write_text(page)
    print(f"wrote {out_path} ({len(page) // 1024} KiB, {count} {unit})")


def create_doc_folder(
    name: str, sources: list[Path], references: list[Path], root: Path = REVIEW_ROOT
) -> Path:
    folder = root / f"{date.today().isoformat()}-{name}"
    if folder.exists():
        sys.exit(f"{folder} already exists. Archived notes and verdicts are never overwritten; pick another name.")
    names = [p.name for p in (*sources, *references)]
    clashes = sorted({n for n in names if names.count(n) > 1})
    if clashes:
        sys.exit(f"file names must be unique, they are copied into one folder: {clashes}. Rename a copy.")
    (folder / SOURCES_SUBDIR).mkdir(parents=True)
    for path in (*sources, *references):
        shutil.copy2(path, folder / SOURCES_SUBDIR / path.name)
    notes = {
        "kind": DOC_KIND,
        "title": name,
        "sources": [str(Path(SOURCES_SUBDIR) / p.name) for p in sources],
        "references": [str(Path(SOURCES_SUBDIR) / p.name) for p in references],
    }
    (folder / NOTES_NAME).write_text(json.dumps(notes, indent=2) + "\n")
    return folder


@dataclass(frozen=True)
class CommitInfo:
    short_hash: str
    subject: str
    body: str


def commits_in_range(rev_range: str, repo: Path = REPO_ROOT) -> list[CommitInfo]:
    """Commits of `rev_range`, oldest first."""
    if not rev_range.endswith("..HEAD"):
        sys.exit(f"range {rev_range!r} must end at HEAD (written <base>..HEAD): the checks run on the working tree.")
    fields_sep, commit_sep = "\x1f", "\x1e"
    out = git(["log", "--reverse", f"--format=%h{fields_sep}%s{fields_sep}%b{commit_sep}", rev_range], repo)
    commits = [c for c in out.split(commit_sep) if c.strip()]
    infos = [CommitInfo(*c.strip("\n").split(fields_sep)) for c in commits]
    if not infos:
        sys.exit(f"range {rev_range!r} contains no commits.")
    return infos


def slug(subject: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-")


def skeleton_change(commit: CommitInfo) -> dict[str, Any]:
    what = [line[2:] for line in commit.body.splitlines() if line.startswith("- ")]
    return {
        "id": slug(commit.subject),
        "commits": [commit.short_hash],
        "headline": commit.subject,
        "behaviour": {"kind": TODO, "label": TODO},
        "chips": [],
        "why": [TODO],
        "what": what,
        "evidence": [
            {"label": "Unit tests (HEAD)", "cmd": "see ev_tests_all.txt", "file": TESTS_ALL_FILE},
            *(
                {"label": c.name, "cmd": " ".join(c.cmd), "file": c.file}
                for c in CHECKS
                if not c.in_tests_all
            ),
        ],
        "unverified": [TODO],
        "review": {
            "file": f"review_{commit.short_hash}.md",
            "summary": TODO,
            "applied": [TODO],
            "not_applied": [TODO],
        },
        "focus": [],
        "mechanical": [],
    }


def create_skeleton(name: str, rev_range: str, root: Path = REVIEW_ROOT, repo: Path = REPO_ROOT) -> Path:
    folder = root / f"{date.today().isoformat()}-{name}"
    if folder.exists():
        sys.exit(f"{folder} already exists. Archived notes and verdicts are never overwritten; pick another name.")
    changes = [skeleton_change(c) for c in commits_in_range(rev_range, repo)]
    skeleton = {
        "title": name,
        "intro": [TODO],
        "status": [TODO],
        "changes": changes,
        "push": TODO,
        "after_push": [TODO],
    }
    folder.mkdir(parents=True)
    (folder / NOTES_NAME).write_text(json.dumps(skeleton, indent=2) + "\n")
    print(f"created {folder / NOTES_NAME} with {len(changes)} changes")
    return folder


def last_line(text: str) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "(no output)"


def run_checks(folder: Path, checks: Sequence[Check] = CHECKS, repo: Path = REPO_ROOT) -> bool:
    """Run every check from the repo root, save its output, print one line each. True if all passed."""
    all_ok = True
    in_all: list[str] = []
    for check in checks:
        proc = subprocess.run(check.cmd, capture_output=True, text=True, cwd=repo, check=False)
        # uv reports installs on stderr; stdout last keeps the tool's own summary as the last line.
        output = proc.stderr + proc.stdout
        (folder / check.file).write_text(output)
        status = "ok  " if proc.returncode == 0 else "FAIL"
        all_ok = all_ok and proc.returncode == 0
        print(f"{status} {check.name}: {last_line(output)}")
        if check.in_tests_all:
            in_all.append(f"{check.name}: {last_line(output)}")
    status_text = git(["status", "--porcelain"], repo).strip() or "clean"
    header = f"HEAD {git(['rev-parse', 'HEAD'], repo).strip()}\ngit status --porcelain: {status_text}\n\n"
    (folder / TESTS_ALL_FILE).write_text(header + "\n".join(in_all) + "\n")
    return all_ok


def verdict_cell(folder: Path, change_id: str) -> tuple[str, bool]:
    """(verdict, has_note) of one change; the verdict is NO_VALUE when none was saved."""
    path = folder / VERDICTS_SUBDIR / f"{change_id}.json"
    if not path.is_file():
        return NO_VALUE, False
    doc = json.loads(path.read_text())
    return doc["verdict"], bool(doc.get("note", "").strip())


FOLDER_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:-(.+))?$")
INDEX_HEADER = (
    "# Review pages\n\n"
    "Generated by `.claude/tools/review_page.py index`; do not edit.\n"
    "Comments: open the page link; verdicts and notes are archived here (in each folder's `verdicts/`).\n\n"
    "| Date | Name | Commits | Page | Verdicts | Has note | Pushed |\n|---|---|---|---|---|---|---|\n"
)


def index_row(folder: Path) -> str:
    match = FOLDER_NAME.match(folder.name)
    if match is None:
        sys.exit(f"{folder} is not named <YYYY-MM-DD> or <YYYY-MM-DD>-<name>; move or rename it.")
    when, name = match[1], match[2] or NO_VALUE
    notes = json.loads((folder / NOTES_NAME).read_text())
    if notes.get("kind") == DOC_KIND:
        ids = [s.id for s in doc_sections(folder, notes) if not s.info]
        commits = f"{DOC_KIND}: " + " ".join(Path(rel).name for rel in notes["sources"])
    else:
        ids = [change["id"] for change in notes["changes"]]
        commits = " ".join(c for change in notes["changes"] for c in change["commits"])
    verdicts = [(cid, *verdict_cell(folder, cid)) for cid in ids]
    verdict_text = "<br>".join(f"{cid}: {verdict}" for cid, verdict, _ in verdicts)
    any_note = "yes" if any(has_note for _, _, has_note in verdicts) else "no"
    url = notes.get("url", NO_VALUE)
    pushed = notes.get("pushed", NO_VALUE)
    return f"| {when} | {name} | {commits} | {url} | {verdict_text} | {any_note} | {pushed} |\n"


def write_index(root: Path = REVIEW_ROOT) -> Path:
    folders = sorted(p for p in root.iterdir() if (p / NOTES_NAME).is_file())
    index_path = root / INDEX_NAME
    index_path.write_text(INDEX_HEADER + "".join(index_row(f) for f in folders))
    print(f"wrote {index_path} ({len(folders)} folders)")
    return index_path


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    new_p = sub.add_parser("new", help="create a folder with a notes skeleton, then run the checks")
    new_p.add_argument("name")
    new_p.add_argument("rev_range", help="<base>..HEAD")
    doc_p = sub.add_parser("doc", help="create a review page for markdown documents and build it")
    doc_p.add_argument("name")
    doc_p.add_argument("files", nargs="+", type=Path)
    doc_p.add_argument("--reference", action="append", type=Path, default=[], help="files shown collapsed, no verdict")
    for command in ("checks", "build"):
        sub.add_parser(command).add_argument("folder", type=Path)
    sub.add_parser("index")
    args = parser.parse_args(argv)
    if args.command == "new":
        folder = create_skeleton(args.name, args.rev_range)
        sys.exit(0 if run_checks(folder) else 1)
    elif args.command == "doc":
        build(create_doc_folder(args.name, args.files, args.reference))
    elif args.command == "checks":
        sys.exit(0 if run_checks(args.folder) else 1)
    elif args.command == "build":
        build(args.folder)
    else:
        write_index()


if __name__ == "__main__":
    main()
