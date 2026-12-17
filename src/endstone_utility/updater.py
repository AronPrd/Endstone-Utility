import glob
import json
import os
import shutil
import sys
import threading
import time
import urllib.request

import endstone_utility

REPO = "ObiDev-Studios/Endstone-Utility"
WHEEL_PREFIX = "endstone_utility-"
PLUGINS_DIR = os.path.join(os.getcwd(), "plugins")
PURPLE = "\033[35m"
RESET = "\033[0m"
CHECK_INTERVAL = 300
_BACKGROUND_STARTED = False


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
        if tag == endstone_utility.__version__:
            print(PURPLE + "[Utility] Deja a jour (v" + endstone_utility.__version__ + ")" + RESET, flush=True)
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


def start_background_updater():
    global _BACKGROUND_STARTED
    if _BACKGROUND_STARTED:
        return
    _BACKGROUND_STARTED = True

    def loop():
        while True:
            time.sleep(CHECK_INTERVAL)
            run_auto_update()

    threading.Thread(target=loop, daemon=True, name="utility-updater").start()
