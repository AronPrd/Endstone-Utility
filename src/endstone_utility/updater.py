import glob
import json
import os
import shutil
import sys
import urllib.request

import endstone_utility

REPO = "AronPrd/Endstone-Utility"
WHEEL_PREFIX = "endstone_utility-"
PLUGINS_DIR = os.path.join(os.getcwd(), "plugins")
PURPLE = "\033[35m"
RESET = "\033[0m"


def _version_tuple(version):
    parts = []
    for chunk in str(version).lstrip("v").split("."):
        digits = ""
        for char in chunk:
            if char.isdigit():
                digits += char
            else:
                break
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _latest_release():
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/releases/latest",
        headers={
            "User-Agent": "endstone-auto-update",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def _site_packages():
    version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    return os.path.join(PLUGINS_DIR, ".local", "lib", version, "site-packages")


def _cleanup_old_install():
    site_packages = _site_packages()
    if os.path.basename(site_packages) != "site-packages":
        return
    if not os.path.isdir(site_packages):
        return

    package = os.path.join(site_packages, "endstone_utility")
    if os.path.isdir(package):
        shutil.rmtree(package, ignore_errors=True)

    for pattern in ("endstone_utility-*.dist-info", "endstone_utility-*.egg-info"):
        for path in glob.glob(os.path.join(site_packages, pattern)):
            shutil.rmtree(path, ignore_errors=True)


def run_auto_update():
    try:
        release = _latest_release()
        tag = str(release.get("tag_name", "")).lstrip("v")
        current = endstone_utility.__version__
        if _version_tuple(tag) <= _version_tuple(current):
            print(PURPLE + "[Utility] Deja a jour (v" + current + ")" + RESET, flush=True)
            return

        asset = next(
            (item for item in release.get("assets", []) if item["name"].endswith(".whl")),
            None,
        )
        if asset is None:
            print(PURPLE + "[Utility] Aucun .whl dans la derniere release" + RESET, flush=True)
            return

        os.makedirs(PLUGINS_DIR, exist_ok=True)
        target = os.path.join(PLUGINS_DIR, asset["name"])
        temp = target + ".download"

        with urllib.request.urlopen(asset["browser_download_url"], timeout=60) as response:
            data = response.read()
        with open(temp, "wb") as handle:
            handle.write(data)

        for old in glob.glob(os.path.join(PLUGINS_DIR, WHEEL_PREFIX + "*.whl")):
            if os.path.abspath(old) != os.path.abspath(target):
                os.remove(old)
        os.replace(temp, target)

        _cleanup_old_install()

        print(
            PURPLE + "[Utility] Mise a jour telechargee : " + asset["name"]
            + " (redemarre le serveur une fois)" + RESET,
            flush=True,
        )
    except Exception as error:
        print(PURPLE + "[Utility] Mise a jour ignoree : " + str(error) + RESET, flush=True)
