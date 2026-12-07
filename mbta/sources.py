import csv
import io
import json
import os
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


LAMP = "https://performancedata.mbta.com/lamp/"
ARCGIS = "https://www.arcgis.com/sharing/rest/content/items/83b729560080401e903345f1058b5cc8"
SOURCES = {
    "alerts": LAMP + "tableau/alerts/LAMP_RT_ALERTS.parquet",
    "speed": ARCGIS + "/data",
    "speed_metadata": ARCGIS + "?f=json",
    "gtfs": "https://cdn.mbta.com/archive/archived_feeds.txt",
    "performance": LAMP + "subway-on-time-performance-v1/index.csv",
    "tracker": "https://raw.githubusercontent.com/transitmatters/shutdown-tracker/main/src/constants/shutdowns.json",
    "towns": (
        "https://services1.arcgis.com/hGdibHYSPO59RG1h/ArcGIS/rest/services/"
        "Massachusetts_Municipalities_Hosted/FeatureServer/0/query?"
        "geometry=-71.38,42.15,-70.88,42.52&geometryType=esriGeometryEnvelope"
        "&inSR=4326&where=1%3D1&outFields=TOWN&outSR=4326&maxAllowableOffset=0.00012&f=geojson"
    ),
    "neighborhoods": (
        "https://gis.bostonplans.org/hosting/rest/services/Hosted/"
        "Boston_Neighborhood_Boundaries/FeatureServer/5/query?"
        "where=1%3D1&outFields=name&outSR=4326&maxAllowableOffset=0.00008&f=geojson"
    ),
}


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{uuid.uuid4().hex}.part")
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_json(path):
    with path.open(encoding="utf-8-sig") as handle:
        return json.load(handle)


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def zip_rows(archive, member):
    with io.TextIOWrapper(archive.open(member), encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def validate_payload(path, name):
    if name.endswith((".parquet", ".zip", ".download")):
        with path.open("rb") as handle:
            magic = handle.read(4)
        if name.endswith(".parquet") and magic != b"PAR1":
            raise ValueError(f"{name}: expected Parquet")
        if name.endswith(".zip") and not zipfile.is_zipfile(path):
            raise ValueError(f"{name}: expected ZIP")
        if name.endswith(".download") and magic[:2] == b"PK" and not zipfile.is_zipfile(path):
            raise ValueError(f"{name}: invalid ZIP")
    elif name.endswith((".json", ".geojson")):
        payload = read_json(path)
        if isinstance(payload, dict) and payload.get("error"):
            raise ValueError(f"{name}: {payload['error']}")
    elif name.endswith(".csv") and not next(csv_rows(path), None):
        raise ValueError(f"{name}: empty index")


class Cache:
    def __init__(self, directory, offline=False):
        self.directory = Path(directory)
        self.offline = offline

    def get(self, name, url, version=None, size=None, immutable=False):
        path = self.directory / name
        metadata = path.with_name(path.name + ".version.json")
        previous = read_json(metadata) if metadata.exists() else {}
        if self.offline:
            if path.is_file():
                return path
            raise FileNotFoundError(f"Missing offline source: {path}")
        same_url = previous.get("url") == url
        if path.is_file() and same_url and (size is None or path.stat().st_size == size):
            if immutable or (version is not None and previous.get("version") == version):
                return path
        headers = {"User-Agent": "MBTA-Shutdown-Analysis/1.0", "Accept-Encoding": "identity"}
        if version is None and path.exists() and same_url:
            if previous.get("etag"):
                headers["If-None-Match"] = previous["etag"]
            elif previous.get("last_modified"):
                headers["If-Modified-Since"] = previous["last_modified"]
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + f".{uuid.uuid4().hex}.part")
        for attempt in range(3):
            try:
                with urlopen(Request(url, headers=headers), timeout=60) as response:
                    with temporary.open("wb") as output:
                        shutil.copyfileobj(response, output, 1024 * 1024)
                    expected = size or response.headers.get("Content-Length")
                    if expected and temporary.stat().st_size != int(expected):
                        raise OSError(f"{name}: incomplete download")
                    validate_payload(temporary, name)
                    os.replace(temporary, path)
                    atomic_json(metadata, {
                        "url": url, "version": version, "etag": response.headers.get("ETag"),
                        "last_modified": response.headers.get("Last-Modified"),
                    })
                return path
            except HTTPError as error:
                if error.code == 304 and path.is_file():
                    return path
                if error.code not in {408, 429, 500, 502, 503, 504} or attempt == 2:
                    raise
            except (URLError, TimeoutError, OSError):
                if attempt == 2:
                    raise
            finally:
                temporary.unlink(missing_ok=True)
            time.sleep(2 ** attempt)
        raise RuntimeError(f"Could not fetch {url}")

    def source(self, name, filename, **options):
        return self.get(filename, SOURCES[name], **options)
