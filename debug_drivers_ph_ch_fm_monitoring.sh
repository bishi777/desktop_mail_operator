#!/bin/bash
# debug_drivers_ph_ch_fm.py を無限リスタートで回す監視スクリプト
# 使い方: ./debug_drivers_ph_ch_fm_monitoring.sh [ポート番号] [再起動間隔秒] [PCMAX足跡返しの1日上限]
# 例:     ./debug_drivers_ph_ch_fm_monitoring.sh 9223
# 例:     ./debug_drivers_ph_ch_fm_monitoring.sh 9223 600 24   （足跡返しを1日24件まで）
# 足跡返しの上限は 0（省略時）で上限なし。

PORT=${1:-9223}
SLEEP_SEC=${2:-600}
RF_LIMIT=${3:-0}

echo "======================================="
echo " debug_drivers_ph_ch_fm 監視スクリプト起動"
echo " port      : $PORT"
echo " restart間隔 : $SLEEP_SEC 秒"
echo " 足跡返し上限 : $RF_LIMIT 件/日（0 は上限なし）"
echo "======================================="

while true; do
    python debug_drivers_ph_ch_fm.py "$PORT" "$RF_LIMIT"
    echo "スクリプトが終了しました。${SLEEP_SEC}秒後に再起動します..."
    sleep "$SLEEP_SEC"
done
