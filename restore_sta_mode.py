#!/usr/bin/env python3
"""将 MaixCAM2 持久恢复到出厂 STA(站点) 模式。

把本文件拷到 MaixCAM2 后以 root 运行（不带参数）:
    sudo python3 restore_sta_mode.py

整体流程: 置 STA 启动标记 -> 用 systemd-run 调度一次独立服务，后台停止 AP/卸载驱动、
          重启 wifi/wpa_supplicant/udhcpc 以回到 STA。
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
    # 切换 /boot 下标记，让开机进入 STA 模式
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
    # 实际切换: 停止 AP 相关服务并卸载网卡驱动，再依次启动 wifi/wpa/udhcpc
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

    # 1) 置 STA 启动标记（开机后持久保持 STA）
    set_sta_boot_marker()
    # 2) 关键: 调度独立一次性服务，在后台真正执行 STA 切换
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
