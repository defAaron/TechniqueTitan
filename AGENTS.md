# Agent instructions — Technique Titan

## Project status (2026-11-11)

Folder READMEs under the repo root describe each subsystem. The [root README](README.md) is the map.

| Track | Shipped | Next |
|---|---|---|
| Product | React + FastAPI; sign-in required for photo, video, and live; opt-in **progress** save + `/progress`; weekly **coach focus** and template tips; optional on-device wording (hidden until `VITE_COACH_MODEL_*` is set) | Phase **3b** remainder: a11y, capture guidance |
| Engine | MediaPipe → geometry → YAML score → dwell-smoothed coach plan | Hold-out macro **0.689** vs ≥85% (NFR-ACC-2) |
| ML (offline) | `technique_titan.eval`, `technique_titan.ml`, `notebooks/scoring_tuning.ipynb`. API flag `SCORER=ml_with_fallback` exists; default remains YAML | Label real photos; promote ML only after it beats YAML on the real-image hold-out |
| Data | `data/labels.csv` (33 real + 82 `f*` rows); frozen hold-out **10** ids | Notion export → batch → eval after every label change |

Roadmap detail: [`docs/ROADMAP.md`](docs/ROADMAP.md). ML sequence: [`docs/ML_UPGRADE.md`](docs/ML_UPGRADE.md).

## Before starting any new task

1. **Read [`docs/errors.md`](docs/errors.md)** — chronological log of significant past failures, root causes, and fixes.
2. Skim the **Quick checklist** at the top of that file and confirm your plan will not reintroduce a known failure mode.
3. When you fix a new significant error, **append** an entry to `docs/errors.md` (and update the checklist if it may recur).

## Git history (agents)

Prefer **staggered commits** over one large commit at the end of a task. Each commit should be a coherent slice a human can review in isolation (fixture → engine + tests → integration → web lib + tests → UI → docs). Aim for roughly **3–8 commits** on a typical feature-sized change; avoid a single squashed dump and avoid **30+** tiny commits.

- Write messages as complete sentences focused on **why** (use a HEREDOC for `git commit -m`).
- Only commit when the user asks, except where a task plan explicitly requires commits at the end of a problem (e.g. [`docs/superpowers/plans/2026-10-13-personalized-coach.md`](docs/superpowers/plans/2026-10-13-personalized-coach.md)).
- Do not push unless the user asks. Do not amend or force-push to rewrite history unless the user explicitly requests it (e.g. splitting unpushed work with `git reset --soft`).
- Never commit secrets (`.env`, `.env.local`, `service_role`, tokens, adapter weights under gitignored paths).

## Expert labeling (Notion)

The **classification table** for ground-truth labels lives in Notion, not in the
repo. Use the **Notion MCP** (`user-notion`) to read and update it.

| | |
|---|---|
| **Page** | `techniquetitan` |
| **URL** | https://app.notion.com/p/3c68fa97c1488038b113e233ad10f278 |
| **Columns** | `filename`, `hand`, `wrist_height`, `finger_curvature`, `thumb_position`, `wrist_lateral`, `hand_arch`, `notes` |

**Agent workflow**

1. `notion-search` — query `techniquetitan` (or `notion-list-recent-pages` if recently opened).
2. `notion-fetch` — load the page; the table is inline markdown under `<content>`.
3. `notion-update-page` — `replace_content` or `update_content` on the table; fill criterion columns (`good` / `warning` / `critical`) and `hand` (`left` / `right`). Leave `filename` as the path under `data/raw/` (e.g. `excellent/1.png`).
4. When labels are needed for batch scoring, export the table to `data/labels.csv` (same columns as [`data/labels_template.csv`](data/labels_template.csv)) and run `process_folder --labels data/labels.csv`.

Raw images are grouped by severity folder under `data/raw/` (`excellent/`, `good/`, `warning/`, `critical/`) with numbered filenames (`1.png`, `2.png`, …). Filename rows in Notion should match those paths.

See [`data/README.md`](data/README.md) for batch intake and CSV export notes.

## Related docs

- [`docs/DEPLOY.md`](docs/DEPLOY.md) — Vercel / Render / Streamlit deploy
- [`docs/PRD.md`](docs/PRD.md) — product requirements
- [`docs/ROADMAP.md`](docs/ROADMAP.md) — phased delivery
- [`docs/ML_UPGRADE.md`](docs/ML_UPGRADE.md) — AI/ML upgrade path (eval before custom models)
- [`docs/ML_LOGISTIC_REGRESSION.md`](docs/ML_LOGISTIC_REGRESSION.md) — offline learned scorer math and rationale
- [`README.md`](README.md) — setup and architecture
- [`data/README.md`](data/README.md) — raw data layout + labeling
- [`docs/superpowers/plans/2026-10-13-personalized-coach.md`](docs/superpowers/plans/2026-10-13-personalized-coach.md) — personalized coach build plan (problem-at-a-time + staggered commits)

## graphify

The local code graph lives in `graphify-out/`. Install the CLI with `uv tool install 'graphifyy[sql]'` to include the Supabase migrations. When the user invokes `/graphify`, use the installed project skill.

- Use `graphify query "<question>"` to orient on architecture and cross-file relationships. Use `graphify explain "<symbol>"` for a focused lookup and verify important findings against the source.
- Refresh an existing graph after code changes with `graphify update .`. To build the graph and its HTML and Markdown outputs from scratch, run `graphify extract . --code-only` followed by `graphify cluster-only . --no-label`.
