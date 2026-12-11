#!/usr/bin/env bash
# TileLoom 三开关边纹抢修：一键可复跑验收（CLI + HTTP + 跨进程激活）。
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 scripts/repro_three_switch.py "$@"
