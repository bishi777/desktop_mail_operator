"""CDP(Chrome DevTools Protocol) ベースの人間らしい入力操作。

JS による直接操作（execute_script の click / value 代入）は
  - click   : isTrusted:false / 先行イベントなし / 座標0
  - value代入: keydown も input も一切発生しない
となり Bot 判定の決定的な材料になる（9222 で実測確認済み）。

CDP の Input.* はブラウザの入力層に直接イベントを注入するので
isTrusted:true になり、実際の操作と区別がつかない。

全プラットフォーム（happymail / pcmax / ikukuru / jmail）共通で使う。
循環 import を避けるため widget.func からは独立させている。
"""
import os
import re
import sys
import glob
import json
import math
import time
import random
import urllib.request

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import ElementClickInterceptedException, ElementNotInteractableException


# --- chromedriver の選択 --------------------------------------------------
# Chrome を更新しても起動中のプロセスは古いままなので、PATH の chromedriver と
# 食い違うことがある。不一致だと CDP の入力イベントが届かなくなり、
# クリックも打鍵も無反応になる（2026-10-29 に実際に発生）。
# 接続先ポートの Chrome のメジャーバージョンを見て、合う driver を選ぶ。
#
# 探索先:
#   1) 環境変数 CHROMEDRIVER_PATH（明示指定。最優先）
#   2) ~/chromedriver<メジャー>/chromedriver   例: ~/chromedriver156/chromedriver
#   3) PATH 上の chromedriver（従来どおり）
CHROMEDRIVER_DIR_TEMPLATE = os.path.expanduser("~/chromedriver{major}/chromedriver")


def get_browser_major(port, timeout=3):
  """デバッグポートで動いている Chrome のメジャーバージョンを返す（取れなければ None）。"""
  try:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=timeout) as r:
      info = json.loads(r.read().decode("utf-8"))
    m = re.search(r"Chrome/(\d+)", info.get("Browser", "") or "")
    return int(m.group(1)) if m else None
  except Exception:
    return None


def find_chromedriver(port=None):
  """接続先ポートに合う chromedriver のパスを返す（見つからなければ None=PATH を使う）。"""
  env = os.environ.get("CHROMEDRIVER_PATH")
  if env and os.path.exists(env):
    return env
  if port is None:
    return None
  major = get_browser_major(port)
  if major is None:
    return None
  path = CHROMEDRIVER_DIR_TEMPLATE.format(major=major)
  if os.path.exists(path):
    return path
  # ~/chromedriver<major>* のゆらぎも拾う
  for cand in sorted(glob.glob(os.path.expanduser(f"~/chromedriver{major}*/chromedriver"))):
    if os.path.exists(cand):
      return cand
  return None


def make_driver(options, port=None, quiet=False):
  """接続先に合う chromedriver で WebDriver を作る。

  port を渡すとそのポートの Chrome のバージョンに合う driver を自動で選ぶ。
  見つからなければ従来どおり PATH の chromedriver を使う。
  """
  path = find_chromedriver(port)
  if path:
    if not quiet:
      major = get_browser_major(port) if port else "?"
      print(f"[driver] Chrome {major} に合わせて {path} を使用します")
    return webdriver.Chrome(service=Service(executable_path=path), options=options)
  if not quiet and port is not None:
    major = get_browser_major(port)
    if major:
      print(f"[driver] Chrome {major} 用の driver が見つからないため PATH の chromedriver を使用します"
            f"（{CHROMEDRIVER_DIR_TEMPLATE.format(major=major)} を置くと自動で使われます）")
  return webdriver.Chrome(options=options)


def ensure_focused(driver):
  """CDP のマウス/キー入力が届くように、対象タブを表に出す（裏に回っているときだけ）。

  対象タブがアクティブでないと Input.dispatchMouseEvent が無視される。
  他タブを触ったあとや、しばらく操作がなかったあとに起きる（9222 で実測）。
  switch_to.window で同じハンドルに入り直すと復帰する。

  ただし switch_to.window と Page.bringToFront は、Mac では Chrome をアプリごと最前面に
  出し、作業中の別のアプリから画面とキーボードを奪う（Windows は OS が奪わせないので
  目立たない）。この関数はクリックやホイールのたびに呼ばれるので、タブが既に表
  （visibilityState が visible）なら何もしない。
  2026-12-24 に捨て用 Chrome 159 で確認: 表のタブには Chrome が最前面でなくても
  クリック・ホイール・キー入力が届く。同じウィンドウの裏のタブは hidden と返る（固まらない）。
  他のウィンドウの裏に隠れただけで hidden にならないよう、デバッグ Chrome は
  --disable-backgrounding-occluded-windows 付きで起動する（start_debug_chrome_mac.sh / _win.bat）。
  """
  try:
    if driver.execute_script("return document.visibilityState") == "visible":
      return True
  except Exception:
    pass  # 読めなければ従来どおり前面化する
  try:
    driver.switch_to.window(driver.current_window_handle)
    try:
      driver.execute_cdp_cmd("Page.bringToFront", {})
    except Exception:
      pass
    return True
  except Exception:
    return False


def _fire_mouse_move(driver, x, y, wait=None):
  """mouseMoved を送る。

  Chrome はアイドル後の最初の mouseMoved に応答を返さず、
  CDP 側が 5 秒きっかりでタイムアウトすることがある（9222 で実測）。
  ただし別スレッドに逃がすと Selenium の HTTP 接続を占有して
  後続コマンドが詰まるため、素直に同期で送る。
  BAN されるより遅い方がよいという方針なので、待たされても許容する。
  """
  try:
    driver.execute_cdp_cmd("Input.dispatchMouseEvent", {
      "type": "mouseMoved", "x": x, "y": y, "button": "none"})
  except Exception:
    pass  # 応答待ちのタイムアウトは無視（イベント自体は届いている）
  if wait:
    time.sleep(wait)


def human_sleep(min_sec=1.0, max_sec=3.0):
  """人間的なランダム待機（正規分布寄り）"""
  mean = (min_sec + max_sec) / 2
  std = (max_sec - min_sec) / 4
  t = max(min_sec, min(max_sec, random.gauss(mean, std)))
  time.sleep(t)


class _NoClickPoint(Exception):
  """マウスで押せる位置が無い要素（表示されていない要素）。"""


class _DropdownOption(Exception):
  """閉じたプルダウン(<select>)の中の <option>。_human_select_option で選ぶ。"""


class HumanSelectError(Exception):
  """プルダウンの項目をマウスとキー操作で選べなかった（マウス以外の方法では選ばない）。"""


def _element_center(driver, element):
  """要素を押す位置のビューポート座標 (x, y) を返す。画面外ならホイールでスクロールして出す。

  閉じたプルダウンの <option> や表示されていない要素は位置が (0,0)・大きさ0になる。
  そこをマウスで押すと画面左上の別の要素（「戻る」やロゴ等）を押してしまう
  （2026-12-15: Select(...).select_by_visible_text が左上を押してページを移動し、
  プロフ編集・検索条件の項目が反映されなかった）。
  <option> は _DropdownOption、表示されていない要素は _NoClickPoint を投げて知らせる。

  スクロールは scrollIntoView（一瞬で位置が変わり wheel イベントも出ない）を使わず、
  human_scroll_into_view でホイールを回して行う。見えていればスクロールしない。
  一部しか画面に出せない要素（画面より広い固定バーの中のボタン等）は、見えている部分を押す。
  """
  info = driver.execute_script(
    "const e = arguments[0], r = e.getBoundingClientRect(), s = e.closest('select');"
    "return {tag: e.tagName, l: r.left, t: r.top, w: r.width, h: r.height,"
    "        dropdown: !!s && !s.multiple && !(s.size > 1)};", element) or {}
  if str(info.get("tag", "")).upper() == "OPTION" and info.get("dropdown"):
    raise _DropdownOption()
  if not (info.get("w") or info.get("h") or info.get("l") or info.get("t")):
    raise _NoClickPoint(info.get("tag"))
  human_scroll_into_view(driver, element)
  rect = driver.execute_script(
    "const r = arguments[0].getBoundingClientRect(), vw = innerWidth, vh = innerHeight;"
    "return {cx: r.left + r.width/2, cy: r.top + r.height/2, vw: vw, vh: vh,"
    "        x1: Math.max(0, r.left), x2: Math.min(vw, r.right),"
    "        y1: Math.max(0, r.top), y2: Math.min(vh, r.bottom)};",
    element)
  w, h = rect["x2"] - rect["x1"], rect["y2"] - rect["y1"]
  if w > 0 and h > 0:
    # 見えている部分の中心から少しずらす（毎回ぴったり中心は不自然）
    x = (rect["x1"] + rect["x2"]) / 2 + random.uniform(-w / 6, w / 6)
    y = (rect["y1"] + rect["y2"]) / 2 + random.uniform(-h / 6, h / 6)
    return x, y
  if 0 <= rect["cx"] < rect["vw"] and 0 <= rect["cy"] < rect["vh"]:
    return rect["cx"], rect["cy"]  # 大きさ0の要素（位置は画面内）
  raise _NoClickPoint("画面の外")


# 直前のカーソル位置を覚えておく（毎回ワープせず、前の位置から動かすため）
_last_cursor = {"x": None, "y": None}


def _bezier_point(p0, p1, p2, p3, t):
  """3次ベジェ曲線上の点を返す。"""
  u = 1 - t
  return (u * u * u * p0 + 3 * u * u * t * p1
          + 3 * u * t * t * p2 + t * t * t * p3)


def _glide(driver, tx, ty, steps=None):
  """直前のカーソル位置から (tx,ty) まで mouseMoved で滑らかに移動する。

  本物のマウスは移動中に数十個の mouseMoved を出し、人的特徴として:
    - 点数は距離に比例（近い目標は数点、遠い目標は10点超）
    - ease-in-out の加減速＋手ぶれ（終点ほど小さい）
    - ときどき途中で止まる（何かを見た/迷った）
    - 約12%の確率で「行き過ぎ→修正戻り」（人の手は真っ直ぐ止まらない）
    - 押す直前の微小調整（settle: ±2.5px の小さな動き）
  終端の座標を返す（クリックはそこで行う）。
  """
  # 始点: 直前のカーソル位置。無ければ画面内の適当な位置から。
  if _last_cursor["x"] is None:
    vw = driver.execute_script("return window.innerWidth;") or 390
    vh = driver.execute_script("return window.innerHeight;") or 844
    sx = random.uniform(vw * 0.15, vw * 0.85)
    sy = random.uniform(vh * 0.15, vh * 0.85)
  else:
    sx, sy = _last_cursor["x"], _last_cursor["y"]

  dx, dy = tx - sx, ty - sy
  dist = max(1.0, (dx * dx + dy * dy) ** 0.5)
  if steps is None:
    # 距離に比例して点数を増やす（45pxごと＋ばらつき、4〜16点にクランプ）
    steps = int(dist / 45) + random.randint(3, 6)
    steps = max(4, min(16, steps))

  def _one_leg(fx, fy, gx, gy, n):
    """始点→終点を一往復分（n点）のベジェ移動で送る。"""
    ddx, ddy = gx - fx, gy - fy
    dd = max(1.0, (ddx * ddx + ddy * ddy) ** 0.5)
    # 弧の深さ。距離が近いと直線になるので下限を厚めに取る
    bow = max(random.uniform(30, 90), random.uniform(0.10, 0.30) * dd)
    side = random.choice((1, -1))
    # 進行方向に対する法線方向へ制御点をずらす
    nx, ny = -ddy / dd, ddx / dd
    c1x = fx + ddx * random.uniform(0.2, 0.4) + nx * bow * side
    c1y = fy + ddy * random.uniform(0.2, 0.4) + ny * bow * side
    c2x = fx + ddx * random.uniform(0.6, 0.8) + nx * bow * side * 0.5
    c2y = fy + ddy * random.uniform(0.6, 0.8) + ny * bow * side * 0.5
    for i in range(1, n + 1):
      t = i / n
      # ease-in-out（動き出しと止まり際が遅い、人の手の動き）
      te = 3 * t * t - 2 * t * t * t
      px = _bezier_point(fx, c1x, c2x, gx, te)
      py = _bezier_point(fy, c1y, c2y, gy, te)
      # 手ぶれ（終点に近いほど小さくなるが、最後まで多少は残る）
      jitter = (0.25 + 0.75 * (1 - te)) * random.uniform(0, 3.5)
      px += random.uniform(-jitter, jitter)
      py += random.uniform(-jitter, jitter)
      # 移動間隔もランダム。中盤は速く、終盤は減速する
      base = 0.012 + 0.05 * te          # 終盤ほど長めに止まる
      gap = random.uniform(base * 0.5, base * 1.8)
      # 送信の待ち時間を移動間隔そのものに充てる（応答は待たない）
      _fire_mouse_move(driver, px, py, wait=gap)
      # ときどき途中で止まる（何かを見た/迷った）
      if random.random() < 0.07:
        time.sleep(random.uniform(0.06, 0.4))

  # 行き過ぎ→修正戻り（遠い移動のみ・約12%）。人の手は狙いを一度通り過ぎてから直す。
  overshoot = 0.0
  if dist > 120 and random.random() < 0.12:
    overshoot = random.uniform(0.04, 0.12) * dist

  if overshoot > 0:
    ox = tx + dx / dist * overshoot
    oy = ty + dy / dist * overshoot
    _one_leg(sx, sy, ox, oy, max(3, steps - 2))
    time.sleep(random.uniform(0.05, 0.2))          # 通り過ぎてからの一拍
    _one_leg(ox, oy, tx, ty, random.randint(2, 4))  # 修正戻り
  else:
    _one_leg(sx, sy, tx, ty, steps)

  # 押す直前の微小調整（settle）。人はクリック前に tiny な動きをする。
  if random.random() < 0.6:
    tx += random.uniform(-2.5, 2.5)
    ty += random.uniform(-2.5, 2.5)
    _fire_mouse_move(driver, tx, ty, wait=random.uniform(0.03, 0.12))

  _last_cursor["x"], _last_cursor["y"] = tx, ty
  return tx, ty


# ===== ホイールでのスクロール ================================================
# scrollIntoView / window.scrollTo は一瞬で位置が変わり、wheel イベントも出ない
# （セッション記録では画面がワープして見える）。人と同じようにホイールで送る。
#   - Windows: マウスのホイール（1目盛り100px を何目盛りか回す）
#   - Mac    : トラックパッド（細かい量が加速→減速しながら続く）
# ホイールは直前のカーソル位置のまま回す（毎回同じ場所へカーソルを飛ばさない）。
# その位置がスクロールしたい場所の上に無いときだけ、そこまでマウスを動かす。

_WHEEL_NOTCH_PX = 100  # Windows の Chrome で1目盛り（3行）が 100px

# (x, y) でホイールを回すと target（null ならページ）がスクロールするか
_WHEEL_POINT_JS = """
const x = arguments[0], y = arguments[1], target = arguments[2];
if (!(x >= 0 && y >= 0 && x < innerWidth && y < innerHeight)) return false;
let e = document.elementFromPoint(x, y);
if (!e) return false;
if (target && !target.contains(e)) return false;
for (; e && e !== document.body && e !== document.documentElement; e = e.parentElement) {
  if (e === target) return true;
  const cs = getComputedStyle(e);
  // 途中にスクロールできる枠があると、そちらが先に動く
  if (/(auto|scroll|overlay)/.test(cs.overflowY) && e.scrollHeight > e.clientHeight + 1) return false;
}
return !target;
"""

_SCROLL_POS_JS = """
const s = arguments[0];
if (s) return [s.scrollLeft, s.scrollTop];
const d = document.scrollingElement || document.documentElement;
return [d.scrollLeft, d.scrollTop];
"""

# 要素の見え方。sc はスクロールさせる枠（null ならページ）、fixed は固定表示でスクロールしても動かない
_VIEW_STATE_JS = """
const e = arguments[0];
if (!e || !e.isConnected) return null;
const vw = innerWidth, vh = innerHeight;
let sc = null, fixed = false;
for (let p = e; p && p !== document.body && p !== document.documentElement; p = p.parentElement) {
  const cs = getComputedStyle(p);
  if (p !== e && /(auto|scroll|overlay)/.test(cs.overflowY) && p.scrollHeight > p.clientHeight + 1) { sc = p; break; }
  if (cs.position === 'fixed') { fixed = true; break; }
}
const r = e.getBoundingClientRect();
let bl = 0, bt = 0, br = vw, bb = vh;
if (sc) {
  const s = sc.getBoundingClientRect();
  bl = Math.max(0, s.left); bt = Math.max(0, s.top); br = Math.min(vw, s.right); bb = Math.min(vh, s.bottom);
}
const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
const bh = Math.max(1, bb - bt);
const inBand = cy >= bt + bh * 0.1 && cy <= bb - bh * 0.1 && cx >= bl + 4 && cx <= br - 4;
let hitOk = false;
if (cx >= 0 && cy >= 0 && cx < vw && cy < vh) {
  const h = document.elementFromPoint(cx, cy);
  hitOk = !!h && (h === e || e.contains(h) || h.contains(e));
}
const d = document.scrollingElement || document.documentElement;
return {cx: cx, cy: cy, box: [bl, bt, br, bb], inBand: inBand, hitOk: hitOk, fixed: fixed, sc: sc,
        pos: sc ? [sc.scrollLeft, sc.scrollTop] : [d.scrollLeft, d.scrollTop]};
"""


def _wheel_style():
  """Windows はマウスのホイール、それ以外（Mac）はトラックパッドとして回す。"""
  return "notch" if sys.platform.startswith("win") else "trackpad"


def _cursor_drift(driver, max_px=4.0):
  """カーソルをほんの少しだけ動かす（ホイールを回す手の小さなぶれ）。"""
  if _last_cursor["x"] is None:
    return
  x = max(1.0, _last_cursor["x"] + random.uniform(-max_px, max_px))
  y = max(1.0, _last_cursor["y"] + random.uniform(-max_px, max_px))
  _fire_mouse_move(driver, x, y, wait=random.uniform(0.02, 0.08))
  _last_cursor["x"], _last_cursor["y"] = x, y


def _wheel_anchor(driver, scroller=None):
  """ホイールを回すカーソル位置を決める。

  直前のカーソル位置でスクロールできるならそのまま使う（小さく手が動くだけ）。
  できない（画面外・別のスクロール枠の上など）ときは、本文（または枠）の上まで
  _glide でマウスを動かしてから回す。
  """
  lx, ly = _last_cursor["x"], _last_cursor["y"]
  if lx is not None and driver.execute_script(_WHEEL_POINT_JS, lx, ly, scroller):
    # アイドル後の最初のイベントは応答が遅れることがあるので、まず小さなマウス移動を送る
    _cursor_drift(driver, 1.5)
    return
  vw, vh = driver.execute_script("return [innerWidth, innerHeight];")
  if scroller is not None:
    l, t, r, b = driver.execute_script(
      "const s = arguments[0].getBoundingClientRect();"
      "return [Math.max(0, s.left), Math.max(0, s.top), Math.min(innerWidth, s.right), Math.min(innerHeight, s.bottom)];",
      scroller)
    l, r = l + (r - l) * 0.2, r - (r - l) * 0.2
    t, b = t + (b - t) * 0.2, b - (b - t) * 0.2
  else:
    l, t, r, b = vw * 0.28, vh * 0.3, vw * 0.72, vh * 0.8
  x, y = random.uniform(l, r), random.uniform(t, b)
  for _ in range(8):
    if driver.execute_script(_WHEEL_POINT_JS, x, y, scroller):
      break
    x, y = random.uniform(l, r), random.uniform(t, b)
  _glide(driver, x, y)


def _send_wheel(driver, dy, dx=0, modifiers=0):
  driver.execute_cdp_cmd("Input.dispatchMouseEvent", {
    "type": "mouseWheel", "x": _last_cursor["x"], "y": _last_cursor["y"],
    "deltaX": dx, "deltaY": dy, "modifiers": modifiers})


def _wheel_notches(driver, dy, dx):
  """マウスのホイール: 1目盛り100pxを、1〜5目盛りずつ区切って回す。横は Shift+ホイール。"""
  for amount, horizontal in ((dy, False), (dx, True)):
    n = int(round(abs(amount) / _WHEEL_NOTCH_PX))
    if n == 0 and abs(amount) >= 30:
      n = 1
    step = _WHEEL_NOTCH_PX if amount > 0 else -_WHEEL_NOTCH_PX
    while n > 0:
      k = min(n, random.choice((1, 1, 2, 2, 3, 3, 4, 5)))
      for _ in range(k):
        if horizontal:
          _send_wheel(driver, 0, step, modifiers=8)  # 8 = Shift
        else:
          _send_wheel(driver, step)
        time.sleep(random.uniform(0.025, 0.075))
      n -= k
      if n > 0:
        time.sleep(random.uniform(0.12, 0.45))  # 指を戻してもう一度回す間
        if random.random() < 0.25:
          _cursor_drift(driver)


def _wheel_swipes(driver, dy, dx):
  """トラックパッド: 1回のスワイプで細かい量が加速→減速しながら続く。長い距離は数回に分ける。"""
  def _part(rem):
    if abs(rem) <= 700:
      return rem
    part = math.copysign(random.uniform(300, 650), rem)
    return rem if abs(rem) - abs(part) < 80 else part

  rem_y, rem_x = float(dy), float(dx)
  while abs(rem_y) >= 1 or abs(rem_x) >= 1:
    gy, gx = _part(rem_y), _part(rem_x)
    n = int(max(abs(gy), abs(gx)) / 22) + random.randint(2, 6)
    n = max(4, min(34, n))
    weights = [((i + 1) ** 1.2) * math.exp(-3.0 * (i + 1) / n) for i in range(n)]
    total = sum(weights)
    sent_y = sent_x = 0
    for i in range(n):
      if i < n - 1:
        ey = round(gy * weights[i] / total)
        ex = round(gx * weights[i] / total)
      else:  # 最後で端数を合わせる
        ey, ex = round(gy - sent_y), round(gx - sent_x)
        ey = ey if ey * gy > 0 else 0
        ex = ex if ex * gx > 0 else 0
      if ey or ex:
        _send_wheel(driver, ey, ex)
        sent_y += ey
        sent_x += ex
      time.sleep(random.uniform(0.011, 0.02))
    rem_y -= gy
    rem_x -= gx
    if abs(rem_y) >= 1 or abs(rem_x) >= 1:
      time.sleep(random.uniform(0.12, 0.5))  # 次のスワイプまで
      if random.random() < 0.2:
        _cursor_drift(driver)


def human_wheel(driver, dy, dx=0, scroller=None):
  """直前のカーソル位置でホイールを回し、およそ dy px（下が正）・dx px（右が正）スクロールする。

  scroller にスクロール枠の要素を渡すと、その枠の上で回す（無ければページ）。
  送れなかったら False（JS でのスクロールに切り替えることはしない）。
  """
  if abs(dy) < 1 and abs(dx) < 1:
    return True
  try:
    ensure_focused(driver)
    _wheel_anchor(driver, scroller)
    if _wheel_style() == "notch":
      _wheel_notches(driver, dy, dx)
    else:
      _wheel_swipes(driver, dy, dx)
    return True
  except Exception as e:
    print(f"[human_wheel] ホイールを回せませんでした（{type(e).__name__}）")
    return False


def _wait_scroll_settle(driver, scroller=None, timeout=1.5):
  """スクロールが止まるまで待ち、止まった位置 [x, y] を返す（なめらかスクロールの惰性を待つ）。"""
  last, stable = None, 0
  started = time.time()
  while time.time() - started < timeout:
    time.sleep(random.uniform(0.06, 0.1))
    try:
      pos = [round(v) for v in driver.execute_script(_SCROLL_POS_JS, scroller)]
    except Exception:
      return last
    if pos == last:
      stable += 1
      if stable >= 2:
        return pos
    else:
      stable = 0
    last = pos
  return last


def human_scroll_into_view(driver, element, _depth=0):
  """要素が画面の押しやすい位置に見えるまで、ホイールでスクロールする。

  もう見えていれば何もしない（人は見えている物のためにスクロールしない）。
  見えていなければ、画面の上から 30〜60% あたりに来るまで回す（ページの端で
  止まったらそこまで）。スクロール枠の中の要素は、先に枠を画面に出してから枠の上で回す。
  固定表示の要素はスクロールしても動かないので回さない。
  戻り値: 要素がマウスで押せる位置に見えていれば True。
  """
  frac_y = random.uniform(0.3, 0.6)
  frac_x = random.uniform(0.4, 0.6)
  stuck = 0
  nudged = False
  scrolled = False
  outer_done = False
  for _ in range(14):
    st = driver.execute_script(_VIEW_STATE_JS, element)
    if not st:
      return False
    if st["inBand"] and st["hitOk"]:
      break
    if st["fixed"]:
      return bool(st["hitOk"])
    sc = st.get("sc")
    if sc is not None and not outer_done and _depth < 3:
      outer_done = True
      human_scroll_into_view(driver, sc, _depth + 1)  # 先に枠そのものを画面に出す
      continue
    bl, bt, br, bb = st["box"]
    dy = st["cy"] - (bt + (bb - bt) * frac_y)
    dx = 0
    if st["cx"] < bl + 4 or st["cx"] > br - 4:
      dx = st["cx"] - (bl + (br - bl) * frac_x)
    if st["inBand"] and not st["hitOk"]:
      # 見える範囲にあるのに、固定ヘッダ等に隠れている。一度だけ少しずらしてみる
      if nudged:
        break
      nudged = True
      amount = random.uniform(90, 160)
      dy = -amount if st["cy"] < (bt + bb) / 2 else amount
      dx = 0
    if not human_wheel(driver, dy, dx, scroller=sc):
      break
    scrolled = True
    after = _wait_scroll_settle(driver, sc)
    moved = driver.execute_script(
      "const r = arguments[0].getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2];",
      element) if after is not None else None
    if (after is None or after == [round(v) for v in st["pos"]]
        or (moved and abs(moved[0] - st["cx"]) < 1 and abs(moved[1] - st["cy"]) < 1)):
      stuck += 1  # ページの端・スクロールできない場所・スクロールしても動かない要素（sticky 等）
      if stuck >= 2:
        break
    else:
      stuck = 0
  if scrolled:
    time.sleep(random.uniform(0.15, 0.4))  # スクロールしてから目で探す間
  st = driver.execute_script(_VIEW_STATE_JS, element)
  return bool(st and st["hitOk"])


def human_scroll_to_bottom(driver, max_rounds=30):
  """ページの一番下までホイールでスクロールする（一覧の続きを読み込ませる用）。着いたら True。"""
  stuck = 0
  for _ in range(max_rounds):
    y, ch, sh = driver.execute_script(
      "const d = document.scrollingElement || document.documentElement;"
      "return [d.scrollTop, d.clientHeight, d.scrollHeight];")
    left = sh - (y + ch)
    if left <= 4:
      return True
    step = min(left + random.uniform(60, 220), random.uniform(600, 1500))
    if not human_wheel(driver, step):
      return False
    after = _wait_scroll_settle(driver)
    if after is None or abs(after[1] - y) < 1:
      stuck += 1
      if stuck >= 2:
        return False
    else:
      stuck = 0
  return False


def _mouse_click(driver, element, move_steps=None):
  """CDP のマウス操作で押す本体。押せなければ例外を投げる（他の方法では押さない）。

  閉じたプルダウンの <option> なら _DropdownOption、表示されていない要素なら
  _NoClickPoint を投げる（_element_center が判定する）。
  """
  # タブが前面でないと CDP のマウスイベントが無視されるので先に前面化する
  ensure_focused(driver)
  x, y = _element_center(driver, element)
  if move_steps is not None:
    x, y = _glide(driver, x, y, steps=move_steps)
  else:
    x, y = _glide(driver, x, y)

  # 狙いを定める間（押す直前の一拍）
  time.sleep(random.uniform(0.08, 0.45))
  for ev in ("mousePressed", "mouseReleased"):
    driver.execute_cdp_cmd("Input.dispatchMouseEvent", {
      "type": ev,
      "x": x, "y": y,
      "button": "left",
      "clickCount": 1,
    })
    if ev == "mousePressed":
      time.sleep(random.uniform(0.05, 0.16))  # 押してから離すまで
  # 押した後の一拍（人はクリック直後すぐ次の操作をしない）
  time.sleep(random.uniform(0.1, 0.5))


def _select_dropdown_option(driver, option):
  """プルダウンの項目を _human_select_option で選ぶ。失敗はすべて HumanSelectError にする。"""
  try:
    return _human_select_option(driver, option)
  except HumanSelectError:
    raise
  except Exception as e:
    print(f"[human_select] ❌ プルダウンの選択中にエラー: {type(e).__name__}: {e}")
    raise HumanSelectError(f"プルダウンの選択中にエラー: {type(e).__name__}") from e


def human_click(driver, element, move_steps=None):
  """CDP で実際のマウス操作を再現してクリックする。押せたら True、押せなければ False。

  直前のカーソル位置からベジェ曲線を描いて対象まで移動（_glide: 距離比例点数・
  行き過ぎ修正・settle 付き）し、mouseMoved → mousePressed → mouseReleased を送る。
  isTrusted:true かつ先行イベント付きになり、JS クリックの痕跡が残らない。
  move_steps を明示すると _glide の点数を固定できる（通常は None＝距離応答）。

  方針（本人の指示 2026-12-15）: 手動の操作に見せるため、クリックはすべてマウスを
  動かして押す。マウスで押せなかったときに W3C の element.click()（軌跡なし）や
  JS click で押し直すことはしない。押し直すと、マウスの押下が実は届いていた場合に
  二度押し（送信ボタンなら二重送信）にもなる。
  プルダウンの項目だけは、本体をマウスで押して開きキーで選ぶ（選べなければ
  HumanSelectError を投げる）。
  """
  try:
    _mouse_click(driver, element, move_steps)
    return True
  except _DropdownOption:
    return _select_dropdown_option(driver, element)
  except _NoClickPoint:
    print("[human_click] 画面に表示されていない要素のため押しません")
    return False
  except Exception as e:
    print(f"[human_click] マウスで押せませんでした（{type(e).__name__}）。マウス以外の方法では押しません")
    return False


def _press_key(driver, key, code=None, vk=None, text=None):
  """CDP で1打鍵（keyDown → keyUp）を送る。text を渡すと文字入力になる。"""
  down = {"type": "keyDown", "key": key}
  if code:
    down["code"] = code
  if vk:
    down["windowsVirtualKeyCode"] = vk
    down["nativeVirtualKeyCode"] = vk
  if text is not None:
    down["text"] = text
    down["unmodifiedText"] = text
  driver.execute_cdp_cmd("Input.dispatchKeyEvent", down)
  time.sleep(random.uniform(0.03, 0.08))
  up = {k: v for k, v in down.items() if k not in ("text", "unmodifiedText")}
  up["type"] = "keyUp"
  driver.execute_cdp_cmd("Input.dispatchKeyEvent", up)


def _human_select_option(driver, option):
  """閉じたプルダウンの <option> を、人と同じく「本体をマウスで押す → キーで選ぶ」で選ぶ。

  開いた一覧はページの外に描かれるので、一覧の中の項目はマウスで押せない
  （CDP のマウスはページの座標にしか届かない）。そこで本体をマウスで押したあと:
    - Windows 等: ページ内の一覧が開き、キーはそこへ届く → 矢印で目的の行へ動かし Enter
    - Mac      : OS のメニューが開き、キーは届かない → 項目名を打つ（タイプアヘッド）。
                 選ばれるとメニューは自動で閉じる（2026-12-15 Mac で実測）
  どれも isTrusted:true の change が出る。
  選べなかったときは HumanSelectError を投げる。マウス以外の方法（W3C の
  option.click() 等）では絶対に選ばない（本人の方針: すべてマウスを動かして押す）。
  戻り値: 選べたら True
  """
  sel = driver.execute_script("return arguments[0].closest('select');", option)
  st = lambda: driver.execute_script("""
    const o = arguments[0], s = o.closest('select'), opts = [...s.options];
    let open = false;
    try { open = s.matches(':open'); } catch (e) {}
    return {cur: s.selectedIndex, idx: opts.indexOf(o), open: open,
            label: (o.label || o.textContent || '').trim(),
            usable: opts.map(x => !x.disabled && !(x.parentElement.tagName === 'OPTGROUP' && x.parentElement.disabled))};
  """, option)
  s0 = st()
  if s0["cur"] == s0["idx"]:
    return True  # 既に選ばれている（人も触らない）

  human_click(driver, sel)  # 本体をマウスで押して開く
  time.sleep(random.uniform(0.3, 0.8))  # 一覧を眺める間

  s1 = st()
  if sys.platform != "darwin":
    # ページ内の一覧（開いていなくても、Windows の閉じたプルダウンは矢印で値が動く）
    usable = [i for i, u in enumerate(s1["usable"]) if u]
    if s1["idx"] in usable:
      start = usable.index(s1["cur"]) if s1["cur"] in usable else -1
      steps = usable.index(s1["idx"]) - start
      key, vk = ("ArrowDown", 40) if steps > 0 else ("ArrowUp", 38)
      for _ in range(abs(steps)):
        _press_key(driver, key, key, vk)
        time.sleep(random.uniform(0.02, 0.09))
      time.sleep(random.uniform(0.15, 0.4))
      if st()["open"]:
        _press_key(driver, "Enter", "Enter", 13)  # 一覧で決定
        time.sleep(random.uniform(0.2, 0.4))
  s2 = st()
  if s2["cur"] != s2["idx"] and s2["label"]:
    # 項目名を打って選ぶ（Mac。Windows で矢印が効かなかったときの予備にもなる）
    if s2["open"] and sys.platform != "darwin":
      _press_key(driver, "Escape", "Escape", 27)  # ページ内の一覧は閉じてから打つ
      time.sleep(0.2)
    for ch in s2["label"]:
      _press_key(driver, ch, text=ch)
      time.sleep(random.uniform(0.05, 0.15))  # 間が1秒空くと打ち直し扱いになる
    time.sleep(random.uniform(0.2, 0.4))
  s3 = st()
  if s3["open"]:
    _press_key(driver, "Escape", "Escape", 27)
    time.sleep(0.2)
    if st()["open"]:
      # Mac の OS メニューはキーで閉じないので、フォーカスを外して閉じる
      driver.execute_script("arguments[0].blur();", sel)
  if s3["cur"] == s3["idx"]:
    return True
  # マウス以外の方法（W3C の option.click() 等）では絶対に選ばない。失敗として知らせる。
  print(f"[human_select] ❌ 「{s3['label']}」をマウスとキー操作で選べませんでした（選択していません）")
  raise HumanSelectError(f"「{s3['label']}」をマウスとキー操作で選べませんでした")


def _set_clipboard_windows(text):
  """OS のクリップボードに UTF-16 で入れる（Win32 API 直呼び）。

  clip.exe だと OEM コードページで日本語が壊れるため ctypes を使う。
  成功したら True。失敗しても human_type は insertText にフォールバックする。
  """
  try:
    import ctypes
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE, GMEM_ZEROINIT = 0x0002, 0x0040
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    # win64 では HGLOBAL/ポインタが既定の c_int に切り詰められて壊れるため、
    # 必ず明示的な型を指定する（これがないと GlobalLock が無効ポインタを返す）
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    # クリップボードは他プロセスが一時的にロックすることがあるので少しリトライ
    opened = False
    for _ in range(5):
      if user32.OpenClipboard(None):
        opened = True
        break
      time.sleep(0.1)
    if not opened:
      return False
    try:
      user32.EmptyClipboard()
      data = text.encode("utf-16-le") + b"\x00\x00"
      mem = kernel32.GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data))
      ptr = kernel32.GlobalLock(mem)
      if not ptr:
        return False
      ctypes.memmove(ptr, data, len(data))
      kernel32.GlobalUnlock(mem)
      user32.SetClipboardData(CF_UNICODETEXT, mem)
      return True
    finally:
      user32.CloseClipboard()
  except Exception:
    return False


def human_press_enter(driver):
  """Enter を実打鍵（CDP keyDown/keyUp）で送る。

  send_keys("\\n") は W3C 経路で insertText(CDP) と混在すると
  入力経路のシグネチャが不統一になるため、まとめてこちらを使う。
  """
  for etype in ("keyDown", "keyUp"):
    driver.execute_cdp_cmd("Input.dispatchKeyEvent", {
      "type": etype, "key": "Enter", "code": "Enter",
      "windowsVirtualKeyCode": 13, "nativeVirtualKeyCode": 13})


def human_type(driver, element, text, clear=True):
  """CDP で「定型文を貼り付ける」操作としてテキストを入力する。

  人間も定型文はコピペで一瞬で貼るため、1文字ずつ打つ必要はない。
  Input.insertText は貼り付けと同じ経路で、beforeinput / input が
  いずれも isTrusted:true で発火する（9222 で実測確認済み）。

  重要: 手動の dispatchEvent(new Event('input')) を足してはいけない。
  手動 dispatch は isTrusted:false になり、Bot 判定の材料になる（実測で確認済み）。
  value への直接代入はイベントが一切発生しないため、最後のフォールバックでのみ使う。
  """
  if text is None:
    text = ""
  text = str(text)
  try:
    human_click(driver, element)  # まずフォーカスを当てる（実クリック）
    # 貼り付ける前の一拍（入力欄を選んでから貼るまでの間）
    time.sleep(random.uniform(0.2, 0.6))
    if clear:
      # 全選択 → 上書き。insertText は選択範囲を置き換えるので、
      # 選択状態にしておけば既存テキストはそのまま消える。
      driver.execute_script(
        "arguments[0].focus();"
        "if (arguments[0].setSelectionRange) {"
        "  arguments[0].setSelectionRange(0, (arguments[0].value || '').length);"
        "}", element)
      time.sleep(random.uniform(0.05, 0.15))
      if not text:
        # 空にするだけなら Backspace 一発（選択範囲が消える）
        driver.execute_cdp_cmd("Input.dispatchKeyEvent", {
          "type": "keyDown", "key": "Backspace", "code": "Backspace",
          "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8})
        driver.execute_cdp_cmd("Input.dispatchKeyEvent", {
          "type": "keyUp", "key": "Backspace", "code": "Backspace",
          "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8})
        time.sleep(random.uniform(0.05, 0.15))
        if driver.execute_script("return arguments[0].value || '';", element):
          driver.execute_script(
            "arguments[0].value='';"
            "arguments[0].dispatchEvent(new Event('input',{bubbles:true}));", element)
        return True
    if text:
      # textarea の value は改行を \n に揃えるので、こちらも揃えてから貼り・比べる。
      # API の定型文は \r\n で来ることがあり、そのまま比べると「貼れていない」と
      # 誤判定して insertText で同じ本文をもう一度足し、本文が二重になっていた。
      text = text.replace("\r\n", "\n").replace("\r", "\n")
      read_value = lambda: (driver.execute_script(
        "return arguments[0].value || '';", element) or "").replace("\r\n", "\n")
      # 本物の貼り付けシグネチャ: OSクリップボード → Ctrl+V の実 keydown/up。
      # insertText だけだと「キーイベントなし・paste イベントなし・0ms で全文出現」が
      # 毎回反復し、貼り付けの真似として不自然（keydown + input(paste) が人の形）。
      pasted = False
      try:
        if _set_clipboard_windows(text):
          for etype in ("keyDown", "keyUp"):
            driver.execute_cdp_cmd("Input.dispatchKeyEvent", {
              "type": etype, "key": "v", "code": "KeyV",
              "windowsVirtualKeyCode": 86, "nativeVirtualKeyCode": 86,
              "modifiers": 2})  # 2 = Ctrl
          time.sleep(random.uniform(0.15, 0.4))
          # 貼り付けは反映が遅れることがあるので、少し待ちながら確かめる
          deadline = time.time() + 1.5
          while True:
            cur = read_value()
            pasted = (cur == text) if clear else (text in cur)
            if pasted or time.time() >= deadline:
              break
            time.sleep(0.1)
      except Exception:
        pasted = False
      if not pasted:
        # Ctrl+V が効かない環境は従来どおり insertText にフォールバック。
        # 別の文字列（他プロセスがクリップボードを上書きした等）が貼られていることも
        # あるので、clear のときは全選択して置き換える（後ろに足すと本文が混ざる）。
        for _ in range(2):
          if clear:
            driver.execute_script(
              "arguments[0].focus();"
              "if (arguments[0].setSelectionRange) {"
              "  arguments[0].setSelectionRange(0, (arguments[0].value || '').length);"
              "}", element)
          driver.execute_cdp_cmd("Input.insertText", {"text": text})
          if not clear:
            break
          # 遅れて届いた貼り付けが後ろに付くことがあるので、もう一度だけ確かめる
          time.sleep(0.4)
          if read_value() == text:
            break
      # 貼った内容をざっと確認する間
      time.sleep(random.uniform(0.3, 0.9))
    return True
  except Exception as e:
    print(f"[human_type] CDP 入力失敗({type(e).__name__}) → フォールバック")
    try:
      if clear:
        element.clear()
      element.send_keys(text)
      return True
    except Exception:
      driver.execute_script("arguments[0].value = arguments[1];", element, text)
      driver.execute_script(
        "arguments[0].dispatchEvent(new Event('input',{bubbles:true}));", element)
      return True


# --- WebElement.click() を human_click 経由にする --------------------------
# happymail.py / pcmax_2.py には生の .click()（W3C 経路）が150箇所以上ある。
# W3C は isTrusted:true だが、カーソルが要素中心へワープして押すだけで軌跡が
# 無いため Clarity のセッション録画に不自然に残る。ここで patch を当てれば
# 全呼び出し箇所が一括で軌跡付きクリックに変身する（今後のコードも自動適用）。
#
# 元の click（W3C、軌跡なし）には一切落とさない（本人の方針 2026-12-15:
# すべてマウスを動かして押す）。押せなければ元の click() と同じく例外を投げるので、
# 呼び出し側の except（StaleElementReferenceException 等）はそのまま効く。
# driver は WebElement._parent から得る。
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.remote.webelement import WebElement


def _humanized_we_click(self):
    drv = getattr(self, "_parent", None)
    if drv is None:
        raise WebDriverException("driver が分からないためマウスで押せません")
    try:
        _mouse_click(drv, self)
    except _DropdownOption:
        # プルダウンの項目は本体をマウスで押して開き、キーで選ぶ（選べなければ HumanSelectError）
        _select_dropdown_option(drv, self)
    except _NoClickPoint:
        print("[human_click] 画面に表示されていない要素のため押しません")
        raise ElementNotInteractableException("マウスで押せませんでした（画面に表示されていない）")
    return None  # 元の click() は None を返すので揃える


WebElement.click = _humanized_we_click
