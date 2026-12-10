# LipiGate visual-defect probe — gated TPU side-track

**Hard cutoff: Dec 11, 2026, 14:00 IST.** If this probe is not calibrated
(temperature + abstention threshold chosen on validation) **and** exported to
ONNX with `threshold.json` + `metrics.json` saved by then, it is cut cleanly
and LipiGate ships as the deterministic core only. The core gate never
imports anything in this directory and never depends on Kaggle, torch, or
ONNX at judge runtime.

## What it would add

The core proves CLDR plural selection and font cmap coverage. It cannot see
the rendered result: tofu/.notdef boxes, clipped descenders/matras from a
too-short line box, or ellipsis truncation. This probe classifies a rendered
384×128 crop into `clean / tofu / vertical_clip / truncation` and
**abstains** below a validation-chosen confidence threshold.

## Files

- `render_crops.py` — deterministic crop generator (PIL + the repo's real
  OFL Noto fonts + TinyLatin). Reads variant texts from
  `../data/catalog.json`, balanced classes, group split by
  (rendered font_family × locale × key) at 70/15/15 with no group leakage,
  writes PNGs + `manifest.csv` (seed, group, cmap missing-ratio, clip
  fraction) + `summary.json`.
  - Smoke: `../.venv/bin/python render_crops.py --n 240 --seed 7`
    → `smoke_crops/` (git-ignored). Pillow was installed into `.venv` only;
    it is **not** a core dependency.
  - Kaggle scale: `--n 12000`.
- `kaggle_tpu_lipigate.ipynb` — self-contained, ready to upload. It downloads
  the same OFL Noto fonts, regenerates crops inline (compact mirror of
  `render_crops.py`; group = correct-font × locale × key), trains a small
  CNN with PyTorch/XLA on TPU (CPU/GPU fallback), fits temperature scaling
  on validation, picks the abstention threshold for a **≤1% false-CLEAR
  budget** (defect called `clean` among accepted crops), touches test once,
  and exports `lipigate_vision.onnx` + `threshold.json` + `metrics.json` to
  `/kaggle/working/`, with an optional ONNX parity check.

## Running on Kaggle (user action needed)

1. Kaggle account → **phone verification may be required** before TPU
   accelerator quota is granted. This is the one step only the account
   holder can do.
2. Create a notebook, upload `kaggle_tpu_lipigate.ipynb`, set
   **Accelerator = TPU** and **Internet = ON** (font download).
3. Run all cells top-to-bottom (~12k crops; generation is the slow part).
4. **Download** `lipigate_vision.onnx`, `threshold.json`, `metrics.json`
   from `/kaggle/working/` before the session ends — Kaggle working storage
   is not permanent. Never commit `kaggle.json` or any token.

## How results would integrate (only if the gate above is met)

Offline batch inference writes into the same Relate store:

```cypher
(:ModelArtifact {id, onnx_sha, threshold_sha, val_metrics_json})
(:RenderProbe:ProbeRun {kind:'VISION', confidence, label, model_sha, crop_sha})
  -[:OBSERVES]->(:Journey)
```

- High-confidence defect label → visual-hop `Finding` joined to the journey
  path receipt (a cmap PASS contradicted by a vision flag is surfaced, not
  silently overridden).
- Below threshold → `ABSTAIN` ⇒ journey `visual_status = VISUAL_REVIEW`.
  Abstention is never counted as PASS.
- `clean` at high confidence only upgrades `visual_status`; the core
  `raw_status` (plural + cmap) is unchanged.

## Honest limits

- **Synthetic crops only.** Defects are simulated transforms (hollow .notdef
  boxes, blanked lower ink band, forced ellipsis) over authored GlobeCart
  strings. No real-browser screenshots have been labeled, so synthetic→real
  transfer is **unmeasured**; report it that way in any submission copy.
- Arabic shaping relies on PIL/raqm; other platforms' shaping, line
  breaking, and OS rasterization are out of scope.
- A model that aces these crops may mostly have learned the simulation
  artifacts. The abstention budget is the safety story, not raw accuracy.
- No metrics exist until the notebook is actually run on Kaggle; nothing in
  this directory claims a measured result yet.
