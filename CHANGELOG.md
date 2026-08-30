# 更新记录 · Changelog

> 本文件记录 `maixcam-balance-ball` 仓库的重要改动。

---

## [v0.2.0] - 2026-08-31

### 变更内容

- **文件重命名**：脚本统一改为更表意的英文名，并同步更新 README 中的引用与运行命令。
  | 原文件名 | 新文件名 |
  | --- | --- |
  | `demo.py` | `ball_detect_webrtc.py` |
  | `start_ap.py` | `setup_ap_mode.py` |
  | `restore_sta.py` | `restore_sta_mode.py` |
- **删除 `说明.txt`**：其「思路说明」内容已并入 `README.md` 的「详细说明」小节，避免文档重复。
- **关键位置注释**：为三个脚本补充**关键流程/算法点**注释（非逐行），并更新模块 docstring 中的文件名与整体流程说明：
  - `ball_detect_webrtc.py`：新增模块级「检测思路」说明、标注圆心像素坐标这一关键输出。
  - `setup_ap_mode.py`：标注 AP 切换主流程四步（校验→修补 wifi.sh→写配置/置标记→后台调度）。
  - `restore_sta_mode.py`：标注 STA 恢复流程与「置标记→后台调度」两个关键点。
- **README 更新**：同步文件结构树、方案思路、使用说明中的文件名与命令；新增本更新记录的索引。

### 说明

- 本次为**非功能性整理**，未改动任何算法/控制逻辑，三个脚本运行行为与 v0.1.0 完全一致。
- 新增 `CHANGELOG.md` 用于持续记录后续改动。
