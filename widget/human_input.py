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
import glob
import json
import time
import random
import urllib.request

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import ElementClickInterceptedException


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
  """CDP のマウス/キー入力が届くようにタブを前面化する。

  対象タブがアクティブでないと Input.dispatchMouseEvent が無視される。
  他タブを触ったあとや、しばらく操作がなかったあとに起きる（9222 で実測）。
  switch_to.window で同じハンドルに入り直すと復帰する。
  """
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


def _element_center(driver, element):
  """要素の中心のビューポート座標 (x, y) を返す。画面外なら中央へスクロールしてから測る。"""
  driver.execute_script(
    "arguments[0].scrollIntoView({block:'center', inline:'center'});", element)
  time.sleep(random.uniform(0.15, 0.4))
  rect = driver.execute_script(
    "const r = arguments[0].getBoundingClientRect();"
    "return {x: r.left + r.width/2, y: r.top + r.height/2, w: r.width, h: r.height};",
    element)
  # クリック位置を中心から少しずらす（毎回ぴったり中心は不自然）
  x = rect["x"] + random.uniform(-rect["w"] / 6, rect["w"] / 6)
  y = rect["y"] + random.uniform(-rect["h"] / 6, rect["h"] / 6)
  return x, y


# 直前のカーソル位置を覚えておく（毎回ワープせず、前の位置から動かすため）
_last_cursor = {"x": None, "y": None}


def _bezier_point(p0, p1, p2, p3, t):
  """3次ベジェ曲線上の点を返す。"""
  u = 1 - t
  return (u * u * u * p0 + 3 * u * u * t * p1
          + 3 * u * t * t * p2 + t * t * t * p3)


def human_click(driver, element, move_steps=None):
  """CDP で実際のマウス操作を再現してクリックする。

  直前のカーソル位置からベジェ曲線を描いて対象まで移動し、
  mouseMoved（複数回）→ mousePressed → mouseReleased を送る。
  isTrusted:true かつ先行イベント付きになり、JS クリックの痕跡が残らない。

  mouseMoved はホバー処理やレイアウト再計算の完了を待つため
  1回あたり数秒かかることがあるが、BAN されるよりは遅い方がよいので
  既定で軌跡を多めに刻む。急ぎたい場合のみ move_steps=1 を指定する。
  CDP が使えない場合は通常クリック → JS クリックの順にフォールバックする。
  """
  try:
    # タブが前面でないと CDP のマウスイベントが無視されるので先に前面化する
    ensure_focused(driver)
    x, y = _element_center(driver, element)
    if move_steps is None:
      # 本物のマウスは移動中に数十個の mouseMoved を出すので、1〜2 点だと
      # 「テレポートして押した」に見える（Bot 判定の材料）。4〜9 点上げる。
      # 5 秒タイムアウトはアイドル後の最初の 1 回だけ起きる（9222 で実測）ため、
      # 2 点目以降は即応答で、合計でも 0.3〜0.8 秒程度に収まる。
      move_steps = random.randint(4, 9)

    # 始点: 直前のカーソル位置。無ければ画面内の適当な位置から。
    if _last_cursor["x"] is None:
      vw = driver.execute_script("return window.innerWidth;") or 390
      vh = driver.execute_script("return window.innerHeight;") or 844
      start_x = random.uniform(vw * 0.15, vw * 0.85)
      start_y = random.uniform(vh * 0.15, vh * 0.85)
    else:
      start_x, start_y = _last_cursor["x"], _last_cursor["y"]

    # 制御点を始点〜終点の左右にずらし、わずかに弧を描く軌跡にする
    dx, dy = x - start_x, y - start_y
    dist = max(1.0, (dx * dx + dy * dy) ** 0.5)
    # 弧の深さ。距離が近いと弧が浅くなり直線的になるので下限を厚めに取る。
    # （同じ要素を連打するときは移動距離がほぼ 0 になるため、下限が効く）
    bow = max(random.uniform(45, 110), random.uniform(0.15, 0.35) * dist)
    side = random.choice((1, -1))
    # 進行方向に対する法線方向へ制御点をずらす
    nx, ny = -dy / dist, dx / dist
    c1x = start_x + dx * random.uniform(0.2, 0.4) + nx * bow * side
    c1y = start_y + dy * random.uniform(0.2, 0.4) + ny * bow * side
    c2x = start_x + dx * random.uniform(0.6, 0.8) + nx * bow * side * 0.5
    c2y = start_y + dy * random.uniform(0.6, 0.8) + ny * bow * side * 0.5

    for i in range(1, move_steps + 1):
      t = i / move_steps
      # ease-in-out（動き出しと止まり際が遅い、人の手の動き）
      te = 3 * t * t - 2 * t * t * t
      px = _bezier_point(start_x, c1x, c2x, x, te)
      py = _bezier_point(start_y, c1y, c2y, y, te)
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
      if random.random() < 0.08:
        time.sleep(random.uniform(0.08, 0.45))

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
    _last_cursor["x"], _last_cursor["y"] = x, y
    # 押した後の一拍（人はクリック直後すぐ次の操作をしない）
    time.sleep(random.uniform(0.1, 0.5))
    return True
  except Exception as e:
    print(f"[human_click] CDP クリック失敗({type(e).__name__}) → 通常クリックにフォールバック")
    try:
      element.click()
      return True
    except ElementClickInterceptedException:
      driver.execute_script("arguments[0].click();", element)
      return True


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
