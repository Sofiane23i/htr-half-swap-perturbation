#!/usr/bin/env python3
"""
Annotation Rectifier
--------------------
Manually correct the ASCII word annotations of the perturbed images.

For each entry the tool shows:
  - Original image  (from  images/)
  - Perturbed image (from  output_perturbed/images/)

You type the corrected transcription and move on.
Progress is auto-saved after every edit so you can quit and resume.

Usage:
    python annotation_rectifier.py
    python annotation_rectifier.py \
        --orig-images   images \
        --pert-images   output_perturbed/images \
        --annotations   output_perturbed/perturbed_annotations.txt \
        --output        output_perturbed/rectified_annotations.txt
"""

import os
import sys
import argparse
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def load_annotations(filepath: str) -> list[dict]:
    entries = []
    with open(filepath, "r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.rstrip("\n")
            if not stripped.strip() or stripped.strip().startswith("#"):
                entries.append({"_comment": stripped})
                continue
            parts = stripped.split()
            if len(parts) < 9:
                entries.append({"_comment": stripped})
                continue
            img_id, quality, writer, x, y, w, h, pos_tag = parts[:8]
            word = " ".join(parts[8:])
            entries.append({
                "img_id":   img_id,
                "quality":  quality,
                "writer":   writer,
                "x": x, "y": y, "w": w, "h": h,
                "pos_tag":  pos_tag,
                "word":     word,
                "corrected": None,   # filled in by user
            })
    return entries


def save_annotations(entries: list[dict], filepath: str):
    with open(filepath, "w", encoding="utf-8") as fh:
        for e in entries:
            if "_comment" in e:
                fh.write(e["_comment"] + "\n")
                continue
            word = e["corrected"] if e["corrected"] is not None else e["word"]
            fh.write(
                f"{e['img_id']} {e['quality']} {e['writer']} "
                f"{e['x']} {e['y']} {e['w']} {e['h']} "
                f"{e['pos_tag']} {word}\n"
            )


def load_progress(progress_file: str, entries: list[dict]):
    """Re-apply saved corrections from a previous session."""
    if not os.path.isfile(progress_file):
        return
    saved = {}
    with open(progress_file, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) == 2:
                saved[parts[0]] = parts[1]
    for e in entries:
        if "_comment" in e:
            continue
        if e["img_id"] in saved:
            e["corrected"] = saved[e["img_id"]]


def save_progress(progress_file: str, entries: list[dict]):
    with open(progress_file, "w", encoding="utf-8") as fh:
        fh.write("# img_id  corrected_word\n")
        for e in entries:
            if "_comment" in e:
                continue
            if e["corrected"] is not None:
                fh.write(f"{e['img_id']} {e['corrected']}\n")


def find_image(img_id: str, images_dir: str) -> str | None:
    if not os.path.isdir(images_dir):
        return None
    for fname in os.listdir(images_dir):
        name = os.path.splitext(fname)[0]
        if name == img_id or name.startswith(img_id + "__"):
            return os.path.join(images_dir, fname)
    return None


CANVAS_W, CANVAS_H = 560, 180
SCALE_MAX = 10.0
PAD = 6
BG_DONE = "#e8f5e9"
BG_PENDING = "#fff9c4"
BG_MISSING = "#ffebee"


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class RectifierApp(tk.Tk):
    def __init__(
        self,
        entries:       list[dict],
        orig_dir:      str,
        pert_dir:      str,
        output_file:   str,
        progress_file: str,
    ):
        super().__init__()
        self.title("Annotation Rectifier  –  Perturbed Images")
        self.resizable(True, True)

        self.entries       = entries
        self.orig_dir      = orig_dir
        self.pert_dir      = pert_dir
        self.output_file   = output_file
        self.progress_file = progress_file

        # Only actual image entries (no comment lines)
        self.img_entries = [e for e in entries if "_comment" not in e]
        self.current_idx = 0

        self._pil_cache: dict[str, Image.Image] = {}

        self._build_ui()
        self._update_listbox_colors()
        self._load_entry(0)

        # Keyboard shortcuts
        # Return / Enter confirm from anywhere, including the entry field
        self.bind("<Return>",    self._on_confirm)
        self.bind("<KP_Enter>",  self._on_confirm)
        # Arrow keys navigate only when the text entry is NOT focused
        self.bind("<Left>",  lambda e: self._prev() if self.focus_get() is not self.entry_word else None)
        self.bind("<Right>", lambda e: self._next() if self.focus_get() is not self.entry_word else None)
        self.bind("<Control-s>", lambda _: self._export())

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self):
        # ---- Left: list -----------------------------------------------
        left = tk.Frame(self, width=250, bd=1, relief=tk.SUNKEN)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=PAD, pady=PAD)
        left.pack_propagate(False)

        tk.Label(left, text="Images", font=("Arial", 9, "bold")).pack(pady=(4, 0))

        progress_lbl_frame = tk.Frame(left)
        progress_lbl_frame.pack(fill=tk.X, padx=4)
        self.lbl_progress = tk.Label(progress_lbl_frame, text="", font=("Arial", 8), anchor="w")
        self.lbl_progress.pack(fill=tk.X)

        sb = tk.Scrollbar(left, orient=tk.VERTICAL)
        self.listbox = tk.Listbox(
            left, selectmode=tk.SINGLE, width=32,
            yscrollcommand=sb.set, font=("Courier", 8),
            activestyle="dotbox"
        )
        sb.config(command=self.listbox.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox.pack(fill=tk.BOTH, expand=True)

        for e in self.img_entries:
            self.listbox.insert(tk.END, f"{e['img_id']}  [{e['word']}]")
        self.listbox.bind("<<ListboxSelect>>", self._on_list_select)

        # ---- Right panel ----------------------------------------------
        right = tk.Frame(self)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=PAD, pady=PAD)

        # Info bar
        self.lbl_info = tk.Label(
            right, text="", anchor="w", font=("Arial", 9),
            bg="#f5f5f5", relief=tk.SUNKEN, padx=4
        )
        self.lbl_info.pack(fill=tk.X, pady=(0, 4))

        # Image pair
        img_frame = tk.Frame(right)
        img_frame.pack(fill=tk.BOTH, expand=True)
        img_frame.columnconfigure(0, weight=1)
        img_frame.columnconfigure(1, weight=1)
        img_frame.rowconfigure(1, weight=1)

        tk.Label(img_frame, text="Original", font=("Arial", 9, "bold"),
                 fg="#555").grid(row=0, column=0, padx=12, sticky="w")
        tk.Label(img_frame, text="Perturbed  (halves swapped)",
                 font=("Arial", 9, "bold"), fg="#1565c0").grid(
                     row=0, column=1, padx=12, sticky="w")

        self.canvas_orig = tk.Canvas(img_frame, bg="#d8d8d8",
                                     width=CANVAS_W, height=CANVAS_H)
        self.canvas_orig.grid(row=1, column=0, padx=8, pady=4, sticky="nsew")

        self.canvas_pert = tk.Canvas(img_frame, bg="#d0e4f7",
                                     width=CANVAS_W, height=CANVAS_H)
        self.canvas_pert.grid(row=1, column=1, padx=8, pady=4, sticky="nsew")

        # Original word (read-only reference)
        ref_frame = tk.Frame(right)
        ref_frame.pack(fill=tk.X, pady=(6, 0))
        tk.Label(ref_frame, text="Original word:", font=("Arial", 9),
                 fg="#777").pack(side=tk.LEFT)
        self.lbl_orig_word = tk.Label(
            ref_frame, text="", font=("Courier", 13, "bold"), fg="#888"
        )
        self.lbl_orig_word.pack(side=tk.LEFT, padx=8)

        # Correction entry
        edit_frame = tk.Frame(right, bg="#fffde7", bd=1, relief=tk.SOLID)
        edit_frame.pack(fill=tk.X, pady=4, ipady=6, ipadx=6)

        tk.Label(edit_frame, text="Corrected transcription:",
                 font=("Arial", 10, "bold"), bg="#fffde7").pack(side=tk.LEFT, padx=6)

        self.entry_var = tk.StringVar()
        self.entry_word = tk.Entry(
            edit_frame, textvariable=self.entry_var,
            font=("Courier", 15, "bold"), width=28,
            relief=tk.SOLID, bd=2
        )
        self.entry_word.pack(side=tk.LEFT, padx=6)

        tk.Button(
            edit_frame, text="Confirm  [Enter]",
            bg="#1565c0", fg="white", font=("Arial", 9, "bold"),
            command=self._on_confirm
        ).pack(side=tk.LEFT, padx=6)

        tk.Button(
            edit_frame, text="Keep original",
            font=("Arial", 9), command=self._keep_original
        ).pack(side=tk.LEFT, padx=4)

        # Navigation
        nav_frame = tk.Frame(right)
        nav_frame.pack(fill=tk.X, pady=4)

        tk.Button(nav_frame, text="<< Prev  [<-]", width=14,
                  command=self._prev).pack(side=tk.LEFT, padx=3)
        tk.Button(nav_frame, text="Next >>  [->]", width=14,
                  command=self._next).pack(side=tk.LEFT, padx=3)

        tk.Button(
            nav_frame, text="Jump to first pending",
            command=self._jump_to_first_pending
        ).pack(side=tk.LEFT, padx=8)

        tk.Button(
            nav_frame, text="Export final annotations  [Ctrl+S]",
            bg="#1b5e20", fg="white", font=("Arial", 9, "bold"),
            command=self._export
        ).pack(side=tk.RIGHT, padx=6)

        # Status bar
        self.lbl_status = tk.Label(
            right, text="Type the corrected word and press Enter (or use Keep original).",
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
        if self.current_idx < len(self.img_entries) - 1:
            self._load_entry(self.current_idx + 1)

    def _jump_to_first_pending(self):
        for i, e in enumerate(self.img_entries):
            if e["corrected"] is None:
                self._load_entry(i)
                return
        messagebox.showinfo("All done", "All annotations have been corrected.")

    def _load_entry(self, idx: int):
        self.current_idx = idx
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(idx)
        self.listbox.see(idx)

        entry = self.img_entries[idx]
        img_id = entry["img_id"]

        # Info bar
        done_count = sum(1 for e in self.img_entries if e["corrected"] is not None)
        total = len(self.img_entries)
        status_tag = (
            f"  [corrected: '{entry['corrected']}']" if entry["corrected"] is not None
            else "  [PENDING]"
        )
        self.lbl_info.config(
            text=(
                f"[{idx+1}/{total}]   {img_id}   |   pos: {entry['pos_tag']}"
                + status_tag
            ),
            fg="#2e7d32" if entry["corrected"] is not None else "#b71c1c",
        )
        self.lbl_progress.config(
            text=f"Done: {done_count} / {total}  ({100*done_count//total}%)"
        )

        # Pre-fill the entry with the current best value
        current_word = entry["corrected"] if entry["corrected"] is not None else entry["word"]
        self.lbl_orig_word.config(text=entry["word"])
        self.entry_var.set(current_word)
        self.entry_word.selection_range(0, tk.END)
        self.entry_word.focus_set()

        # Images
        self._show_image(img_id, self.orig_dir, self.canvas_orig)
        self._show_image(img_id, self.pert_dir, self.canvas_pert)

    # ------------------------------------------------------------------
    # Confirm / keep
    # ------------------------------------------------------------------

    def _on_confirm(self, _event=None):
        entry = self.img_entries[self.current_idx]
        new_word = self.entry_var.get().strip()
        if not new_word:
            messagebox.showwarning("Empty", "Transcription cannot be empty.")
            return
        entry["corrected"] = new_word
        self._persist()
        self._update_listbox_colors()
        self.lbl_status.config(
            text=f"Saved: {entry['img_id']}  ->  '{new_word}'"
        )
        self._next()

    def _keep_original(self):
        entry = self.img_entries[self.current_idx]
        entry["corrected"] = entry["word"]
        self._persist()
        self._update_listbox_colors()
        self.lbl_status.config(
            text=f"Kept original: {entry['img_id']}  ->  '{entry['word']}'"
        )
        self._next()

    # ------------------------------------------------------------------
    # Listbox colour coding
    # ------------------------------------------------------------------

    def _update_listbox_colors(self):
        for i, e in enumerate(self.img_entries):
            if e["corrected"] is not None:
                self.listbox.itemconfig(i, bg=BG_DONE, fg="#1b5e20")
            else:
                self.listbox.itemconfig(i, bg=BG_PENDING, fg="#5d4037")

    # ------------------------------------------------------------------
    # Image rendering
    # ------------------------------------------------------------------

    def _show_image(self, img_id: str, images_dir: str, canvas: tk.Canvas):
        cache_key = f"{images_dir}::{img_id}"
        if cache_key not in self._pil_cache:
            path = find_image(img_id, images_dir)
            if path is None:
                canvas.delete("all")
                canvas.create_text(
                    CANVAS_W // 2, CANVAS_H // 2,
                    text="(image not found)", fill="red", font=("Arial", 10)
                )
                return
            self._pil_cache[cache_key] = Image.open(path).convert("RGB")

        pil_img = self._pil_cache[cache_key]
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
        canvas._photo_ref = photo

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _persist(self):
        """Auto-save progress file after every edit."""
        save_progress(self.progress_file, self.entries)

    def _export(self):
        pending = [e for e in self.img_entries if e["corrected"] is None]
        if pending:
            answer = messagebox.askyesno(
                "Pending annotations",
                f"{len(pending)} annotation(s) not yet corrected.\n"
                "They will be exported with their original word text.\n\n"
                "Export anyway?"
            )
            if not answer:
                return

        save_annotations(self.entries, self.output_file)
        save_progress(self.progress_file, self.entries)

        done = len(self.img_entries) - len(pending)
        messagebox.showinfo(
            "Exported",
            f"Rectified annotations saved to:\n{self.output_file}\n\n"
            f"Corrected: {done} / {len(self.img_entries)}\n"
            f"Still original: {len(pending)}"
        )
        self.lbl_status.config(text=f"Exported -> {self.output_file}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Manual annotation rectifier for perturbed word images"
    )
    parser.add_argument(
        "--orig-images", default="images",
        help="Folder with original word images (default: images/)"
    )
    parser.add_argument(
        "--pert-images", default="output_perturbed/images",
        help="Folder with perturbed word images (default: output_perturbed/images/)"
    )
    parser.add_argument(
        "--annotations", default="output_perturbed/perturbed_annotations.txt",
        help="Perturbed annotation file to rectify"
    )
    parser.add_argument(
        "--output", default="output_perturbed/rectified_annotations.txt",
        help="Where to write the final rectified annotations"
    )
    args = parser.parse_args()

    if not os.path.isfile(args.annotations):
        sys.exit(f"ERROR: annotation file not found: {args.annotations}")

    entries = load_annotations(args.annotations)
    img_entries = [e for e in entries if "_comment" not in e]
    if not img_entries:
        sys.exit("ERROR: no image annotations found in file.")

    # Auto-resume: progress file lives next to the output file
    progress_file = os.path.splitext(args.output)[0] + "_progress.txt"
    load_progress(progress_file, entries)

    resumed = sum(1 for e in img_entries if e["corrected"] is not None)
    print(f"Loaded {len(img_entries)} annotations.")
    if resumed:
        print(f"Resumed {resumed} previously saved corrections.")
    print(f"Original images : {args.orig_images}")
    print(f"Perturbed images: {args.pert_images}")
    print(f"Output file     : {args.output}")

    app = RectifierApp(
        entries       = entries,
        orig_dir      = args.orig_images,
        pert_dir      = args.pert_images,
        output_file   = args.output,
        progress_file = progress_file,
    )
    app.mainloop()


if __name__ == "__main__":
    main()
