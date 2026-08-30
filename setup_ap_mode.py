#!/usr/bin/env python3
"""将 MaixCAM2 持久切换到 AP(热点) 模式。

使用: 修改下方 AP_SSID / AP_PASSWORD / AP_CHANNEL，把本文件拷到 MaixCAM2 后执行:
    python3 setup_ap_mode.py

整体流程: 校验参数 -> 修补出厂 wifi.sh -> 写入 hostapd/udhcpd 配置 -> 置 AP 启动标记
          -> systemd daemon-reload -> 用 systemd-run 在独立一次性服务里真正执行 AP 切换。
脚本自包含，仅依赖 MaixCAM2 出厂镜像已有的 Python 标准库与系统工具。
"""

from __future__ import annotations

import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
from typing import Iterable


# ----- AP settings: edit these values if needed -----
AP_SSID = "MaixCAM2"
AP_PASSWORD = "12345678"
AP_CHANNEL = 6
AP_IPV4_PREFIX = "10.88.0"
# ---------------------------------------------------

WIFI_SCRIPT = Path("/opt/scripts/wifi.sh")
WIFI_SCRIPT_BACKUP = Path("/opt/scripts/wifi.sh.before-python-ap")
HOSTAPD_CONFIG = Path("/boot/hostapd.conf")
IPV4_PREFIX_FILE = Path("/boot/wifi.ipv4_prefix")
DHCP_CONFIG = Path("/etc/udhcpd.wlan0.conf")
STA_MARKER = Path("/boot/wifi.sta")
AP_MARKER = Path("/boot/wifi.ap")
MONITOR_MARKER = Path("/boot/wifi.mon")

SERVICE_CONDITION = "[Unit]\nConditionPathExists=/boot/wifi.sta\n"
CONDITION_FILES = (
    Path("/etc/systemd/system/udhcpc.service.d/wifi-mode.conf"),
    Path("/etc/systemd/system/wpa_supplicant.service.d/wifi-mode.conf"),
)

MODULES = (
    ("aic8800_fdrv", "/soc/ko/aic8800_fdrv.ko"),
    ("aic8800_bsp", "/soc/ko/aic8800_bsp.ko"),
)


class SetupError(RuntimeError):
    pass


def run(args: Iterable[str], *, check: bool = True) -> subprocess.CompletedProcess:
    command = list(args)
    print("+ " + " ".join(command), flush=True)
    return subprocess.run(command, check=check)


def require_root() -> None:
    if os.geteuid() != 0:
        raise SetupError("run this script as root")


def validate_settings() -> None:
    try:
        ssid_bytes = AP_SSID.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise SetupError("AP_SSID is not valid UTF-8") from exc
    if not 1 <= len(ssid_bytes) <= 32:
        raise SetupError("AP_SSID must be 1-32 bytes in UTF-8")
    if any(char in AP_SSID for char in ("\n", "\r", "\x00")):
        raise SetupError("AP_SSID must not contain a newline or NUL")
    if not 8 <= len(AP_PASSWORD) <= 63:
        raise SetupError("AP_PASSWORD must contain 8-63 ASCII characters")
    if not AP_PASSWORD.isascii() or any(not 32 <= ord(char) <= 126 for char in AP_PASSWORD):
        raise SetupError("AP_PASSWORD must use printable ASCII characters")
    if not 1 <= AP_CHANNEL <= 11:
        raise SetupError("AP_CHANNEL must be between 1 and 11")
    parts = AP_IPV4_PREFIX.split(".")
    if len(parts) != 3 or any(not part.isdigit() or not 0 <= int(part) <= 255 for part in parts):
        raise SetupError("AP_IPV4_PREFIX must contain three IPv4 octets, such as 10.88.0")


def atomic_write(path: Path, content: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def patch_factory_wifi_script() -> None:
    if not WIFI_SCRIPT.is_file():
        raise SetupError(f"factory Wi-Fi script not found: {WIFI_SCRIPT}")
    original = WIFI_SCRIPT.read_text(encoding="utf-8")
    if not WIFI_SCRIPT_BACKUP.exists():
        shutil.copy2(WIFI_SCRIPT, WIFI_SCRIPT_BACKUP)

    patched = original
    fixes = (
        ("ip add flush dev wlan0", "ip addr flush dev wlan0"),
        (
            "udhcpd -S /etc/udhcpd.wlan0.conf",
            "exec udhcpd -f -S /etc/udhcpd.wlan0.conf",
        ),
    )
    for old, new in fixes:
        if old in patched:
            patched = patched.replace(old, new, 1)
        elif new not in patched:
            raise SetupError(f"factory Wi-Fi script has an unknown layout; missing: {old}")

    if patched != original:
        mode = stat.S_IMODE(WIFI_SCRIPT.stat().st_mode)
        atomic_write(WIFI_SCRIPT, patched, mode)


def install_persistent_configs() -> None:
    # 生成 hostapd(热点) 与 udhcpd(DHCP) 配置，并原子写入 /boot、/etc 使其持久生效
    gateway = f"{AP_IPV4_PREFIX}.1"
    hostapd = "\n".join(
        (
            "interface=wlan0",
            "driver=nl80211",
            "ctrl_interface=/run/hostapd",
            f"ssid={AP_SSID}",
            "hw_mode=g",
            f"channel={AP_CHANNEL}",
            "ieee80211n=1",
            "wmm_enabled=1",
            "auth_algs=1",
            "wpa=2",
            "wpa_key_mgmt=WPA-PSK",
            "rsn_pairwise=CCMP",
            f"wpa_passphrase={AP_PASSWORD}",
            "",
        )
    )
    dhcp = "\n".join(
        (
            f"start {AP_IPV4_PREFIX}.10",
            f"end {AP_IPV4_PREFIX}.200",
            "interface wlan0",
            "option subnet 255.255.255.0",
            f"option router {gateway}",
            "option lease 86400",
            "lease_file /run/udhcpd.wlan0.leases",
            "pidfile /run/udhcpd.wlan0.pid",
            "",
        )
    )
    atomic_write(HOSTAPD_CONFIG, hostapd)
    atomic_write(IPV4_PREFIX_FILE, AP_IPV4_PREFIX + "\n")
    atomic_write(DHCP_CONFIG, dhcp)
    for condition_file in CONDITION_FILES:
        atomic_write(condition_file, SERVICE_CONDITION, 0o644)


def set_ap_boot_marker() -> None:
    # 通过 /boot 下的标记文件决定开机进入哪种 WIFI 模式，这里置成 AP
    STA_MARKER.unlink(missing_ok=True)
    MONITOR_MARKER.unlink(missing_ok=True)
    AP_MARKER.touch(exist_ok=True)
    os.sync()


def unload_driver_if_needed() -> None:
    run(("ip", "link", "set", "wlan0", "down"), check=False)
    for module_name, module_path in MODULES:
        if Path("/sys/module", module_name).exists():
            result = run(("rmmod", module_path), check=False)
            if result.returncode != 0:
                run(("rmmod", module_name), check=False)


def apply_ap_mode() -> None:
    # 实际切换: 先停掉 STA 相关服务，再启动 wifi.service 加载 AP 模式的驱动与配置
    run(("systemctl", "stop", "udhcpc.service"), check=False)
    run(("systemctl", "stop", "wpa_supplicant.service"), check=False)
    run(("systemctl", "stop", "wifi.service"), check=False)
    unload_driver_if_needed()
    run(("systemctl", "reset-failed", "wifi.service"), check=False)
    run(("systemctl", "start", "wifi.service"))


def schedule_apply() -> None:
    unit = f"maixcam-switch-ap-{secrets.token_hex(4)}"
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
        apply_ap_mode()
        return 0
    if len(sys.argv) != 1:
        raise SetupError("this script takes no arguments")

    # 1) 先校验参数，避免把非法值写入系统配置
    validate_settings()
    # 2) 修补出厂 wifi.sh（修正 `ip add flush` 拼写、让 udhcpd 前台运行）
    patch_factory_wifi_script()
    # 3) 生成并落盘 hostapd / udhcpd 配置，置 AP 启动标记
    install_persistent_configs()
    set_ap_boot_marker()
    run(("systemctl", "daemon-reload"))
    # 4) 关键: 调度一个独立一次性服务，在后台真正执行 AP 切换
    schedule_apply()
    print(f"AP mode is persistent: SSID={AP_SSID!r}, address={AP_IPV4_PREFIX}.1")
    print("The current STA connection will disconnect shortly.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (SetupError, OSError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
