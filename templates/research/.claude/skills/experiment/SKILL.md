---
name: experiment
description: Protocol for designing, running and judging experiments. Use whenever a run or sweep is designed, a result or a "better/worse" claim is made, or a change might alter results.
---

# Experiment protocol

## Before any run: write it down (notes/NOTES.md → Experiments, id E<n>)
- **Question and decision rule**, fixed before any result is read: metric, arms, budget, number of seeds, and what counts as a
  difference. Usual minimum: 3 seeds for a comparison, 5 for a claim in a paper; a test fixed in advance *and* a gain larger
  than the spread between seeds. Report every seed.
- **Selection on validation only.** Hyperparameters, stopping point and checkpoint come from a held-out split of the training
  data. The test set is read once per final configuration.
- **Equal arms**: same model size, data, preprocessing, training budget, tuning effort and evaluation code. Diff the logged
  configurations of the arms and attach the diff.
- **Reference check**: the baseline reaches a published number for the same setup (cite source and page) within a margin you
  set beforehand. If it does not, fix the baseline before running the method.
- **Ablations** that isolate the claimed mechanism belong in the same sweep (`notes/ABLATIONS.md`).
- **Cost**: hours per arm times seeds, and which machine.
- Review: `domain-expert` until NOTHING MATERIAL LEFT, then `supervisor`, then the user's go for this batch.

## Running
1. Everything the runs need is committed; the commit id is logged with each run. Nothing they depend on lives in a temporary
   folder.
2. Smoke run: few steps, one seed, the whole path including logging and evaluation.
3. Claim the server (`.claude/tools/atlas.sh board claim ...`), and in the place your group uses for claims, if there is one.
4. Queue file on the server, one run per line: `<label> <command>`. Start it in tmux:
   `.claude/tools/run_queue.sh <queue file> <gpu>`; on servers others use too, start `.claude/tools/gpu_yield.sh` next to it.
5. Watch from here: `.claude/tools/watch_queues.sh` in the background. It returns when a run fails, when all are done, or after
   the time you give it.
6. Release the claim when the queue ends.

## Judging
- Refresh the snapshot (`export_runs.py`, see its header), compute the fixed metric with a script kept in `notes/analysis/`, apply
  the rule as written. A changed rule is a new experiment.
- A tracker's summary value is usually the *last* logged value, not the best. A crashed run is not a result.
- Report negative and null results with their run ids. State what the result does not show.
