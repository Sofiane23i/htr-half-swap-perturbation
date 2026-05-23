#!/usr/bin/env python3
"""
Half-Swap Perturbation Tool
---------------------------
Splits each word image into two halves and swaps their positions.
Provides a tkinter GUI for visual inspection and per-image split-point
rectification before exporting.

Usage (run from the workspace root, or pass explicit paths):
    python half_swap_perturbation.py
    python half_swap_perturbation.py --images-dir images
                                     --annotations selected_annotations.txt
                                     --output-dir  output_perturbed

Keyboard shortcuts (inside the GUI):
    Left / Right arrows  : previous / next image
    M                    : reset split to midpoint
    S                    : skip current image
    Ctrl+S               : Save All & Export
"""

import os
import sys
import argparse
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk, ImageDraw


# ---------------------------------------------------------------------------
# Core logic
# ---------------------------------------------------------------------------

def load_annotations(filepath: str) -> list[dict]:
    """Parse the annotation file; skip comment lines starting with '#'."""
    entries = []
    with open(filepath, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 9:
                continue
            img_id, quality, writer, x, y, w, h, pos_tag = parts[:8]
            word = " ".join(parts[8:])
            entries.append(
                {
                    "img_id": img_id,
                    "quality": quality,
                    "writer": writer,
                    "x": int(x),
                    "y": int(y),
                    "w": int(w),
                    "h": int(h),
                    "pos_tag": pos_tag,
                    "word": word,
                    "raw": line,
                }
            )
    return entries


def find_image(img_id: str, images_dir: str) -> str | None:
    """Return full path to the image for img_id, or None if not found."""
    for fname in os.listdir(images_dir):
        name_no_ext = os.path.splitext(fname)[0]
        if name_no_ext == img_id or name_no_ext.startswith(img_id + "__"):
            return os.path.join(images_dir, fname)
    return None


def swap_halves(img: Image.Image, split_x: int) -> Image.Image:
    """Return a new image with left [0:split_x] and right [split_x:W] halves swapped."""
    w, h = img.size
    split_x = max(1, min(split_x, w - 1))
    left = img.crop((0, 0, split_x, h))
    right = img.crop((split_x, 0, w, h))
    out = Image.new(img.mode, (w, h))
    out.paste(right, (0, 0))
    out.paste(left, (w - split_x, 0))
    return out


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

CANVAS_W, CANVAS_H = 520, 220          # display canvas size
SCALE_MAX = 8.0                        # max zoom for tiny images
PAD = 6


class PerturbationApp(tk.Tk):
    def __init__(self, entries: list[dict], images_dir: str, output_dir: str):
        super().__init__()
        self.title("Half-Swap Perturbation  –  Visual Rectification")
        self.resizable(True, True)

        self.entries = entries
        self.images_dir = images_dir
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

        # Per-image overrides: img_id -> split_x (int)
        self.split_overrides: dict[str, int] = {}
        # Set of img_ids the user chose to skip
        self.skipped: set[str] = set()

        self._pil_cache: dict[str, Image.Image] = {}   # img_id -> PIL image
        self.current_idx: int = 0

        self._build_ui()
        self._load_entry(0)

        # Key bindings
        self.bind("<Left>",   lambda _: self._prev())
        self.bind("<Right>",  lambda _: self._next())
        self.bind("<m>",      lambda _: self._reset_split())
        self.bind("<M>",      lambda _: self._reset_split())
        self.bind("<s>",      lambda _: self._skip())
        self.bind("<S>",      lambda _: self._skip())
        self.bind("<Control-s>", lambda _: self._save_all())

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        # ---- Left panel: scrollable listbox ----------------------------
        left = tk.Frame(self, width=240, bd=1, relief=tk.SUNKEN)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=PAD, pady=PAD)
        left.pack_propagate(False)

        tk.Label(left, text="Image list", font=("Arial", 9, "bold")).pack(pady=(4, 0))

        sb = tk.Scrollbar(left, orient=tk.VERTICAL)
        self.listbox = tk.Listbox(
            left, selectmode=tk.SINGLE, width=30,
            yscrollcommand=sb.set, font=("Courier", 8)
        )
        sb.config(command=self.listbox.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.pack(fill=tk.BOTH, expand=True)

        for e in self.entries:
            self.listbox.insert(tk.END, f"{e['img_id']}  [{e['word']}]")
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)

        # ---- Right panel -----------------------------------------------
        right = tk.Frame(self)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=PAD, pady=PAD)

        # Info bar
        self.lbl_info = tk.Label(
            right, text="", anchor="w", font=("Arial", 9), bg="#f5f5f5",
            relief=tk.SUNKEN, padx=4
        )
        self.lbl_info.pack(fill=tk.X, pady=(0, 4))

        # Canvas pair
        canvas_frame = tk.Frame(right)
        canvas_frame.pack(fill=tk.BOTH, expand=True)

        for col, title in enumerate(("Original  (red line = split)", "Perturbed  (halves swapped)")):
            tk.Label(canvas_frame, text=title, font=("Arial", 9, "bold")).grid(
                row=0, column=col, padx=12
            )
            canvas_frame.columnconfigure(col, weight=1)

        self.canvas_orig = tk.Canvas(canvas_frame, bg="#d0d0d0",
                                     width=CANVAS_W, height=CANVAS_H)
        self.canvas_orig.grid(row=1, column=0, padx=12, pady=4, sticky="nsew")

        self.canvas_pert = tk.Canvas(canvas_frame, bg="#d0d0d0",
                                     width=CANVAS_W, height=CANVAS_H)
        self.canvas_pert.grid(row=1, column=1, padx=12, pady=4, sticky="nsew")
        canvas_frame.rowconfigure(1, weight=1)

        # Slider
        slider_frame = tk.Frame(right)
        slider_frame.pack(fill=tk.X, pady=(6, 2))

        tk.Label(slider_frame, text="Split position (px from left): ").pack(side=tk.LEFT)
        self.split_var = tk.IntVar(value=0)
        self.split_slider = tk.Scale(
            slider_frame, from_=1, to=500, orient=tk.HORIZONTAL,
            variable=self.split_var, length=440,
            command=self._on_slider_change,
            showvalue=False
        )
        self.split_slider.pack(side=tk.LEFT)
        self.lbl_px = tk.Label(slider_frame, text="", width=8, anchor="w")
        self.lbl_px.pack(side=tk.LEFT)

        # Numeric entry for precise input
        tk.Label(slider_frame, text="  or enter px: ").pack(side=tk.LEFT)
        self.entry_split = tk.Entry(slider_frame, width=6)
        self.entry_split.pack(side=tk.LEFT)
        self.entry_split.bind("<Return>", self._on_entry_split)

        # Buttons
        btn_frame = tk.Frame(right)
        btn_frame.pack(fill=tk.X, pady=4)

        tk.Button(btn_frame, text="◀ Prev  [←]", width=12, command=self._prev).pack(side=tk.LEFT, padx=3)
        tk.Button(btn_frame, text="Next ▶  [→]", width=12, command=self._next).pack(side=tk.LEFT, padx=3)
        tk.Button(btn_frame, text="Midpoint  [M]", width=13, command=self._reset_split).pack(side=tk.LEFT, padx=3)
        tk.Button(btn_frame, text="Skip  [S]", width=10,
                  fg="#c62828", command=self._skip).pack(side=tk.LEFT, padx=3)

        tk.Button(
            btn_frame, text="💾  Save All & Export  [Ctrl+S]",
            width=26, bg="#1b5e20", fg="white",
            font=("Arial", 9, "bold"), command=self._save_all
        ).pack(side=tk.RIGHT, padx=6)

        # Status bar
        self.lbl_status = tk.Label(
            right, text="Adjust the split line, then click Save All & Export.",
            anchor="w", fg="#1565c0", font=("Arial", 8)
        )
        self.lbl_status.pack(fill=tk.X, side=tk.BOTTOM)

    # ------------------------------------------------------------------
    # Navigation
    # ------------------------------------------------------------------

    def _on_list_select(self, _event):
        sel = self.listbox.curselection()
        if sel:
            self._load_entry(sel[0])

    def _prev(self):
        if self.current_idx > 0:
            self._load_entry(self.current_idx - 1)

    def _next(self):
        if self.current_idx < len(self.entries) - 1:
            self._load_entry(self.current_idx + 1)

    def _load_entry(self, idx: int):
        self.current_idx = idx
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(idx)
        self.listbox.see(idx)

        entry = self.entries[idx]
        img_id = entry["img_id"]

        img_path = find_image(img_id, self.images_dir)
        if img_path is None:
            self.lbl_info.config(
                text=f"[{idx+1}/{len(self.entries)}]  {img_id}  —  IMAGE FILE NOT FOUND",
                fg="red"
            )
            self._current_pil = None
            return

        # Load + cache
        if img_id not in self._pil_cache:
            self._pil_cache[img_id] = Image.open(img_path).convert("RGB")
        self._current_pil = self._pil_cache[img_id]
        iw, ih = self._current_pil.size

        # Split position (saved override or default midpoint)
        split_x = self.split_overrides.get(img_id, iw // 2)
        self.split_slider.config(from_=1, to=iw - 1)
        self.split_var.set(split_x)
        self.entry_split.delete(0, tk.END)
        self.entry_split.insert(0, str(split_x))

        skip_tag = "  [SKIPPED]" if img_id in self.skipped else ""
        self.lbl_info.config(
            text=(
                f"[{idx+1}/{len(self.entries)}]   {img_id}   |   word: {entry['word']}"
                f"   |   image: {iw}×{ih} px   |   split: {split_x} px{skip_tag}"
            ),
            fg="#555555" if skip_tag else "#000000",
        )
        self._refresh_canvases()

    # ------------------------------------------------------------------
    # Slider / entry callbacks
    # ------------------------------------------------------------------

    def _on_slider_change(self, _=None):
        if self._current_pil is None:
            return
        split_x = self.split_var.get()
        entry = self.entries[self.current_idx]
        self.split_overrides[entry["img_id"]] = split_x
        self.lbl_px.config(text=f"{split_x} px")
        self.entry_split.delete(0, tk.END)
        self.entry_split.insert(0, str(split_x))
        self._refresh_canvases()
        # Update info line split value
        self.lbl_info.config(
            text=self.lbl_info.cget("text").split("|   split:")[0]
            + f"|   split: {split_x} px"
        )

    def _on_entry_split(self, _event):
        if self._current_pil is None:
            return
        try:
            val = int(self.entry_split.get())
        except ValueError:
            return
        iw = self._current_pil.width
        val = max(1, min(val, iw - 1))
        self.split_var.set(val)
        self._on_slider_change()

    def _reset_split(self):
        if self._current_pil is None:
            return
        mid = self._current_pil.width // 2
        self.split_var.set(mid)
        self._on_slider_change()

    def _skip(self):
        entry = self.entries[self.current_idx]
        img_id = entry["img_id"]
        if img_id in self.skipped:
            self.skipped.discard(img_id)
            self.lbl_status.config(text=f"Un-skipped: {img_id}")
        else:
            self.skipped.add(img_id)
            self.lbl_status.config(text=f"Skipped: {img_id}  (press S again to un-skip)")
        self._load_entry(self.current_idx)

    # ------------------------------------------------------------------
    # Canvas rendering
    # ------------------------------------------------------------------

    def _refresh_canvases(self):
        if self._current_pil is None:
            for c in (self.canvas_orig, self.canvas_pert):
                c.delete("all")
            return
        split_x = self.split_var.get()

        # Original + red split line
        orig_display = self._current_pil.copy()
        draw = ImageDraw.Draw(orig_display)
        draw.line([(split_x, 0), (split_x, orig_display.height - 1)], fill="red", width=2)
        self._blit(orig_display, self.canvas_orig)

        # Perturbed
        perturbed = swap_halves(self._current_pil, split_x)
        # Draw thin separator line at the join point
        draw2 = ImageDraw.Draw(perturbed)
        join_x = self._current_pil.width - split_x   # width of right half
        draw2.line([(join_x, 0), (join_x, perturbed.height - 1)], fill=(0, 100, 255), width=1)
        self._blit(perturbed, self.canvas_pert)

    def _blit(self, pil_img: Image.Image, canvas: tk.Canvas):
        """Scale image to fit canvas and display it."""
        canvas.update_idletasks()
        cw = max(canvas.winfo_width(), CANVAS_W)
        ch = max(canvas.winfo_height(), CANVAS_H)
        iw, ih = pil_img.size
        scale = min(cw / iw, ch / ih, SCALE_MAX)
        nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
        resized = pil_img.resize((nw, nh), Image.NEAREST)
        photo = ImageTk.PhotoImage(resized)
        canvas.delete("all")
        canvas.create_image(cw // 2, ch // 2, anchor="center", image=photo)
        canvas._photo_ref = photo   # keep reference to prevent GC

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _save_all(self):
        out_img_dir = os.path.join(self.output_dir, "images")
        os.makedirs(out_img_dir, exist_ok=True)

        saved, not_found, skipped_count = 0, 0, 0
        annotation_rows = []

        for entry in self.entries:
            img_id = entry["img_id"]

            if img_id in self.skipped:
                skipped_count += 1
                continue

            img_path = find_image(img_id, self.images_dir)
            if img_path is None:
                not_found += 1
                continue

            # Load (use cache if available)
            if img_id not in self._pil_cache:
                self._pil_cache[img_id] = Image.open(img_path).convert("RGB")
            pil = self._pil_cache[img_id]
            iw = pil.width

            split_x = self.split_overrides.get(img_id, iw // 2)
            perturbed = swap_halves(pil, split_x)

            out_path = os.path.join(out_img_dir, os.path.basename(img_path))
            # Preserve original file format
            ext = os.path.splitext(img_path)[1].lower()
            if ext in (".jpg", ".jpeg"):
                perturbed.convert("RGB").save(out_path, quality=95)
            else:
                perturbed.save(out_path)

            annotation_rows.append(
                f"{entry['img_id']} {entry['quality']} {entry['writer']} "
                f"{entry['x']} {entry['y']} {entry['w']} {entry['h']} "
                f"{entry['pos_tag']} {entry['word']}"
            )
            saved += 1

        # Write annotation file
        ann_path = os.path.join(self.output_dir, "perturbed_annotations.txt")
        with open(ann_path, "w", encoding="utf-8") as fh:
            fh.write("# HALF-SWAP PERTURBED ANNOTATIONS\n")
            fh.write("# Perturbation: image split at split_x, halves swapped (right‖left)\n")
            fh.write("# Columns: img_id  quality  writer  x  y  w  h  pos_tag  word\n")
            fh.write("#\n")
            for row in annotation_rows:
                fh.write(row + "\n")

        # Write a split-points log so the experiment is reproducible
        splits_path = os.path.join(self.output_dir, "split_points.txt")
        with open(splits_path, "w", encoding="utf-8") as fh:
            fh.write("# img_id  split_x  image_width\n")
            for entry in self.entries:
                img_id = entry["img_id"]
                if img_id in self.skipped:
                    continue
                if img_id not in self._pil_cache:
                    continue
                iw = self._pil_cache[img_id].width
                split_x = self.split_overrides.get(img_id, iw // 2)
                fh.write(f"{img_id}  {split_x}  {iw}\n")

        self.lbl_status.config(
            text=f"Exported {saved} images  |  skipped {skipped_count}  |  not found {not_found}"
                 f"  →  {self.output_dir}"
        )
        messagebox.showinfo(
            "Export complete",
            f"Perturbed images saved:  {saved}\n"
            f"Skipped:                 {skipped_count}\n"
            f"Not found:               {not_found}\n\n"
            f"Output folder:\n  {self.output_dir}\n\n"
            f"Files written:\n"
            f"  images/                  (perturbed images)\n"
            f"  perturbed_annotations.txt\n"
            f"  split_points.txt         (reproducibility log)",
        )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Half-swap word-image perturbation with visual rectification GUI"
    )
    parser.add_argument(
        "--images-dir", default="images",
        help="Folder containing word images (default: images/)"
    )
    parser.add_argument(
        "--annotations", default="selected_annotations.txt",
        help="Annotation file (default: selected_annotations.txt)"
    )
    parser.add_argument(
        "--output-dir", default="output_perturbed",
        help="Output folder (default: output_perturbed/)"
    )
    args = parser.parse_args()

    if not os.path.isfile(args.annotations):
        sys.exit(f"ERROR: annotation file not found: {args.annotations}")
    if not os.path.isdir(args.images_dir):
        sys.exit(f"ERROR: images folder not found:   {args.images_dir}")

    entries = load_annotations(args.annotations)
    if not entries:
        sys.exit("ERROR: no annotations parsed from file.")

    print(f"Loaded {len(entries)} annotations from {args.annotations}")
    print(f"Images directory : {args.images_dir}")
    print(f"Output directory : {args.output_dir}")

    app = PerturbationApp(entries, args.images_dir, args.output_dir)
    app.mainloop()


if __name__ == "__main__":
    main()
