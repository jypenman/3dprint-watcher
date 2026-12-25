# 3dprint-watcher

A terminal tool for the Mac that watches the 3D Prints folder and, for every new model file:

1. **Adds a 0.5 mm x 45° chamfer** to edges that touch the bed (outer edges and holes 2 mm or bigger).
   Walls or pegs narrower than 3 mm, and holes under 2 mm, keep a sharp edge, **unless they're mated**:
   a pin in its hole or a tab in its slot (within 1 mm of its partner at the bed) is always chamfered, however small.
   On a very thin mated part the chamfer is made smaller so a 0.4 mm line still touches the bed.
2. **Fits it to the Adventurer 3** (150 x 150 x 150 mm, 5 mm margin), safest step first:
   - fits as is
   - turns it on the bed (a long part can fit diagonally)
   - lays separate parts out again at full size, on more than one plate if needed
     (parts that interlock or sit within 1 mm of each other stay together)
   - shrinks it, then restores the clearances (gaps up to 1 mm, like hinge and pin gaps) to their
     original width, down to 70% at most
   - smaller than 70% would be needed: no copy, flagged for redesign
3. **Skips resizing** when another version of the same model in the same folder fits
   (`lid_v1` / `lid_v2`, `lid final`, `lid (1)`, `lid 2026-12-20` all count as one model; `panel_1` / `panel_2` don't).
4. **Notifies you** (macOS notification) and keeps a **review page** at http://127.0.0.1:8765/ while it runs:
   - three tabs: too big (needs your look), another version fits, handled automatically
   - files with similar names ("lid_v1", "lid v2 (1)") sit in a group that opens and closes
   - give any model a **category**, or put models in **groups of your own** (tick several, then "Apply to selected")
   - mark each too-big model "shrunk copy is fine", "needs a redesign" or "ignore", with a note
   - "Copy my answers for Claude" puts your choices on the clipboard to paste to Claude
   Your choices are saved in the watcher's database on your Mac. A read-only copy, `_3dprint-watcher/review.html`,
   sits in the watched folder so you can look from your phone (choices made there stay in that browser).
5. **Remembers what it has done** in a database (`~/.3dprint-watcher/state.db`), by a fingerprint of each file's
   contents (SHA-256). Rename a file, move it to another folder or copy it, and it isn't processed again; your
   categories and groups follow it. Change the file's contents and it is processed again.

Originals are never changed. Print-ready copies go in a `Print-ready` subfolder beside each original
(`name_ready.stl`, `name_ready_scaled82.stl`, `name_ready_plate2.stl`). The review page is
`3D Prints Share/_3dprint-watcher/review.html`. Reads STL, 3MF (including Bambu Studio files) and OBJ; writes STL.

![architecture](docs/0_architecture.png)

| | |
|---|---|
| ![chamfer](docs/1_chamfer_before_after.png) | ![resize](docs/2_resize_before_after.png) |
| ![rotated](docs/3_rotated.png) | ![repacked](docs/4_repacked.png) |
| ![mated](docs/5_mated_chamfer.png) | |

## Safety limits on your Mac
Each model is handled in its own worker process with a **3000 MB memory cap** and a **10 minute time limit**
(`max_memory_mb`, `max_seconds`). The cap is checked ten times a second using the same "Memory" figure Activity
Monitor shows; on Linux the kernel also enforces it. macOS has no per-process memory limit, so there the watchdog is
what stops it. A model that hits either limit is stopped, put on the review list as "too detailed", and not retried
unless you run `3dprint-watcher process --force FILE`. Only one job runs at a time (watcher, scan, process or probe; a
lock file makes a second one stop with a message), and it handles one model at a time. Existing files are worked through 8 per pass
(`batch_limit`), so the Mac stays usable. `3dprint-watcher probe` tries files in a capped worker and reports memory and
time without writing anything beside them.

## What it can't do safely (so it tells you instead)
- **Holes for hardware shrink** when a model is shrunk (a 3.2 mm screw hole becomes 2.6 mm). It lists the round holes it found.
- **Mating parts in separate files** (a box in one file, its lid in another) are shrunk separately. Each is
  shrunk to fit its own size, so they may no longer match. The review page is where you catch that.
- **It never changes print orientation** (laying a part on its side). It tells you when that would make it fit full size.
- Gap restoring moves every surface inward by at most 0.1 mm, so walls get up to 0.2 mm thinner on a shrunk part.
- A model whose bottom isn't flat on the bed gets no chamfer; one that isn't a closed solid gets none on the broken pieces.
- It makes STL only. The .gx file still comes from FlashPrint (or the 3MF translator once that's done).

## Where the libraries come from
All from **PyPI** (pypi.org, the official Python package index), downloaded once by `pip` during install into
`~/.3dprint-watcher/venv`. Nothing is downloaded after that, and the watcher itself makes no internet connections.

| Library | What it does here | Made by | Licence |
|---|---|---|---|
| numpy | number crunching | NumPy project | BSD |
| scipy | convex hulls for the fit check | SciPy project | BSD |
| trimesh | reading STL / 3MF / OBJ, slicing, ray tests | Michael Dawson-Haggerty and contributors | MIT |
| manifold3d | solid booleans for the chamfer cut | Manifold project (Emmett Lalish and contributors) | Apache 2.0 |
| shapely | 2D outline shrinking for the chamfer | Shapely project | BSD |
| rtree | fast lookups for the clearance finder | Rtree project | MIT |
| networkx | splitting a file into separate parts | NetworkX project | BSD |
| lxml | reading 3MF (it's zipped XML) | lxml project | BSD |
| charset_normalizer | reading text (ASCII) STL files | Ahmed Tahri and contributors | MIT |
| matplotlib | before / after pictures | Matplotlib project | Matplotlib (BSD-style) |
| fast_simplification | lighter meshes for pictures | PyVista project | MIT |
| tomli | reading the settings file (only on Python older than 3.11) | Taneli Hukkinen | MIT |

## Install (on the Mac)
```
cd /path/to/3dprint-watcher
./install.sh                  # own Python environment in ~/.3dprint-watcher, runs a self-test
3dprint-watcher scan --dry-run  # what it would do with files already in the folder
3dprint-watcher run             # watch in a Terminal window (new files only)
3dprint-watcher install-agent   # or start it at every login
```
Other commands: `3dprint-watcher process FILE... [--force]`, `3dprint-watcher serve`, `3dprint-watcher scan`, `3dprint-watcher review`, `3dprint-watcher status`,
`3dprint-watcher uninstall-agent`. Settings: `~/.3dprint-watcher/config.toml` (see `config.example.toml`).
Optional: `brew install terminal-notifier` so clicking a notification opens the review page; `reminders = true`
in the config to also add a Reminders item for each model to review.

On first start it notes the files already in the folder and only processes new or changed ones.
It waits until a file has stopped changing for 15 seconds (iCloud downloads), and asks iCloud to download
files that are still cloud-only.

If the login agent can't read the iCloud folder ("Operation not permitted" in `~/.3dprint-watcher/watcher.log`),
give `~/.3dprint-watcher/venv/bin/python3` Full Disk Access in System Settings > Privacy & Security, or run it in Terminal.

## Files
`tests/make_architecture.py` the diagram, `print_watcher/` source (Python names can't start with a digit, so the code package keeps the name print_watcher) (`chamfer.py`, `fit.py`, `gaps.py`, `versions.py`, `processor.py`, `watcher.py`, `report.py`),
`tests/run_tests.py` self-test, `tests/make_samples.py` sample models, `docs/` pictures and a sample review page.
