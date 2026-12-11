"""Stage tracked browser assets from showcase/ into a fresh Pages directory."""

from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
ASSETS = (
    "app.js",
    "archive-data.js",
    "archive.js",
    "basketball-outcome.html",
    "brand/brand.css",
    "brand/court.svg",
    "brand/fonts/OFL.txt",
    "brand/fonts/big-shoulders-display-subset.woff",
    "brand/guidelines.css",
    "brand/index.html",
    "brand/logo-lockup.svg",
    "brand/logo.svg",
    "data.js",
    "field-data.js",
    "field.js",
    "index.html",
    "live-data.js",
    "live.css",
    "live.js",
    "scouting-motion.css",
    "scouting-motion.js",
    "scouting-story-data.js",
    "scouting-story.css",
    "scouting-story.html",
    "scouting-story.js",
    "season-results-data.js",
    "season-results.js",
    "styles.css",
    "workbench.html",
)


def main() -> None:
    raw = subprocess.check_output(["git", "ls-files", "-z", "--", "showcase/"], cwd=ROOT)
    tracked = set(raw.decode("utf-8").split("\0"))
    assets = [Path("showcase") / name for name in ASSETS]
    if any(path.as_posix() not in tracked for path in assets):
        raise SystemExit("Expected every Pages asset to be tracked")

    destination = ROOT / "build" / "ci-pages"
    destination.mkdir(parents=True)
    for asset in assets:
        source = ROOT / asset
        if source.resolve() != source or not source.is_file():
            raise SystemExit(f"Expected a regular showcase asset: {asset}")
        target = destination / asset.relative_to("showcase")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    print(f"Staged {len(assets)} showcase assets in {destination.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
