#!/bin/bash
# デバッグ用Brave起動スクリプト (start_debug_chrome_mac.sh と同一構成)
# 使い方: ./start_debug_brave_mac.sh [ポート番号] [プロキシキー]
# 例:     ./start_debug_brave_mac.sh 9223            ← プロキシなし(直結)
#         ./start_debug_brave_mac.sh 9223 erika      ← erika のIPで出る
#         ./start_debug_brave_mac.sh 9224 sui        ← 別ポート/別IP

PORT=${1:-9223}
PROXY_KEY=${2:-}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- cdc_ パッチを起動前に実行 ---
PYEXE="$SCRIPT_DIR/myenv/bin/python"
if [ ! -x "$PYEXE" ]; then
  PYEXE="$(command -v python3 || command -v python)"
fi
if [ -n "$PYEXE" ] && [ -f "$SCRIPT_DIR/patch_chromedriver_cdc.py" ]; then
  echo "[cdc_パッチ] chromedriver をパッチします..."
  "$PYEXE" "$SCRIPT_DIR/patch_chromedriver_cdc.py"
fi

# --- プロキシ設定を解決 ---
PROXY_OPTS=()
PROXY_TAG="noproxy"
if [ -n "$PROXY_KEY" ]; then
  RELAY_PORT=$((10000 + PORT))
  PROXY_TAG="$PROXY_KEY"

  if [ ! -f "$SCRIPT_DIR/proxy_auth_relay.py" ]; then
    echo "エラー: proxy_auth_relay.py が見つかりません: $SCRIPT_DIR"
    exit 1
  fi

  if [ -f "$SCRIPT_DIR/check_proxy_key.py" ]; then
    if ! "$PYEXE" "$SCRIPT_DIR/check_proxy_key.py" "$PROXY_KEY"; then
      exit 1
    fi
  fi

  if lsof -nP -iTCP:${RELAY_PORT} -sTCP:LISTEN >/dev/null 2>&1; then
    echo "[proxy] 中継は既に起動しています (127.0.0.1:${RELAY_PORT})"
  else
    RELAY_LOG="$SCRIPT_DIR/logs/proxy_relay_${PORT}.log"
    mkdir -p "$SCRIPT_DIR/logs"
    echo "[proxy] '${PROXY_KEY}' の認証中継を 127.0.0.1:${RELAY_PORT} で起動します"
    nohup "$PYEXE" "$SCRIPT_DIR/proxy_auth_relay.py" \
      --key "$PROXY_KEY" --listen "$RELAY_PORT" \
      >>"$RELAY_LOG" 2>&1 &

    for _ in $(seq 1 25); do
      lsof -nP -iTCP:${RELAY_PORT} -sTCP:LISTEN >/dev/null 2>&1 && break
      sleep 0.2
    done
    if ! lsof -nP -iTCP:${RELAY_PORT} -sTCP:LISTEN >/dev/null 2>&1; then
      echo "エラー: 中継の起動に失敗しました。ログを確認してください: $RELAY_LOG"
      tail -n 20 "$RELAY_LOG" 2>/dev/null
      exit 1
    fi
  fi

  PROXY_OPTS=(
    "--proxy-server=127.0.0.1:${RELAY_PORT}"
    "--proxy-bypass-list=<-loopback>;*.gvt1.com;dl.google.com"
  )
fi

# 既に同ポートで起動済みなら二重起動しない
if curl -s -m 2 "http://localhost:${PORT}/json/version" >/dev/null 2>&1; then
  echo "port ${PORT} のデバッグブラウザは既に起動しています"
  exit 0
fi

# プロキシ有無・キーごとにプロファイルを分ける
PROFILE_DIR="$HOME/Library/Application Support/BraveSoftware/Brave-Browser/DebugProfile_${PORT}_${PROXY_TAG}"

# --- 裏に回しても・隠れても速度を落とさない（start_debug_chrome_mac.sh と同じ）---
# 他のウィンドウの裏・別のデスクトップ（操作スペース）・裏のタブでもページを止めたり
# 遅くしたりしないようにする。ブラウザを前に出しておかなくても自動操作が同じ速さで
# 進むので、その間に他の作業ができる。
#   --disable-backgrounding-occluded-windows : 隠れたウィンドウを「非表示」扱いにしない
#   --disable-renderer-backgrounding         : 裏のタブの処理の優先度を下げない
#   --disable-background-timer-throttling    : 裏のタブのタイマーを間引かない
BG_OPTS=(
  "--disable-backgrounding-occluded-windows"
  "--disable-renderer-backgrounding"
  "--disable-background-timer-throttling"
)

echo "デバッグ用Braveを起動します (port: $PORT, proxy: $PROXY_TAG)"
# -g: 起動したときに Brave を最前面に出さない（作業中のアプリから画面を奪わない）
open -gna "Brave Browser" --args \
  --remote-debugging-port=$PORT \
  --user-data-dir="$PROFILE_DIR" \
  ${PROXY_OPTS[@]+"${PROXY_OPTS[@]}"} \
  "${BG_OPTS[@]}" \
  --disable-popup-blocking \
  --disk-cache-size=104857600 \
  --media-cache-size=52428800
