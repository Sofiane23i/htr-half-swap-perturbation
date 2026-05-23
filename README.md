# HTR Half-Swap Perturbation

A data-augmentation / adversarial-perturbation toolkit for **Handwritten Text Recognition (HTR)** research.  
Given a set of word-image crops and their IAM-style annotations, it splits each image into two horizontal halves, swaps them, and lets you manually correct the resulting transcriptions through an interactive GUI.

---

## Overview

| Step | Script | Purpose |
|------|--------|---------|
| 1 | `half_swap_perturbation.py` | Generate perturbed images (split + swap halves) with adjustable split point per image |
| 2 | `annotation_rectifier.py` | Manually correct the ASCII transcriptions for the perturbed images |

### What the perturbation looks like

```
Original word image:   [ L E F T  |  R I G H T ]
                              ↕ swap
Perturbed word image:  [ R I G H T  |  L E F T ]
```

The split position is **fully adjustable** per image via slider or numeric input before export.

---

## Requirements

```
Python >= 3.8
Pillow
tkinter  (stdlib on Windows/macOS; install python3.x-tk on Linux/WSL)
```

Install Pillow:
```bash
pip install Pillow
```

On **Ubuntu / Debian / WSL**:
```bash
sudo apt-get install python3.x-tk   # replace x with your Python minor version
```

---

## Dataset Format

Both scripts expect the **IAM word-level annotation format**:

```
# Columns: img_id  quality  writer  x  y  w  h  pos_tag  word
a01-000u-00-01 ok 154 507 766 213 48 NN MOVE
a01-000u-00-03 ok 154 919 757 166 78 VB stop
```

| Column | Description |
|--------|-------------|
| `img_id` | Unique image identifier |
| `quality` | `ok` / `err` |
| `writer` | Writer ID |
| `x y` | Top-left corner of bounding box in the full page image |
| `w h` | Width and height of the bounding box |
| `pos_tag` | Part-of-speech tag |
| `word` | Ground-truth transcription |

Image files live in an `images/` folder and follow the naming convention  
`{img_id}__{word}.png` (or just `{img_id}.png`).

---

## Step 1 — Generate Perturbed Images

```bash
python half_swap_perturbation.py
```

Optional arguments:

| Argument | Default | Description |
|----------|---------|-------------|
| `--images-dir` | `images` | Folder containing original word images |
| `--annotations` | `selected_annotations.txt` | Input annotation file |
| `--output-dir` | `output_perturbed` | Output folder |

### GUI controls

| Control | Action |
|---------|--------|
| Image list (left panel) | Click to jump to any image |
| Red line on original | Current split position |
| Blue line on perturbed | Join seam after swap |
| Slider | Drag to adjust split point |
| Pixel entry box | Type exact split position + Enter |
| **M** key | Reset split to image midpoint |
| **S** key | Skip / un-skip this image |
| **← →** arrow keys | Previous / next image |
| **Ctrl+S** | Save all & export |

### Output

```
output_perturbed/
├── images/                      # perturbed PNG/JPEG files (same filenames)
├── perturbed_annotations.txt    # annotations with original word text
└── split_points.txt             # img_id → split_x → image_width (reproducibility log)
```

---

## Step 2 — Rectify Annotations

After the swap, the visual word order changes.  
This tool lets you manually correct each transcription by comparing the original and perturbed images side-by-side.

```bash
python annotation_rectifier.py
```

Optional arguments:

| Argument | Default | Description |
|----------|---------|-------------|
| `--orig-images` | `images` | Original word images |
| `--pert-images` | `output_perturbed/images` | Perturbed word images |
| `--annotations` | `output_perturbed/perturbed_annotations.txt` | File to rectify |
| `--output` | `output_perturbed/rectified_annotations.txt` | Corrected output file |

### GUI controls

| Control | Action |
|---------|--------|
| List (left) | Green = corrected, Yellow = pending |
| **Enter** | Confirm typed transcription and advance |
| **Keep original** | Accept the original word unchanged |
| **← →** arrow keys | Navigate (only when text entry is not focused) |
| **Jump to first pending** | Skip to next uncorrected entry |
| **Ctrl+S** | Export final annotation file |

### Auto-save & Resume

Progress is saved automatically after every confirmed entry to  
`rectified_annotations_progress.txt`.  
Reopen the tool at any time — all previous corrections are restored.

### Output

```
output_perturbed/
├── rectified_annotations.txt          # final corrected annotation file
└── rectified_annotations_progress.txt # auto-save (resume support)
```

---

## Folder Structure

```
perturbation_study/
├── images/                        # original word image crops (IAM)
├── selected_annotations.txt       # input annotation file (IAM format)
├── half_swap_perturbation.py      # Step 1: generate perturbed images
├── annotation_rectifier.py        # Step 2: manually correct transcriptions
├── analysis_report.txt            # corpus statistics (reference)
├── perturbation_worksheet.csv     # optional analysis worksheet
└── output_perturbed/
    ├── images/
    ├── perturbed_annotations.txt
    ├── split_points.txt
    ├── rectified_annotations.txt
    └── rectified_annotations_progress.txt
```

---

## Notes

- The bounding-box fields (`x y w h`) are **unchanged** in both output files — they still refer to positions in the original full-page document image.
- The perturbation is purely **visual** (pixel-level). No assumptions are made about character boundaries.
- `split_points.txt` records the exact split position used for each image, making experiments fully **reproducible**.

---

## License

MIT
