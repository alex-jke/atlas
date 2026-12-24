You review one week of Claude Code usage across one person's projects. The signals file below holds usage tables, their prompts, tool
errors and repeated shell commands, per project. Find the bottlenecks of the setup. Do not judge the project work or the person.

Quote the session id and time, or the table row, for every claim. Look for:
1. Corrections: prompts that correct, repeat or redirect the agent. What went wrong, how often?
2. Waste: tool errors that repeat with the same cause, commands a script could replace, retries because of permissions or the sandbox,
   large items in "What fills the context".
3. Cost: which project, agent and model spends most, and where a cheaper model could do the work.
4. Steps done by hand that the agent could check or do.

Answer in Markdown, at most 120 lines:
## Bottlenecks (ranked, at most 7)
Each: title, evidence (ids, counts), estimated cost, proposed fix (the smallest: a hook, a script, a rule, a skill), project.
## Good this week (at most 3)
## Open questions (at most 3)
Say "unclear" when the signals do not show something.
