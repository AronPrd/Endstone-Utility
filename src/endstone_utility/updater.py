import glob
import json
import os
import urllib.request

import endstone_utility

REPO = "ObiDev-Studios/Endstone-Utility"
WHEEL_PREFIX = "endstone_utility-"
PLUGINS_DIR = os.path.join(os.getcwd(), "plugins")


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


def run_auto_update():
    try:
        release = _latest_release()
        tag = str(release.get("tag_name", "")).lstrip("v")
        if tag == endstone_utility.__version__:
            print("[Utility] Deja a jour (v" + endstone_utility.__version__ + ")", flush=True)
            return

        asset = next(
            (item for item in release.get("assets", []) if item["name"].endswith(".whl")),
            None,
        )
        if asset is None:
            print("[Utility] Aucun .whl dans la derniere release", flush=True)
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

        print(
            "[Utility] Mise a jour telechargee : " + asset["name"]
            + " (redemarre le serveur pour l'appliquer)",
            flush=True,
        )
    except Exception as error:
        print("[Utility] Mise a jour ignoree : " + str(error), flush=True)
