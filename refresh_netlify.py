"""Rebuild the MBTA dataset for a site that uses manual Netlify deploys."""

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import Request, urlopen


def snapshot_content(snapshot):
    required = {"from", "to", "segments", "events", "sources"}
    if not isinstance(snapshot, dict) or not required.issubset(snapshot):
        raise ValueError("Expected an MBTA Shutdown Atlas dataset.")
    return {key: value for key, value in snapshot.items() if key != "updated"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", help="Name before .netlify.app, without the URL")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", args.site):
        parser.error("Use only the site name before .netlify.app.")

    project = Path(__file__).resolve().parent
    if not (project / "web" / "index.html").is_file():
        parser.error("Save this script next to the MBTA project's README.md.")

    netlify = shutil.which("netlify.cmd") or shutil.which("netlify")
    if netlify is None:
        parser.error("Install the Netlify CLI, then run netlify.cmd login.")

    from mbta.alerts import EASTERN

    request = Request(
        f"https://{args.site}.netlify.app/data/dataset.json",
        headers={"Cache-Control": "no-cache"},
    )
    try:
        with urlopen(request, timeout=60) as response:
            published = snapshot_content(json.load(response))
    except (URLError, ValueError) as error:
        parser.exit(1, f"Can't read the live snapshot. Check the site name and make sure "
                       f"the production site is public. {error}\n")

    with TemporaryDirectory(prefix="mbta-netlify-") as temporary:
        site = Path(temporary) / "web"
        shutil.copytree(
            project / "web", site,
            ignore=shutil.ignore_patterns("data", ".build-*", ".previous-*"),
        )
        today = datetime.now(EASTERN).date().isoformat()
        subprocess.run([
            sys.executable, "-m", "mbta", "--from", "2023-01-01",
            "--to", today, "--output", str(site / "data"),
        ], cwd=project, check=True)

        with (site / "data" / "dataset.json").open(encoding="utf-8") as output:
            candidate = snapshot_content(json.load(output))
        if candidate == published:
            print("No changes to publish.")
            return

        subprocess.run([
            netlify, "deploy", "--prod", "--no-build",
            "--site", args.site, "--dir", str(site),
        ], cwd=project, check=True)


if __name__ == "__main__":
    main()
