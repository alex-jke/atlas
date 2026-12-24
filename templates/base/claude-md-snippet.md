## Atlas (shared knowledge across projects)
- Facts about machines, accounts and tools come from Atlas, not from memory: `.claude/tools/atlas.sh find <words>`, then
  `show <id>`. Do not copy them into this file.
- What the user prefers, one fact per file: @{{PREFERENCES}}
- Open hub messages are listed at session start; handle them with the skill `hub` before new work.
- At the end of a task, write what other projects could use to the outbox (skill `hub`).
