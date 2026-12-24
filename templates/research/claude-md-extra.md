## Research rules
- **Results are sacred.** A number goes into notes, slides or a paper only with its run ids, the commit and the evaluation
  protocol. Nothing is selected on the test set: hyperparameters, epochs and checkpoints use a held-out validation split.
- **Ask first on the results path** (losses, model, data, evaluation, hyperparameters, experiment design): `domain-expert`
  until it answers NOTHING MATERIAL LEFT, then `supervisor`, then the user decides.
- **The rule comes before the run**: question, metric, number of seeds and what counts as a difference are written down in
  `notes/NOTES.md` → Experiments before any result is read (skill `experiment`). Negative results are reported too.
- **Theory claims need a source or a checked proof**: paper and page from the text cache (skill `literature`), or a statement of
  ours that `theory-expert` reviewed.
- **Every decision that can change results names its ablation**: a row in `notes/ABLATIONS.md`, or `ablation: none - <reason>`. A
  Stop hook checks it.
- **Runs**: the user approves each batch. Before it: `domain-expert` on the whole diff since the last verified run, a short
  smoke run, a claim on the shared server (`.claude/tools/atlas.sh board`). Runs go through `run_queue.sh`, watched by
  `watch_queues.sh`.
- **AI use** is recorded: one row in `notes/AI_USAGE.md` per landed change, for the statement most venues ask for.
- Code that may be published carries no server names, home folders, experiment-tracker accounts or tokens. Those live in
  `notes/local.env` (never in git) and in `~/.ssh/config`.
- Forks and submodules: skill `fork-change`. Work done on a server: skill `server-sync`. Problems in a teammate's part: skill
  `teammate-message`, never a silent fix.
