# Labeling tool

Local, keyboard-first page for expert posture labels (trained-scorer spec TS2).
It replaces hand-typing severities into the Notion table; Notion stays the
source of truth after a sync.

```sh
source .venv/bin/activate
python -m technique_titan.labeling          # opens http://127.0.0.1:8765/
```

- Lists every image under `data/raw/` that is not already in `data/labels.csv`
  (`smoke_test/` excluded). `--include-labeled` shows those too.
- Runs the same MediaPipe path as `technique_titan.batch.process_folder`, so the
  `left`/`right` hand it shows is the one the eval join will match.
- Writes `data/labels_staging.csv` (gitignored) in `labels_template.csv` column
  order plus `session_id`, `view`, `lighting`, `source_kind`, `yaml_seen`.
  Skipped images go to `data/labels_staging.skipped.json`.
- Blind by default: YAML metrics and severities stay hidden until you press `y`,
  and the row records `yaml_seen=yes` when they were shown.
- Binds to 127.0.0.1, serves only files found under the image root, and accepts
  JSON POSTs only.

Keys: `1`/`2`/`3` (or `g`/`w`/`c`) set good/warning/critical and move to the next
criterion; the fifth auto-saves and advances. `a` fills the rest with good and
saves. `Tab` switches hand, `b` applies one label set to both hands, `h` picks the hand when nothing was detected, `x` skips,
`←`/`→` move between images, `.` jumps to the next unlabeled one, `y` shows the
YAML reference, `o` toggles the overlay, `n`/`s` edit notes/session.

Label images even when MediaPipe finds no hand (press `h` to say which hand, or
leave it as `both`). They do not join to features today, but blurry, dark and
distant photos are the evaluation set for detection robustness: they measure
how often the product can score a real user's camera at all. Skip (`x`) only when
no posture is visible.

After a session: sync the staged rows into Notion (agent workflow in
`AGENTS.md`), export to `data/labels.csv`, then rerun batch and eval.
