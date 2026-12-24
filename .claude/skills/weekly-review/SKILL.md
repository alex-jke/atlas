---
name: weekly-review
description: Weekly review of how the setup works across projects. Turns the week's transcript signals into at most five verified bottlenecks with proposed fixes. Use when the prompt says "Weekly review" or the user asks for it.
---

# Weekly review

Inputs: `local/state/weekly/<date>-signals.md` (extract, costs no tokens; make it with `bin/atlas weekly signals`) and, with a second model,
`<date>-draft.md`. Read the draft first and the signals to check its claims. Keep this session small.

1. **Did last week's fixes hold?** This comes first. For each fix in the last `local/reports/weekly/*.md`: built (file, commit), installed (the
   hook is in the settings; a script alone is not a fix), reaches its reader, and did the number that motivated it move? Not installed
   after a week: a decision for the user, not another message.
2. Verify each bottleneck in the draft against the quoted evidence. Drop what you cannot confirm.
3. At most five, ranked by cost times frequency. For each: evidence, cost, smallest fix, and whether it is a change to the hub (small: do
   it in `local/`) or to a project (a proposal through `bin/atlas send`). Prefer a hook or script to another sentence in a CLAUDE.md.
4. Write `local/reports/weekly/<date>.md`, at most 60 lines, and one desk row per decision. `bin/atlas check`, `bin/atlas drift`.
5. Finish with five lines for the user. They may want to run `/context` or `/doctor` themselves; suggest at most one.

The signals quote the user's prompts. They stay in `local/` and go to the second model only when its module is on.
