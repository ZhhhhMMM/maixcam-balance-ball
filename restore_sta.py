#!/usr/bin/env python3
"""Persistently restore the MaixCAM2 factory STA mode.

Copy this one file to MaixCAM2 and run it without arguments:
    python3 restore_sta.py
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import subprocess
import sys
from typing import Iterable


STA_MARKER = Path("/boot/wifi.sta")
AP_MARKER = Path("/boot/wifi.ap")
MONITOR_MARKER = Path("/boot/wifi.mon")
MODULES = (
    ("aic8800_fdrv", "/soc/ko/aic8800_fdrv.ko"),
    ("aic8800_bsp", "/soc/ko/aic8800_bsp.ko"),
)


class RestoreError(RuntimeError):
    pass


def run(args: Iterable[str], *, check: bool = True) -> subprocess.CompletedProcess:
    command = list(args)
    print("+ " + " ".join(command), flush=True)
    return subprocess.run(command, check=check)


def require_root() -> None:
    if os.geteuid() != 0:
        raise RestoreError("run this script as root")


def set_sta_boot_marker() -> None:
    AP_MARKER.unlink(missing_ok=True)
    MONITOR_MARKER.unlink(missing_ok=True)
    STA_MARKER.touch(exist_ok=True)
    os.sync()


def unload_driver_if_needed() -> None:
    run(("ip", "link", "set", "wlan0", "down"), check=False)
    for module_name, module_path in MODULES:
        if Path("/sys/module", module_name).exists():
            result = run(("rmmod", module_path), check=False)
            if result.returncode != 0:
                run(("rmmod", module_name), check=False)


def apply_sta_mode() -> None:
    run(("systemctl", "stop", "udhcpc.service"), check=False)
    run(("systemctl", "stop", "wpa_supplicant.service"), check=False)
    run(("systemctl", "stop", "wifi.service"), check=False)
    unload_driver_if_needed()
    run(
        (
            "systemctl",
            "reset-failed",
            "wifi.service",
            "wpa_supplicant.service",
            "udhcpc.service",
        ),
        check=False,
    )
    run(("systemctl", "start", "wifi.service"))
    run(("systemctl", "start", "wpa_supplicant.service"), check=False)
    run(("systemctl", "restart", "udhcpc.service"))


def schedule_apply() -> None:
    unit = f"maixcam-switch-sta-{secrets.token_hex(4)}"
    run(
        (
            "systemd-run",
            "--quiet",
            "--collect",
            f"--unit={unit}",
            "--property=Type=exec",
            sys.executable,
            str(Path(__file__).resolve()),
            "--internal-apply",
        )
    )


def main() -> int:
    require_root()
    if sys.argv[1:] == ["--internal-apply"]:
        apply_sta_mode()
        return 0
    if len(sys.argv) != 1:
        raise RestoreError("this script takes no arguments")

    set_sta_boot_marker()
    schedule_apply()
    print("STA mode is persistent and will remain selected after reboot.")
    print("The current AP connection will disconnect shortly.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RestoreError, OSError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
