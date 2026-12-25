#!/usr/bin/env bash
# 纵横系统启动器（macOS / Linux）
# 两套核心系统：地缘宏观版（Graph.py，默认 8501）与 B2B 企业供应链版（Graph_Micro.py，默认 8503）
#   ./run.sh geo   [端口]     地缘宏观版（默认 8501，国家尺度）
#   ./run.sh micro [端口]     B2B 企业版（默认 8503，企业供应链尺度）
#   ./run.sh backtest [参数]  跑回测，参数透传给 run_backtest.py
set -euo pipefail
cd "$(dirname "$0")"

export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1

ENTRY="${1:-geo}"
PORT="${2:-}"

case "$ENTRY" in
  geo)   APP="Graph.py";       PORT="${PORT:-8501}" ;;
  macro) echo "[提示] 宏观版已合并至地缘宏观版 Graph.py"; APP="Graph.py"; PORT="${PORT:-8501}" ;;
  micro) APP="Graph_Micro.py"; PORT="${PORT:-8503}" ;;
  backtest)
    shift || true
    echo "[纵横] 运行历史回测..."
    python run_backtest.py "$@"
    echo "报告已写入 reports/ 目录（全量：backtest.md，单案例：backtest_<案例>.md）"
    exit 0
    ;;
  -h|--help|help)
    sed -n '2,6p' "$0"
    exit 0
    ;;
  *)
    echo "未知入口：$ENTRY（可选 geo / micro / backtest）" >&2
    exit 1
    ;;
esac

echo "[纵横] 入口 $APP   端口 $PORT"
echo "       浏览器打开 http://localhost:$PORT"
exec python -m streamlit run "$APP" --server.port "$PORT" --server.address localhost
