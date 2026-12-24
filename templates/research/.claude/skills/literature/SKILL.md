---
name: literature
description: How to use papers cheaply and correctly - the text cache, citing page numbers, adding papers, related-work searches. Use whenever a claim rests on a paper, when theory is written, or when related work is searched.
---

# Literature

- PDFs live in the folder `PAPERS_DIR` from `notes/local.env` (read-only for agents). `.claude/tools/lit_cache.sh` writes their
  text to `notes/lit/`, index `notes/lit/INDEX.md`. It needs pdftotext (poppler).
- Pages are separated by form feeds, so the page of a hit is `awk -v RS='\f' '/pattern/ {print NR}' "<file>.txt"`.
- Search for the term, read only the lines around it, cite as `<pdf> p.<n>`. Never read a whole paper into the main context; for
  a full read give a subagent the path and the exact question.
- New paper: the user saves the PDF into the folder, then run `lit_cache.sh` again.
- Related work: search arXiv, OpenReview, Semantic Scholar; one row per relevant hit in `notes/RELATED_WORK.md`. "No prior work"
  needs the list of search terms that were tried.
- Check that a cited paper exists and says what you cite it for. Statements our argument needs go to `theory-expert` with the page.
