import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
fig, ax = plt.subplots(figsize=(13, 9.6), dpi=120); ax.set_xlim(0, 130); ax.set_ylim(-4, 96); ax.axis("off")
def box(x, y, w, h, title, lines=(), fc="#e8f0fe", ec="#3b6fd8", fs=10.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.5", fc=fc, ec=ec, lw=1.6))
    ax.text(x + 1.2, y + h - 1.6, title, fontsize=fs, weight="bold", va="top")
    for i, l in enumerate(lines):
        ax.text(x + 1.6, y + h - 5.2 - i * 2.9, l, fontsize=9, va="top", family="DejaVu Sans")
def arrow(a, b, txt="", c="#444"):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=16, lw=1.6, color=c))
    if txt: ax.text((a[0]+b[0])/2 + 0.8, (a[1]+b[1])/2, txt, fontsize=8.5, color=c, va="center")
ax.text(1, 94.5, "How it works", fontsize=15, weight="bold")
# flow row
box(1, 70, 26, 21, "1. You drop a file in", ["3D Prints Share (iCloud)", "any subfolder, e.g. Parts", ".stl  .3mf  .obj", "originals never changed"], "#fff4e0", "#d98b1b")
box(33, 70, 28, 21, "2. Watcher (background)", ["looks every 20 s", "waits until the file stops", "changing for 15 s (iCloud)", "asks iCloud to download", "cloud-only files"])
box(67, 70, 30, 21, "3. Fit to the 150 mm bed", ["fits as is", "else turn it on the bed", "else lay parts out again", "else shrink (70% min) and", "restore gaps / review list"])
box(103, 70, 26, 21, "4. Chamfer + save", ["0.5 mm on bed edges", "skips walls < 3 mm", "and holes < 2 mm", "writes a print-ready STL"])
arrow((27.5, 80), (32.5, 80)); arrow((61.5, 80), (66.5, 80)); arrow((97.5, 80), (102.5, 80))
box(67, 52, 30, 13, "Already done? Other version?", ["same fingerprint: skipped", "lid_v2 fits: v1 not resized"], "#eef7ee", "#3a9a4a")
arrow((82, 65), (82, 69.5))
box(103, 52, 26, 13, "5. Tell you", ["Mac notification", "review page, live at", "127.0.0.1:8765 (this Mac)"], "#fde8e8", "#c84040")
arrow((116, 69.5), (116, 65.5))
# storage
ax.text(1, 47.5, "Where things are stored", fontsize=15, weight="bold")
box(1, -3, 60, 48, "On this Mac only (not synced)", [
    "~/.3dprint-watcher/                                   about 375 MB",
    "    app/            the program's code              0.3 MB",
    "    venv/           its own Python + libraries     370 MB",
    "    3dprint-watcher   the command",
    "    config.toml     your settings (folder, bed, chamfer)",
    "    state.db        what it has done (by file fingerprint),",
    "                    your categories, groups and answers",
    "    watcher.log     its log",
    "",
    "/opt/homebrew/bin/3dprint-watcher   shortcut to the command",
    "~/Library/LaunchAgents/com.joshpenman.3dprint-watcher.plist",
    "    only if you choose 'start at login'",
    "",
    "Remove everything: 3dprint-watcher uninstall-agent,",
    "then delete ~/.3dprint-watcher and the shortcut.",
], "#f2f2f2", "#777")
box(66, -3, 63, 48, "In iCloud: 3D Prints Share (syncs to your phone)", [
    "3D Prints Share/",
    "    _3dprint-watcher/        one review page for the whole folder",
    "        review.html,  review.json,  img/ (before / after pictures)",
    "    Parts/",
    "        hinge_box.stl                  your original, untouched",
    "        Print-ready/                   made by the watcher",
    "            hinge_box_ready_scaled82.stl",
    "            long_rail_ready.stl",
    "    (every folder gets its own Print-ready/ beside its files)",
    "",
    "About 1 MB per 10 models. The watcher skips these folders",
    "and any *_ready file, so it never processes its own output.",
], "#fff4e0", "#d98b1b")
fig.savefig("docs/0_architecture.png", facecolor="white", bbox_inches="tight"); print("ok")
