from selenium import webdriver
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.options import Options
import random
import time
from selenium.webdriver.common.by import By
import os
import sys
import traceback
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
from widget import func
from selenium.webdriver.support.select import Select
import sqlite3
import re
from datetime import datetime, timedelta
import difflib
import base64
import json
from selenium.webdriver.support import expected_conditions as EC
import base64
import requests
from selenium.common.exceptions import WebDriverException
import gc
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from twocaptcha import TwoCaptcha
import shutil
from bs4 import BeautifulSoup
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.common.exceptions import (
  StaleElementReferenceException,
  ElementClickInterceptedException,
  InvalidArgumentException,
  NoSuchElementException,
  TimeoutException,
)

# --- 年齢フィルタ用の正規表現 ---
# ハッピーメールの年齢表記はレンジ（"18~19" / "20代前半" / "30代前半" など）なので
# 数値比較ではなく表記のパターンで絞り込む。
AGE_PATTERN_20S = r"20代|18.?19"                    # 従来の既定（10代後半〜20代）
AGE_PATTERN_UNDER_35 = r"20代|18.?19|30代前半|30前半"  # 34歳以下相当（30代半ば以降は除外）

# マッチング返しの待機時間の範囲（秒）。1件ごとに引き直して機械的な等間隔を避ける。
# （return_matching 本体は独自の 3〜7 秒を使用。ここは return_footpoint 内の
#   マッチング返し前後の待機で使う）
MATCHING_WAIT_RANGE = (2.0, 5.0)
# 足あと一覧（Ajax で後から入る）が出るまで待つ上限秒数。1 秒おきに確認する。
# ページの読み込みが遅いときはここを伸ばす。超えたらリロード（最大 3 回）。
FOOTPRINT_LOAD_WAIT_SEC = 10
# 送信ボタンを押してから結果（入力欄が空になる / エラー表示）が出るまで待つ上限秒数。
# 送信中はスピナー(#loading.in)が出るので、その間は押し直さずに待つ。
SEND_RESULT_WAIT_SEC = 12
# 画像の「送信する」を押してから確認画面が閉じるまで待つ上限秒数。
# サイトの JS はアップロード失敗時（ポイント不足以外）に何も表示せず確認画面に留まるため、
# 以前の while img_conform.is_displayed() は無限ループになっていた。
MEDIA_SEND_WAIT_SEC = 40

# --- 受信メッセージのNGワード ---------------------------------------------
# 金銭を伴う出会いを示唆するメッセージに返信すると、サイト側の監視に
# 引っかかって即 BAN される（2026-10-18 に「おいくらになりますか」へ
# 自動返信した直後に「この登録は利用できません」になった実績あり）。
# これらを含む受信メッセージには返信せず、既読にするだけで次へ進む。
# 含まれていたら無条件で NG にする語（単体で十分に危険）
MESSAGE_NG_WORDS = [
  # 価格交渉・金銭の示唆
  # ※ 活用形で取りこぼさないよう語幹で持つ（「お礼は」だけだと
  #    「お礼します」を素通りさせて BAN につながった実績あり）
  "いくら", "イクラ", "おいく", "幾ら",
  "有償", "謝礼", "お礼", "おれい", "お小遣", "こづかい", "小遣",
  "予算", "報酬", "手当", "日給", "時給", "金銭",
  "サポ", "割り切", "わりきり", "ワリキリ",
  "条件", "交渉", 
  "援助", "援交", "えんこう", "パパ活", "ぱぱ活",  
  "ホテル代",
  "本番", "ゴム", "生で", "基本料", "大人の", "おとな", "オトナ",
  # 体の関係を前提にした誘い（2026-12-29 に「まずは普通に相性確認しよ」へ2通目を
  # 自動返信した約10分後に BAN された実績あり）。「相性」単体は「相性良さそう」等に
  # 反応してしまうので、言い回しで持つ
  "相性確認", "相性チェック", "相性を確かめ", "相性確かめ", "体の相性", "からだの相性",
  # 業者・勧誘
  "通報", "業者", "サクラ", "line交換", "ライン交換", "副業", "稼げ",
]
# NG 語を含むが無害な言い回し。判定の前に取り除く。
# 例: 「おとなしい性格です」が「おとな」で NG になるのを避ける
MESSAGE_NG_EXCEPTIONS = ["おとなし", "オトナシ"]
# 金額表現（数字＋単位）。これ単体で NG。
MESSAGE_NG_AMOUNT_RE = r"[0-9０-９]\s*(?:万|千|円|k(?![a-z])|ｋ)"
# 単体では誤検知しやすいので、金額表現か他の危険語と同時に出たときだけ NG にする語
# 例: 「応援してます」「即レス」「円満」に返信しなくなるのを避けるため
MESSAGE_NG_WEAK_WORDS = ["円", "即", "援", "ホテル", "会えます", "相場", "有料"]


def contains_ng_word(text):
  """受信メッセージが返信してはいけない内容かを判定する。

  金銭を伴う出会いの打診に返信すると即 BAN されるため、
  疑わしいものには返信しない（既読にするだけ）。
  返り値: 検出した NG ワード（無ければ None）
  """
  if not text:
    return None
  flat = str(text).replace(" ", "").replace("　", "").replace("\n", "").lower()
  # 区切り文字に置き換える（詰めると前後がつながって別の NG 語ができうるため）
  for ok in MESSAGE_NG_EXCEPTIONS:
    flat = flat.replace(ok.lower(), "|")
  for ng in MESSAGE_NG_WORDS:
    if ng.lower() in flat:
      return ng
  m = re.search(MESSAGE_NG_AMOUNT_RE, flat)
  if m:
    return m.group(0)
  # 弱い語は2つ以上そろったときだけ NG にする（単独の誤検知を避ける）
  hits = [w for w in MESSAGE_NG_WEAK_WORDS if w.lower() in flat]
  if len(hits) >= 2:
    return "+".join(hits)
  return None


# --- PC 版 / スマホ版の切り替え -------------------------------------------
# ハッピーメールには PC 版 (/app/html/) とスマホ版 (/sp/app/html/) があり、
# ファイル名とログイン(Cookie はサイト全体で共通)は同じ。
# UA がスマホのときだけスマホ版を使い、それ以外（Windows / Mac の Chrome）は
# PC 版を使う。PC の UA でスマホ版を開き続けるのは不自然なため、
# 2026-12-05 に PC 版へ移行した。違う部品は各関数の is_pc_mode() 分岐で吸収している。
HM_ORIGIN = "https://happymail.co.jp"
_MOBILE_UA_RE = re.compile(r"iPhone|iPad|iPod|Android", re.I)
_pc_mode_cache = {}

# PC 版のページは幅 1100px 固定（左メニュー214 + 本文640 + 右メニュー210 + 余白）。
# 表示幅（スクロールバーを除く）がこれより狭いと横スクロールが出て、
# 送信ボタンや右メニュー（見ちゃいや・無視登録・タイプ）が画面の外にはみ出す。
# 2026-12-05 に実測: 主要7画面すべて 1100px で収まり、1090px ではみ出した。
PC_MIN_CONTENT_WIDTH = 1100
# 縦スクロールバーの幅が測れないとき（短いページ）に見込む幅。Windows の Chrome は 17px。
_DEFAULT_SCROLLBAR_WIDTH = 17

# PC 版の左メニューの項目名。SP 版の下部メニューと名前が違うものだけ書く。
_PC_NAV_ALIASES = {"プロフ検索": "プロフ一覧検索"}


def is_pc_mode(driver):
  """PC 版 (/app/html/) で操作するなら True、スマホ版 (/sp/app/html/) なら False。

  UA で決める（--user-agent はブラウザ全体に効くので、セッションごとに覚えておく）。
  """
  sid = getattr(driver, "session_id", None)
  if sid in _pc_mode_cache:
    return _pc_mode_cache[sid]
  try:
    ua = driver.execute_script("return navigator.userAgent;") or ""
  except Exception:
    return True  # 判定できないときは PC 版として扱う（次回もう一度調べる）
  pc = not _MOBILE_UA_RE.search(ua)
  _pc_mode_cache[sid] = pc
  return pc


def hm_url(driver, page):
  """ページ名（例: "mbmenu.php"）を、今の UA に合う版の URL にする。"""
  prefix = "/app/html/" if is_pc_mode(driver) else "/sp/app/html/"
  return HM_ORIGIN + prefix + page.lstrip("/")


def ensure_min_window_width(driver, min_width=PC_MIN_CONTENT_WIDTH):
  """PC 版が横スクロールなしで収まるよう、ウィンドウの幅を足りない分だけ広げる。

  bat の --window-size は OS の枠やスクロールバーの幅を見込んだ概算なので、
  実際の表示幅を測って確かめる。スマホ版のときは何もしない。
  戻り値: 幅が足りていれば True（広げて足りた場合も True）
  """
  if not is_pc_mode(driver):
    return True
  for _ in range(3):
    try:
      inner, client, scroll_h, inner_h = driver.execute_script(
        "const de=document.documentElement;"
        "return [innerWidth, de.clientWidth, de.scrollHeight, innerHeight];")
      # 縦スクロールバーの分も見込む（短いページでは今は出ていなくても、長いページで出る）
      sbw = inner - client
      if sbw <= 0 and scroll_h <= inner_h:
        sbw = _DEFAULT_SCROLLBAR_WIDTH
      need = min_width + max(0, sbw)
      if inner >= need:
        return True
      win = driver.execute_cdp_cmd("Browser.getWindowForTarget", {})
      state = (win.get("bounds") or {}).get("windowState", "normal")
      if state != "normal":
        print(f"[happy] 表示幅が{inner}px（必要{need}px）ですが、ウィンドウが{state}のため幅を変えられません")
        return False
      new_w = win["bounds"]["width"] + (need - inner)
      print(f"[happy] 表示幅が{inner}px で PC 版（{min_width}px）が収まらないため、ウィンドウ幅を {new_w}px に広げます")
      driver.execute_cdp_cmd("Browser.setWindowBounds", {
        "windowId": win["windowId"], "bounds": {"width": new_w}})
      # ページの innerWidth に反映されるまで1秒以上かかることがある（Mac で実測）。
      # 反映前に測り直すと、さらに広げて行き過ぎるので変わるまで待つ。
      for _ in range(10):
        time.sleep(0.5)
        if (driver.execute_script("return innerWidth;") or 0) != inner:
          break
    except Exception as e:
      print(f"[happy] ウィンドウ幅の確認に失敗: {type(e).__name__}: {e}")
      return False
  return False


def _pc_menu_click_target(a):
  """PC 版の左メニューのリンクで、実際にクリックする要素を返す。

  左メニューは <a> の中に <li> が入った作りで、<a> 自体は大きさ 0×0 になる
  （2026-12-05 に実測）。<a> の中心を押すと外側の <ul> に当たって空振りするので、
  中の文字部分(.ds_top_menu_list_item)を押す（クリックは <a> まで伝わって移動する）。
  """
  items = a.find_elements(By.CLASS_NAME, value="ds_top_menu_list_item")
  return items[0] if items else a


def _wait_until_url(driver, cond, timeout=8.0):
  """クリックしてからページが移るまで待つ。cond(url) が True になれば True。

  クリック直後は前のページの readyState が 'complete' のままなので、
  それだけで判定すると移動が少し遅いだけで「移れなかった」と誤判定する。
  """
  end = time.time() + timeout
  while True:
    try:
      if cond(driver.current_url):
        return True
    except Exception:
      pass
    if time.time() >= end:
      return False
    time.sleep(0.25)


def go_home(driver, wait):
  """トップ（マイメニュー）へ戻る。SP はロゴ、PC は左メニューの「ホーム」を押す。

  戻れたら True。押せなかったときに URL を直接開くことはしない（アドレス欄に
  URL を打ち込む移動は Referer が無く、人の操作に見えないため）。
  """
  def _links():
    if is_pc_mode(driver):
      return [_pc_menu_click_target(a)
              for a in driver.find_elements(By.CSS_SELECTOR, ".pc_left_bar .ds_top_menu_list a")
              if (a.text or "").strip().startswith("ホーム")]
    logo = driver.find_elements(By.CLASS_NAME, value="ds_logo")
    return logo[0].find_elements(By.TAG_NAME, value="a") if logo else []

  try:
    for attempt in range(2):  # 空振りすることがあるので1回だけ押し直す
      links = _links()
      if not links:
        break
      clicked = human_click(driver, links[0])
      arrived = clicked and _wait_until_url(driver, lambda u: "mbmenu.php" in u)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      if arrived:
        time.sleep(random.uniform(0.4, 1.0))
        return True
      time.sleep(random.uniform(0.8, 1.6))
  except Exception as e:
    print(f"トップへ戻るクリックに失敗: {type(e).__name__}: {e}")
  print("トップへクリックで戻れませんでした（URL を直接開くことはしません）")
  return False


def _pc_right_link(driver, href_part):
  """PC 版の右メニューから、href に href_part を含む表示中のリンクを返す。無ければ None。"""
  for a in driver.find_elements(By.CSS_SELECTOR, f".pc_right_bar a[href*='{href_part}']"):
    try:
      if a.is_displayed():
        return a
    except StaleElementReferenceException:
      continue
  return None


def register_mityaiya(driver, wait, name=""):
  """メッセージ詳細ページで、表示中の相手を「見ちゃいや」に登録する。登録できたら True。

  SP: 入力欄の ＋ → メニューの「見ちゃいや」 → 登録画面の「登録」
  PC: 右メニューの「見ちゃいや」 → 登録画面の「登録」
      （PC 版には ＋ ボタンが無く、メニューは右側に最初から出ている）
  登録画面の「登録」ボタン(input__form__action__button__send)は両方共通。
  """
  try:
    if is_pc_mode(driver):
      link = _pc_right_link(driver, "no_watch_register.php")
      if link is None:
        print(f"  [{name}] 見ちゃいや: 右メニューにリンクがありません")
        return False
      print(f"  [{name}] みちゃいや登録")
      human_click(driver, link)
    else:
      plus_icon_parent = driver.find_elements(By.CLASS_NAME, value="message__form__action")
      if not plus_icon_parent:
        return False
      plus_icon = plus_icon_parent[0].find_elements(By.CLASS_NAME, value="icon-message_plus")
      if not plus_icon:
        return False
      human_click(driver, plus_icon[0])
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
      mityaiya = None
      for c_m in driver.find_elements(By.CLASS_NAME, value="ds_message_txt_media_text"):
        txt = (driver.execute_script("return arguments[0].textContent;", c_m) or c_m.text or "").strip()
        if txt == "見ちゃいや":
          mityaiya = c_m
          break
      if not mityaiya:
        return False
      print(f"  [{name}] みちゃいや登録")
      human_click(driver, mityaiya)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    mityaiya_send = [b for b in driver.find_elements(By.CLASS_NAME, value="input__form__action__button__send")
                     if b.is_displayed()]
    if not mityaiya_send:
      print(f"  [{name}] 見ちゃいや: 登録ボタンが見つかりません")
      return False
    human_click(driver, mityaiya_send[0])
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
    print(f"  [{name}] みちゃいや送信完了")
    return True
  except Exception as e:
    print(f"  [{name}] みちゃいやエラー: {e}")
    print(traceback.format_exc())
    return False


def regist_ignore_user(driver, wait, user_name=""):
  """メッセージのやりとり画面で、表示中の相手を「無視」に登録する。

  手順（9222 で実機確認）:
    入力欄の左下にある ＋ ボタン(#ds_js_media_display_btn) を押す
      → 開いたメニューの「無視登録」を押す
      → 確認画面が出れば確定する
  メッセージ詳細ページには btn-other が無いので、
  プロフィール画面用の導線は使えない。
  PC 版は ＋ ボタンが無く、右メニューの「無視登録」(deny_register.php) から
  登録画面へ進み「登録」(input__form__action__button__pink) を押す。
  右メニューはプロフィール画面にもあるので、PC 版ならプロフィール画面でも使える。
  戻り値: 登録できたら True
  """
  if is_pc_mode(driver):
    try:
      link = _pc_right_link(driver, "deny_register.php")
      if link is None:
        print(f"無視登録: 右メニューにリンクがありません {user_name}")
        return False
      human_click(driver, link)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(random.uniform(1.0, 2.0))
      btns = [b for b in driver.find_elements(By.CLASS_NAME, value="input__form__action__button__pink")
              if b.is_displayed()]
      if not btns:
        print(f"無視登録: 登録ボタンが見つかりません {user_name}")
        return False
      human_click(driver, btns[0])
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(random.uniform(1.0, 2.0))
      print(f"🚫無視登録しました {user_name}")
      return True
    except Exception as e:
      print(f"無視登録に失敗 {user_name}: {type(e).__name__}: {e}")
      return False
  try:
    def _find_ignore_item():
      for el in driver.find_elements(By.CLASS_NAME, value="ds_message_txt_media_item"):
        try:
          if "無視登録" in (el.text or "") and el.is_displayed():
            return el
        except Exception:
          continue
      return None

    # ＋ボタンのクリックは空振りすることがあるので、メニューが開くまで押し直す
    target = None
    for attempt in range(1, 4):
      plus = driver.find_elements(By.ID, value="ds_js_media_display_btn")
      if not plus:
        print(f"無視登録: ＋ボタンが見つかりません {user_name}")
        return False
      human_click(driver, plus[0])
      time.sleep(random.uniform(1.0, 1.8))
      target = _find_ignore_item()
      if target is not None:
        break
      print(f"無視登録: メニューが開かないため再試行します({attempt}/3) {user_name}")
      time.sleep(random.uniform(0.6, 1.2))
    if target is None:
      print(f"無視登録: メニューに「無視登録」がありません {user_name}")
      return False
    human_click(driver, target)
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(random.uniform(1.0, 2.0))
    # 確認画面やダイアログが出る場合は確定する
    for _ in range(2):
      confirm = driver.execute_script("""
        const words = /無視|登録|はい|OK|実行/;
        const els = [...document.querySelectorAll(
          'button, a.ds_round_btn, .input__form__action__button__pink, .modal-confirm')];
        return els.find(e => e.offsetParent !== null
          && words.test((e.textContent || e.value || '').trim())
          && !/キャンセル|やめる|戻る|解除/.test(e.textContent || '')) || null;
      """)
      if not confirm:
        break
      human_click(driver, confirm)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(random.uniform(1.0, 2.0))
    print(f"🚫無視登録しました {user_name}")
    return True
  except Exception as e:
    print(f"無視登録に失敗 {user_name}: {type(e).__name__}: {e}")
    return False

# 元のメソッドを退避
_original_find_element = WebDriver.find_element
_original_find_elements = WebDriver.find_elements
_original_we_find_element = WebElement.find_element
_original_we_find_elements = WebElement.find_elements

def _fix_locator(by, value):
    """
    Appium + Android Chrome で invalid locator になりがちなパターンを
    CSS セレクタなどに変換する
    """
    # CLASS_NAME → CSS
    if by == By.CLASS_NAME:
        # "warning screen" みたいにスペース区切りの場合、
        # class="warning screen" → .warning.screen に変換
        classes = value.split()
        css = "." + ".".join(classes)
        return By.CSS_SELECTOR, css

    # ID → CSS
    if by == By.ID:
        return By.CSS_SELECTOR, f"#{value}"

    # NAME → CSS
    if by == By.NAME:
        return By.CSS_SELECTOR, f'[name="{value}"]'

    # 他はそのまま
    return by, value


def _patched_find_element(self, by=By.ID, value=None):
    try:
        return _original_find_element(self, by, value)
    except InvalidArgumentException:
        new_by, new_value = _fix_locator(by, value)
        if (new_by, new_value) == (by, value):
            # 変換できないならそのまま投げ直す
            raise
        # 変換したロケータでもう一度トライ
        return _original_find_element(self, new_by, new_value)


def _patched_find_elements(self, by=By.ID, value=None):
    try:
        return _original_find_elements(self, by, value)
    except InvalidArgumentException:
        new_by, new_value = _fix_locator(by, value)
        if (new_by, new_value) == (by, value):
            raise
        return _original_find_elements(self, new_by, new_value)

def _patched_we_find_element(self, by=By.ID, value=None):
    try:
        return _original_we_find_element(self, by, value)
    except InvalidArgumentException:
        new_by, new_value = _fix_locator(by, value)
        if (new_by, new_value) == (by, value):
            raise
        return _original_we_find_element(self, new_by, new_value)


def _patched_we_find_elements(self, by=By.ID, value=None):
    try:
        return _original_we_find_elements(self, by, value)
    except InvalidArgumentException:
        new_by, new_value = _fix_locator(by, value)
        if (new_by, new_value) == (by, value):
            raise
        return _original_we_find_elements(self, new_by, new_value)

# WebDriver をモンキーパッチ
WebDriver.find_element = _patched_find_element
WebDriver.find_elements = _patched_find_elements
WebElement.find_element = _patched_we_find_element
WebElement.find_elements = _patched_we_find_elements


# 警告画面
def catch_warning_screen(driver):
  wait = WebDriverWait(driver, 15)
  anno = driver.find_elements(By.CLASS_NAME, value="anno")
  warning = driver.find_elements(By.CLASS_NAME, value="warning screen")
  dialog = driver.find_elements(By.ID, value="_information_dialog")
  dialog2 = driver.find_elements(By.ID, value="_information_dialog")
  dialog3 = driver.find_elements(By.ID, value="information__dialog")
  remodal_image = driver.find_elements(By.CLASS_NAME, value="remodal-image")
  remodal_wrapper = driver.find_elements(By.CLASS_NAME, value="remodal-wrapper")
  remodal = driver.find_elements(By.CLASS_NAME, value="remodal")
  loader = driver.find_elements(By.CLASS_NAME, "loader")
  # loaderが表示されている場合は待機
  loader_cnt = 0
  while loader and loader[0].is_displayed():
    print("loaderが表示されています")      
    time.sleep(2)
    loader = driver.find_elements(By.CLASS_NAME, "loader")
    loader_cnt += 1
    if loader_cnt > 5:
      break
  if len(remodal):
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="modal-cancel")
    print(len(modal_cancel))
    if len(modal_cancel):
      modal_cancel[0].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      # print("ボタンを押して10秒待機します")
      time.sleep(1)
      # print("待機しました")
      swiper_button = driver.find_elements(By.CLASS_NAME, value="swiper-button-next")
      if len(swiper_button):
        human_click(driver, swiper_button[0])
        time.sleep(1)
  ds_t_center = driver.find_elements(By.CLASS_NAME, value="ds_t_center")
  if len(ds_t_center):
    if "警告" in ds_t_center[0].text:
      ds_round_btn = driver.find_elements(By.CLASS_NAME, value="ds_round_btn")
      ds_round_btn[0].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1.5)
  re_login_button_elem = driver.find_elements(By.CLASS_NAME, value="ds_pt5p")
  if len(re_login_button_elem):
    if "ログインへ" in re_login_button_elem[0].text:
      re_login_button = re_login_button_elem[0].find_elements(By.TAG_NAME, value="a")
      re_login_button[0].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1.5)
  if len(dialog):
    if "この登録は利用できません" in dialog[0].text:
      return "この登録は利用できません"
  if len(dialog3):
    if "この登録は利用できません" in dialog3[0].text:
      return "この登録は利用できません"
  warinig_cnt =0
  while len(warning) or len(anno) or len(dialog) or len(dialog2) or len(dialog3) or len(remodal_image) or len(remodal_wrapper):
    driver.refresh()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    warning = driver.find_elements(By.CLASS_NAME, value="warning screen")
    anno = driver.find_elements(By.CLASS_NAME, value="anno")
    dialog = driver.find_elements(By.ID, value="_information_dialog")
    dialog2 = driver.find_elements(By.ID, value="information__dialog")
    remodal = driver.find_elements(By.CLASS_NAME, value="remodal-image")
    remodal_wrapper = driver.find_elements(By.CLASS_NAME, value="remodal-wrapper")
    warinig_cnt += 1
    if warinig_cnt > 2:
       return "警告画面が出ている可能性があります"
  acceptance = driver.find_elements(By.CLASS_NAME, value="ds_round_btn")
  if len(acceptance):
    # print(acceptance[0].text)
    if acceptance[0].text == "承諾":
      acceptance[0].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
      print("警告画面に承諾しました。一度ログアウトします")
  # ds_main_header_text
  some_erorr = driver.find_elements(By.CLASS_NAME, value="ds_main_header_text")
  if len(some_erorr):
    if 'ログインできません' in some_erorr[0].text:
      return "ログインできませんでした"
  return False

def _get_detail_partner_name(driver):
  """メッセージ詳細ページのヘッダから、開いている相手の表示名を返す。

  一覧から取った名前は遷移がずれると別人のものになるため、
  送信直前にこちらで取り直す。取れなければ None（呼び出し元は
  一覧の名前をそのまま使う）。
  """
  try:
    name = driver.execute_script("""
      const NG = /^(戻る|メッセージ|ホーム|マイページ|プロフ検索|募集|タイプ|OFF|ON)$/;
      const clean = (s) => (s || '').replace(/\\s+/g, ' ').trim();

      // 1) 「○○さんのプロフィール」（本文冒頭に出る。最も確実）
      //    実体は <p class="transit_profile_link">。タグに依存しないよう
      //    末端要素を総当たりで見る。
      for (const el of document.querySelectorAll('.transit_profile_link, a, p, span, div')) {
        if (el.children.length) continue;          // 末端だけ見る
        const m = clean(el.textContent).match(/^(.+?)さんのプロフィール$/);
        if (m && m[1] && m[1].length <= 30) return m[1];
      }
      // 2) 入力欄の「○○さんへメッセージ入力」（value / placeholder に入る）。
      //    プロフィールリンクが無いやりとりでも、入力欄は必ずある。
      for (const el of document.querySelectorAll('input, textarea')) {
        for (const v of [el.value, el.placeholder, el.title]) {
          const m = clean(v).match(/^(.+?)さんへ/);
          if (m && m[1] && m[1].length <= 30) return m[1];
        }
      }
      // 3) ヘッダ。「戻る / 名前 / OFF」の並びなので、戻る以外の末端テキスト
      const head = document.querySelector('#ds_header, header');
      if (head) {
        const texts = [...head.querySelectorAll('*')]
          .filter(e => !e.children.length)
          .map(e => clean(e.textContent))
          .filter(t => t && t.length <= 30 && !NG.test(t));
        if (texts.length) return texts[0];
      }
      return null;
    """)
    if not name:
      return None
    name = str(name).strip()
    # 「OFF」等のトグル文字が混ざることがあるので末尾を削る
    name = re.sub(r'\s*(OFF|ON)\s*$', '', name).strip()
    return name or None
  except Exception:
    return None


def _detail_exchange_info(driver):
  """メッセージ詳細ページから (相手ID, やり取り成立か) を返す。

  やり取り成立 = こちらが送ったメッセージより後に、相手からの受信メッセージがある
  （こちらの送信に一度でも返信している）。相手から先に来ただけのスレッドは不成立。
  相手IDは「○○さんのプロフィール」リンク（profile_detail.php?tid=）から取る。
  取れなければ None（呼び出し元は表示名で代用する）。
  """
  try:
    info = driver.execute_script("""
      const seq = [...document.querySelectorAll('.message__block')].map(b =>
        b.classList.contains('message__block--send') ? 'S' :
        (b.classList.contains('message__block--receive') ? 'R' : '')).join('');
      const firstSend = seq.indexOf('S');
      const replied = firstSend >= 0 && seq.lastIndexOf('R') > firstSend;
      let tid = null;
      for (const a of document.querySelectorAll('a[href*="profile_detail.php"]')) {
        const m = (a.getAttribute('href') || '').match(/[?&]tid=(\\d+)/);
        if (m) { tid = m[1]; break; }
      }
      return {replied: replied, tid: tid};
    """) or {}
    return info.get("tid"), bool(info.get("replied"))
  except Exception:
    return None, False


def _last_block_side(driver):
  """スレッドの一番新しいメッセージが、こちらの送信なら "S"、相手からなら "R"。

  分からないとき（メッセージが1件も無い等）は None。
  """
  try:
    return driver.execute_script("""
      const blocks = [...document.querySelectorAll('.message__block')].filter(b =>
        b.classList.contains('message__block--send') || b.classList.contains('message__block--receive'));
      if (!blocks.length) return null;
      return blocks[blocks.length - 1].classList.contains('message__block--send') ? 'S' : 'R';
    """)
  except Exception:
    return None


def _send_block_count(driver):
  """詳細ページに表示されている、こちらの送信メッセージの数（取れなければ None）。"""
  try:
    return driver.execute_script(
      "return document.querySelectorAll('.message__block--send').length;")
  except Exception:
    return None


def _received_texts(driver):
  """詳細ページに表示されている受信メッセージの本文を、上から順に返す。

  時刻などが混ざらないよう本文要素（--male）を優先し、無ければ吹き出し全体を使う。
  SP では .text が空になることがあるので textContent で読む。
  """
  return driver.execute_script("""
    return [...document.querySelectorAll('.message__block--receive')].map(b => {
      const body = b.querySelector('.message__block__body__text--male');
      return ((body || b).textContent || '').trim();
    });
  """) or []


def _replies_arrived_while_open(driver, texts_at_open):
  """詳細ページを開いてから届いた受信メッセージの本文を返す（無ければ空リスト）。

  詳細ページを開いている間（送信後の反映待ちリロードや画像送信の最中）に
  相手が返信すると、こちらのページに表示された時点で既読になる。
  既読になったメッセージは未読一覧に二度と出てこないので、
  ここで拾わないと通知も返信もされずに埋もれる。
  （実例: 2通目を送った同じ分に届いた「おけです！」が通知されなかった）

  古いメッセージがページから押し出される場合に備えて、件数の差ではなく
  「開いた時点の末尾」と「今の先頭」が重なる位置を探して、その後ろを新着とみなす。
  """
  try:
    now_texts = _received_texts(driver)
  except Exception:
    return []
  norm = lambda xs: [func.normalize_text(x) for x in xs]
  old, now = norm(texts_at_open or []), norm(now_texts)
  if not old:
    return now_texts
  for k in range(min(len(old), len(now)), 0, -1):
    if old[-k:] == now[:k]:
      return now_texts[k:]
  # 開いた時点の受信が1件も見当たらない（詳細ページから移動済みなど）ときは
  # 判断できないので、誤通知しないよう何も返さない
  return []


def _notify_replies_arrived_while_open(driver, texts_at_open, name, login_id, password, user_name, return_list):
  """詳細ページを開いている間に届いた返信があれば、通知リスト return_list に積む。"""
  if texts_at_open is None:
    return  # 開いた時点を記録できていないので比べられない
  new_replies = _replies_arrived_while_open(driver, texts_at_open)
  if not new_replies:
    return
  print(f"  [{name}] 処理中に {user_name} から返信が届きました（{len(new_replies)}件）→ 通知します")
  quoted = "\n".join(f"{user_name}「{t}」" for t in new_replies)
  return_list.append(
    f"{name}happymail,{login_id}:{password}\n{quoted}\n"
    "【こちらの送信中に届いたため既読になっています。自動返信はしていません】")


def close_open_modal(driver, wait=None):
  """開いているモーダル(remodal)を閉じる。

  タイプ送信の確認モーダルなどが開いたままだと、後続のクリックが
  「element click intercepted ... remodal-wrapper」で失敗する。
  catch_warning_screen は要素の存在だけを見ており、非表示のモーダルも
  DOM に常駐するため判定できないので、表示中のものだけをここで閉じる。
  戻り値: 閉じたら True
  """
  try:
    opened = driver.find_elements(By.CSS_SELECTOR, ".remodal-wrapper.remodal-is-opened")
    opened = [e for e in opened if e.is_displayed()]
    if not opened:
      return False
    print("開いたままのモーダルを閉じます")
    # 閉じるボタンがあれば実クリックで閉じる
    for sel in (".remodal-close", ".modal-cancel", ".modal-confirm"):
      btns = [b for b in driver.find_elements(By.CSS_SELECTOR, sel) if b.is_displayed()]
      if btns:
        human_click(driver, btns[0])
        time.sleep(random.uniform(0.4, 0.9))
        break
    else:
      # 閉じるボタンが見つからなければ Escape キー（これも実入力）
      driver.execute_cdp_cmd("Input.dispatchKeyEvent", {
        "type": "keyDown", "key": "Escape", "code": "Escape",
        "windowsVirtualKeyCode": 27})
      driver.execute_cdp_cmd("Input.dispatchKeyEvent", {
        "type": "keyUp", "key": "Escape", "code": "Escape",
        "windowsVirtualKeyCode": 27})
      time.sleep(random.uniform(0.4, 0.9))
    # まだ開いていればページを開き直して確実に消す
    still = [e for e in driver.find_elements(
      By.CSS_SELECTOR, ".remodal-wrapper.remodal-is-opened") if e.is_displayed()]
    if still:
      print("モーダルが閉じないためページを再読み込みします")
      driver.refresh()
      if wait:
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1.2)
    return True
  except Exception as e:
    print(f"[close_open_modal] {type(e).__name__}: {e}")
    return False


def _nav_item_click_pc(nav_name, driver, wait, check_new=True):
  """PC 版の左メニュー(.pc_left_bar)で nav_name の項目へ移動する。

  戻り値は nav_item_click と同じ（True / False / "新着メールなし"）。
  新着メッセージは「メッセージ」項目の赤丸(.ds_top_menu_red_circle)で判定する。
  赤丸はサーバーが最初から HTML に入れている（2026-12-05 に生 HTML で確認）。
  check_new=False なら赤丸を見ずに移動する（処理後に一覧へ戻るとき用）。
  クリックで移動できなかったときは False（URL を直接開くことはしない）。
  """
  label = _PC_NAV_ALIASES.get(nav_name, nav_name)

  def _find():
    for a in driver.find_elements(By.CSS_SELECTOR, ".pc_left_bar .ds_top_menu_list a"):
      try:
        item = a.find_elements(By.CLASS_NAME, value="ds_top_menu_list_item")
        text = ((item[0].text if item else a.text) or "").strip()
      except StaleElementReferenceException:
        continue
      # 「タイプ N」のように赤丸の文字が後ろに付くので前方一致で照合する
      if text.startswith(label):
        return a
    return None

  link = _find()
  if link is None:
    print(f"左メニューの「{label}」が見つかりません（このページには左メニューがありません）")
    return False
  if nav_name == "メッセージ" and check_new:
    if not link.find_elements(By.CLASS_NAME, value="ds_top_menu_red_circle"):
      return "新着メールなし"
  target_href = link.get_attribute("href") or ""
  target_path = target_href.split("://", 1)[-1].split("?", 1)[0].split("/", 1)[-1]
  at_target = lambda u: bool(target_path) and target_path in u

  def _click_and_wait(lnk):
    clicked = human_click(driver, _pc_menu_click_target(lnk))
    ok = clicked and _wait_until_url(driver, at_target)
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(random.uniform(1.4, 2.6))
    return ok

  if not _click_and_wait(link):
    # クリックが空振りすることがあるので1回だけ押し直す
    print(f"{label}へ遷移できていないため再クリックします")
    link = _find()
    if link is None or not _click_and_wait(link):
      print(f"{label}へクリックで移動できませんでした（URL を直接開くことはしません）")
      return False
  return True


def nav_item_click(nav_name, driver, wait, check_new=True):
  catch_warning_screen(driver)
  if is_pc_mode(driver):
    return _nav_item_click_pc(nav_name, driver, wait, check_new=check_new)
  nav_list = driver.find_elements(By.ID, value='ds_nav')
  if not len(nav_list):
    driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    nav_list = driver.find_elements(By.ID, value='ds_nav')
    if not len(nav_list):
      print(f"ナビゲーターリストの取得に失敗しました")
      return False
  navs = nav_list[0].find_elements(By.CLASS_NAME, value="ds_nav_item")
  for nav in navs:
    if nav_name in nav.text:
      if nav_name == "メッセージ":
        # nav_link = nav.find_elements(By.TAG_NAME, value="a")
        # driver.execute_script("arguments[0].click();", nav_link[0])
        # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        # time.sleep(2) 
        # break
        new_message = nav.find_elements(By.CLASS_NAME, value="ds_red_circle")
        if check_new and not len(new_message):
          return "新着メールなし"
      nav_link = nav.find_elements(By.TAG_NAME, value="a")
      target_href = nav_link[0].get_attribute("href") or ""
      before_url = driver.current_url
      human_click(driver, nav_link[0])
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
      # クリックが空振りして同じページに留まることがあるため、
      # 遷移を確認して最大2回まで押し直す（それでも駄目なら直接 URL へ）
      for _retry in range(2):
        if driver.current_url != before_url:
          break
        print(f"{nav_name}へ遷移できていないため再クリックします")
        links = driver.find_elements(By.ID, value='ds_nav')
        retry_link = None
        if links:
          for n2 in links[0].find_elements(By.CLASS_NAME, value="ds_nav_item"):
            if nav_name in n2.text:
              a2 = n2.find_elements(By.TAG_NAME, value="a")
              if a2:
                retry_link = a2[0]
              break
        if retry_link is None:
          break
        human_click(driver, retry_link)
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2)
      if driver.current_url == before_url and target_href:
        print(f"{nav_name}へクリックで遷移できないため直接移動します")
        driver.get(target_href)
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1.5)
      if nav_name == "メッセージ":   
        if driver.current_url not in (
            "https://happymail.co.jp/app/html/message_list.php",
            "https://happymail.co.jp/sp/app/html/message_list.php",
        ):    
          catch_warning_screen(driver)
          human_click(driver, nav_link[0])
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)    
        return True
      break
  return False

def login(name, happymail_id, happymail_pass, driver, wait,):
  try:
    # Cookie は全消しせず「セッション系だけ」消す。
    # 全部消すと毎回ログインで __hp__fp（Fingerprint2 の指紋）・LadxSid・_ga 等が
    # 消え、「毎回別ブラウザからログインしている」状態になる（指紋の継続監視と
    # 真逆で BAN 判定の強い材料）。指紋・追跡系は温存する。
    _KEEP_COOKIES = {"__hp__fp", "_ga", "_gid", "__lt__cid", "_im_vid"}
    try:
      for c in driver.get_cookies():
        if c["name"] not in _KEEP_COOKIES:
          try:
            driver.delete_cookie(c["name"])
          except Exception:
            pass
    except Exception as e:
      print(f"[login] Cookie整理に失敗（そのまま続行）: {type(e).__name__}: {e}")
    driver.get("https://happymail.jp/login/")
    # loaderが消えるのを待つ
    WebDriverWait(driver, 10).until(
      EC.invisibility_of_element_located((By.CLASS_NAME, "loader"))
    )
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    wait_time = random.uniform(1.5, 4)
    time.sleep(1.5)
    if "https://happymail.jp/" == driver.current_url:
      # ds_gree_botton
      ds_gree_botton = driver.find_elements(By.CLASS_NAME, value="ds_gree_botton")
      ds_gree_botton[0].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1.5)
    re_login_button_elem = driver.find_elements(By.CLASS_NAME, value="ds_pt5p")
    if len(re_login_button_elem):
      if "ログインへ" in re_login_button_elem[0].text:
        re_login_button = re_login_button_elem.find_elements(By.TAG_NAME, value="a")
        re_login_button[0].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1.5)
    id_form = driver.find_element(By.ID, value="TelNo") 
    id_form.send_keys(happymail_id)
    pass_form = driver.find_element(By.ID, value="TelPass")
    pass_form.send_keys(happymail_pass)
    time.sleep(wait_time)
    send_form = driver.find_element(By.ID, value="login_btn")
    send_form.click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    login_judge_flug = driver.find_elements(By.ID, value="ds_header")
    if not len(login_judge_flug):
      print("reCAPTCHA認証中。。。")
      login_url = "https://happymail.jp/login/"
      site_key = "6Lctr88qAAAAAJtvi_1IhWBSdmMcV8k23_lb63xf"
      API_KEY = "1bc4af1c018d3882d89bae813594befb"  
      solver = TwoCaptcha(API_KEY)
      try:
        result = solver.recaptcha(
          sitekey=site_key,
          url=login_url,
          invisible=1)
      except Exception as e:
        sys.exit(e)
      else:
        # print('solved: ' + str(result))
        print("reCAPTCHA認証に成功しました")
        g_recaptcha_response = driver.find_elements(By.ID, value="g-recaptcha-response")    
        # print(len(g_recaptcha_response))
        # print('===========')
        if len(g_recaptcha_response):
          try:
            driver.execute_script("""
                let recaptchaInput = document.getElementById("g-recaptcha-response");
                recaptchaInput.style.display = "block"; // 一時的に表示
                recaptchaInput.value = arguments[0]; // 値をセット
                recaptchaInput.style.display = "none"; // 再度非表示

                // grecaptcha を強制実行
                if (typeof(grecaptcha) !== 'undefined') {
                    let recaptchaResponse = recaptchaInput.value;
                    grecaptcha.getResponse = function() { return recaptchaResponse; };
                    document.querySelector('form').submit();
                }
            """, result["code"])
          except Exception as e:
              print(f"❌ reCAPTCHA の解決に失敗: {e}")
    # 指紋 Cookie の確認: __hp__fp が無いと fprint() がこのブラウザで未実行の証拠。
    # ban_risk のスコアリングにも載るので、ここでログへ残す。
    try:
      _has_fp = driver.execute_script(
        "return document.cookie.split(';').some(c => c.trim().startsWith('__hp__fp='));")
      if not _has_fp:
        print(f"[login] ⚠️ {name}: __hp__fp 指紋Cookieが未生成（fprint() 未実行の可能性）")
    except Exception:
      pass
    return False
  except Exception as e:  
    print(f"ログインに失敗しました")
    print(traceback.format_exc())
    return f"ログインに失敗しました"

def check_top_image(name, driver, wait):
  nav_item_click("マイページ", driver, wait)
  # 名前チェック
  name_ele = driver.find_elements(By.CLASS_NAME, value="ds_mypage_name")
  if len(name_ele):
    if name != name_ele[0].text:
      print(f"{name}のブラウザが{name_ele[0].text}になっています")
      return f"{name}のブラウザが{name_ele[0].text}になっています"
  else:
    print(f"{name}の名前チェックでds_mypage_name要素が見つかりません")
    print(driver.current_url)
  # 画像チェック　
  top_img_element = driver.find_elements(By.CLASS_NAME, value="ds_mypage_user_image")
  if len(top_img_element):
    top_img = top_img_element[0].get_attribute("style")
    if "noimage" in top_img:
      print(f"{name}のトップ画の設定がNoImageです")
      return f"ハッピーメール{name}のトップ画の設定がNoImageです"
  return False
    

def start_the_drivers_login(mail_info, happymail_list, headless, base_path, tab):
  drivers = {}
  try:
    # driver起動,ログイン
    # mohu = 0
    for i in happymail_list:
      
      # mohu += 1
      # if mohu > 4:
      #   continue
      # if  i["name"] != "ゆっこ":
      #   continue
      
      print("変更前:", func.get_current_ip())
      func.change_tor_ip()
      print("変更後:", func.get_current_ip())
      profile_path = os.path.join(base_path, i["name"])
      if os.path.exists(profile_path):
        shutil.rmtree(profile_path)  # フォルダごと削除
        os.makedirs(profile_path, exist_ok=True)
      # iPhone14
      user_agent = "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/537.36 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/537.36"
      driver,wait = func.get_multi_driver(profile_path, headless, user_agent)
      login_flug = login(i["name"], i["login_id"], i["password"], driver, wait)
      if login_flug:
        # print(f"{i['name']} {login_flug}")
        if mail_info:
          title = "メッセージ"
          text = f"ハッピーメール {i['name']}:{i['login_id']}:{i['password']}:  {login_flug}"
          # メール送信
          if mail_info:
            func.send_mail(text, mail_info, title)
          else:
            print("通知メールの送信に必要な情報が不足しています")
            print(f"{mail_info}")
        driver.quit()
        continue
      warning = catch_warning_screen(driver)
      if warning:
        # print(f"{i['name']} {warning}")
        if mail_info:
          img_path = f"{i['name']}_ban.png"
          driver.save_screenshot(img_path)
          title = "メッセージ"
          text = f"ハッピーメール {i['name']}:{i['login_id']}:{i['password']}:  {warning}"
          # メール送信
          if mail_info:
            func.send_mail(text, mail_info, title, img_path)
          else:
            print("通知メールの送信に必要な情報が不足しています")
            print(f"{mail_info}")
        
        driver.quit()
        continue
      else:
        print(f"{i['name']}のログインに成功しました")
      # タブを追加する
      # if tab:
      #   driver.execute_script("window.open('https://happymail.co.jp/sp/app/html/mbmenu.php', '_blank');")
      #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      #   time.sleep(1)
      drivers[i["name"]] = {"name":i["name"], "login_id":i["login_id"], "password":i["password"], "post_title":i["post_title"], "post_contents":i["post_contents"],"driver": driver, "wait": wait, "fst_message": i["fst_message"], "return_foot_message":i["return_foot_message"], "conditions_message":i["second_message"], "mail_img":i["chara_image"], "post_return_message":i["post_return_message"],}
    time.sleep(1)
    return drivers
  except KeyboardInterrupt:
    # Ctrl+C が押された場合
    print("ログイン中にプログラムが Ctrl+C により中断qされました。")
    func.close_all_drivers(drivers)
  except Exception as e:
    # 予期しないエラーが発生した場合
    print("ログイン中〜〜〜〜〜〜〜〜〜〜〜〜〜〜")
    func.close_all_drivers(drivers)
    print("エラーが発生しました:", e)
    traceback.print_exc()
  
def multidrivers_checkmail(name, driver, wait, login_id, password, return_foot_message, fst_message, post_return_message, second_message, conditions_message, confirmation_mail, mail_img, gmail_address, gmail_password, return_check_cnt, android,  chara_prompt, post_title="", stats=None, exchange_users=None):
    """stats に dict を渡すと、進捗報告用に件数を足し込む
    （check_first / check_second / gmail_condition / check_more / ng_skip と、
    最後に処理したメールの到着時刻 check_date）。

    exchange_users に set を渡すと、開いた新着が「こちらの送信への返信」だった相手を
    相手ID（取れなければ "name:表示名"）で追加する（BANリスクスコアのやり取り人数用）。"""
    def _count(key):
      if stats is not None:
        stats[key] = stats.get(key, 0) + 1

    return_list = []
    new_mail_cnt = 0
    loop_cnt = 0
    opened_links = set()  # この回で開いたスレッド（古い一覧から開き直さないため）
    # 毎回「トップ → メッセージ」の同じ順路にしない。左メニューはどのページにもあるので、
    # 今のページからそのまま「メッセージ」へ行くこともある（URL を直接開く移動はしない）。
    if "mbmenu.php" not in driver.current_url and random.random() < 0.4:
      go_home(driver, wait)
      time.sleep(random.uniform(0.7, 2.0))

    ban_flug = catch_warning_screen(driver)
    if isinstance(ban_flug, str) and "利用できません" in ban_flug:
      return "この登録は利用できません"
    new_message_flug = nav_item_click("メッセージ", driver, wait)
    # print(f"新着メールフラグ: {new_message_flug}")
    if new_message_flug == "新着メールなし":
      return
    if not new_message_flug:
      print(f"  [{name}] メッセージ一覧に移動できないため、メールチェックをやめます")
      return
    else:  
    # 新着があった
    # if True:
      #  未読のみ表示
      catch_warning_screen(driver)
      only_new_message = driver.find_elements(By.CLASS_NAME, value="ds_message_tab_item")[1]
      # only_new_message = driver.find_elements(By.CLASS_NAME, value="ds_message_tab_item")[2] #未返信
      # 生の .click() は isTrusted:false なので CDP クリックに統一
      human_click(driver, only_new_message)
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      new_mail = driver.find_elements(By.CLASS_NAME, value="ds_message_list_mini") 
      print(f"新着メール数:{len(new_mail)} ")
      if not len(new_mail):
        list_load = driver.find_elements(By.ID, value="load_bL")
        if len(list_load):
          human_click(driver, list_load[0])
        time.sleep(2)
      #新着がある間はループ
      while len(new_mail):
      # while True:
        if new_mail_cnt >= len(new_mail):
          break
        date_elems = new_mail[new_mail_cnt].find_elements(By.CLASS_NAME, value="ds_message_date")
        text = date_elems[0].text if date_elems else ""
        now = datetime.now()
        # print(f"メッセージ日時テキスト: {text}")
        arrival_datetime = func.parse_arrival_datetime(text, now)
        if arrival_datetime is None:
            # 取れないときは安全側に倒す（4分経過扱い）
            for_minutes_passed = True
        else:
            elapsed_time = now - arrival_datetime
            # print(f"メール到着からの経過時間{elapsed_time}")
            for_minutes_passed = elapsed_time >= timedelta(minutes=4)
        # if True:
        if for_minutes_passed:
          print("4分以上経過しているメッセージあり")
          if stats is not None and arrival_datetime is not None:
            prev = stats.get("check_date")
            if prev is None or arrival_datetime > prev:
              stats["check_date"] = arrival_datetime
          user_name = new_mail[new_mail_cnt].find_element(By.CLASS_NAME, value="ds_message_name__item").text
          # 年齢チェック
          user_age = new_mail[new_mail_cnt].find_element(By.CLASS_NAME, value="ds_message_pref")
          # print(f"年齢チェック {user_age.text} {user_name}")
          # if not re.search(r"20代|18.?19", user_age.text):
          #   print("年齢が１０〜２０代ではないユーザー　AIで返信します") 
          #   print(f"{user_name} {user_age.text}")
          #   chat_ai_flug = True
          # else:
          #   print("年齢が10代〜20代のユーザー 定型分送信")
          #   chat_ai_flug = False
          chat_ai_flug = False
          # <li> を押すと中のチェックボックスに当たって遷移しないことがあるので、
          # 子要素の <a class="dtl-btn">（PC 版は行全体を覆うリンク）をマウスで押す
          mail_link = new_mail[new_mail_cnt].find_elements(By.CSS_SELECTOR, 'a.dtl-btn')
          href = mail_link[0].get_attribute('href') if mail_link else None
          # 「戻る」で一覧に戻ると、送信前の古い一覧（未読のまま）が出ることがあり、
          # 処理したばかりのスレッドをもう一度開いて2通目を二重に送っていた
          # （実例: なおくんへ同じ2通目が 06:54 に2回）。この回で開いたものは開かずに飛ばす。
          if href and href in opened_links:
            print(f"  [{name}] {user_name} はこの回で処理済みのため飛ばします")
            new_mail_cnt += 1
            continue
          if href:
            opened_links.add(href)
          clicked = human_click(driver, mail_link[0] if mail_link else new_mail[new_mail_cnt])
          opened = clicked and _wait_until_url(driver, lambda u: "message_detail" in u, timeout=10)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(2)
          if not opened:
            # URL を直接開くことはしない。一覧に居れば次のメールへ、居なければやめる
            print(f"  [{name}] {user_name} のスレッドをクリックで開けませんでした")
            if "message_list" not in driver.current_url:
              break
            new_mail_cnt += 1
            loop_cnt += 1
            if loop_cnt >= return_check_cnt:
              print("新着メール確認ループ回数上限に達しました")
              break
            continue
          catch_warning_screen(driver)
          # 人間のようにスレッドを読む（開いて→メッセージをスクロールして→返信）。
          # 開封即送信は不自然なので、処理前に一度スクロール＋滞在する。
          try:
            human_scroll(driver, random.randint(1, 2))
          except Exception:
            pass
          time.sleep(random.uniform(1.5, 4.0))
          # 一覧から取った名前は、遷移先がずれると別人のものになる
          # （実際に「秋葉」さんへ「むーちゃま」と呼びかける誤送信が発生）。
          # 詳細ページのヘッダから取り直して、開いている相手の名前を使う。
          detail_name = _get_detail_partner_name(driver)
          if detail_name and detail_name != user_name:
            print(f"  [{name}] 相手名を一覧({user_name})から詳細({detail_name})に補正します")
            user_name = detail_name
          # やり取り人数の集計（NGワードで返信しない相手も、返信してきた事実は数える）
          if exchange_users is not None:
            partner_id, replied = _detail_exchange_info(driver)
            if replied:
              key = partner_id or f"name:{user_name}"
              if key not in exchange_users:
                exchange_users.add(key)
                print(f"  [{name}] やり取りユーザー: {user_name}（本日{len(exchange_users)}人目）")
          # 一番新しいメッセージがこちらの送信なら、相手からの新しいメッセージは無い
          # （古い一覧から開き直した等）。返信も通知もせずに一覧へ戻る。
          if _last_block_side(driver) == "S":
            print(f"  [{name}] {user_name} の最新メッセージはこちらの送信のため、返信・通知しません")
            _back_to_mail_list(driver, wait)
            new_mail = driver.find_elements(By.CLASS_NAME, value="happy_blue_10")
            loop_cnt += 1
            if loop_cnt >= return_check_cnt:
              print("新着メール確認ループ回数上限に達しました")
              break
            continue
          send_message = driver.find_elements(By.CLASS_NAME, value="message__block--send")
          send_me_length = len(send_message)
          received_elem = driver.find_elements(By.CLASS_NAME, "message__block--receive")
          # 開いた時点の受信メッセージ。処理中に届いた返信を後で見分けるのに使う
          try:
            received_texts_at_open = _received_texts(driver)
          except Exception:
            received_texts_at_open = None
          all_received_text = ""
          received_message = ""
          if len(received_elem):
            received_message = received_elem[-1].text
            print(f"受信メッセージ: {received_message}")
            # 全受信メッセージを結合してアドレス検出（過去メッセージにも反応）
            all_received_text = "\n".join(
              ((driver.execute_script("return arguments[0].textContent;", el) or el.text or "").strip())
              for el in received_elem
            )
            # --- NGワード判定 -------------------------------------------
            # 金銭交渉など規約違反を示唆するメッセージに返信すると即 BAN されるため、
            # 返信せずに次のメールへ進む（詳細ページを開いた時点で既読になる）。
            # 2026-11-23 まで相手を無視登録していたが、本人の指示で既読だけにした。
            # 受信メッセージは全件まとめて判定するので、相手がまた送ってきても
            # 自動返信はされず、同じく既読と通知だけになる。
            #
            # ただし2通目以降のやり取り（こちらから返信せず通知メールを送るだけの
            # 段階）は判定しない。その先は人が中身を見て判断する。
            # AI返信(chat_ai_flug)はこちらが文章を送るため、通数に関わらず判定する。
            # 相手から1通目のときは、こちらの送信が2件以上あっても2通目を返すので判定する
            skip_ng_check = (not chat_ai_flug) and send_me_length >= 2 and len(received_elem) >= 2
            if skip_ng_check:
              ng = None
              print(f"  [{name}] やり取り中（{send_me_length}通送信済み）のためNGワード判定はしません")
            else:
              ng = contains_ng_word(all_received_text)
            if ng:
              print(f"🚫受信メッセージにNGワード『{ng}』を検出 → 返信せず既読のみ")
              _count("ng_skip")
              return_list.append(
                f"{name}happymail,{login_id}:{password}\n{user_name}\n"
                f"【NGワード「{ng}」のため返信せず既読のみ】\n{received_message}")
              _back_to_mail_list(driver, wait)
              new_mail = driver.find_elements(By.CLASS_NAME, value="ds_message_list_mini")
              new_mail_cnt += 1
              loop_cnt += 1
              if loop_cnt >= return_check_cnt:
                print("新着メール確認ループ回数上限に達しました")
                break
              continue
            email_pattern = r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+'
            email_list = re.findall(email_pattern, all_received_text)
            if email_list:
              if "icloud.com" in all_received_text:
                print("icloud.comが含まれています")
                icloud_text = "メール送ったんですけど、ブロックされちゃって届かないのでこちらのアドレスにお名前添えて送ってもらえますか？\n" + gmail_address
                try:
                  text_area = driver.find_element(By.ID, value="text-message")
                  # CDP で実際の打鍵のように入力する（value 直接代入は Bot 判定されるため）
                  human_type(driver, text_area, icloud_text)
                  print(f"  [{name}] icloud_text 入力済み → 送信")
                  send_mail = driver.find_element(By.ID, value="submitButton")
                  human_sleep(0.6, 1.8)
                  # 送信ボタンは position:fixed のバーの中にあり、ウィンドウが狭いと
                  # 画面外にはみ出して human_click が空振りする。横スクロールしてから押す。
                  scroll_into_view_and_click(driver, send_mail, label=f"[{name}] 送信ボタン")
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(2)
                  # 送信確認: textContent で SP の .text 空問題に対応
                  send_message_clean = func.normalize_text(icloud_text)
                  reload_cnt = 0
                  while reload_cnt < 3:
                    send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                    if send_msg_elem:
                      latest_text = (driver.execute_script("return arguments[0].textContent;", send_msg_elem[-1]) or send_msg_elem[-1].text or "").strip()
                      if func.normalize_text(latest_text) == send_message_clean:
                        print(f"  [{name}] icloud_text 送信完了")
                        break
                    driver.refresh()
                    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                    time.sleep(3)
                    reload_cnt += 1
                  else:
                    print(f"  [{name}] icloud_text 送信確認できず（reload上限）")
                except Exception as e:
                  print(f"  [{name}] icloud_text 送信エラー: {e}")
                  print(traceback.format_exc())
              else:
                for user_address in email_list:
                  user_address = func.normalize_text(user_address)
                  site = "ハッピーメール"
                  try:
                    
                    func.send_conditional(user_name, user_address, gmail_address, gmail_password, conditions_message, site)
                    print(f"{user_name}にアドレス内1stメールを送信しました")
                    _count("gmail_condition")
                  except Exception:
                    print(f"{name} アドレス内1stメールの送信に失敗しました")
                    error = traceback.format_exc()
                    traceback.print_exc()
                    print(f"user_address:{user_address}  gmail_address:{gmail_address} gmail_password:{gmail_password}")
                    print(conditions_message)
                    func.send_error(name, f"アドレス内1stメールの送信に失敗しました\n{user_address}\n {gmail_address}\n {gmail_password}\n\n{error}",
                                          )
                if confirmation_mail:
                  try:
                    text_area = driver.find_element(By.ID, value="text-message")
                    # CDP で実際の打鍵のように入力する（value 直接代入は Bot 判定されるため）
                    human_type(driver, text_area, confirmation_mail)
                    # 送信（画面外で空振りしないよう横スクロールしてから押す）
                    send_mail = driver.find_element(By.ID, value="submitButton")
                    human_sleep(0.6, 1.8)
                    scroll_into_view_and_click(driver, send_mail, label=f"[{name}] 送信ボタン")
                    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                    time.sleep(1.5) 
                    send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                    reload_cnt = 0
                    send_message_clean = func.normalize_text(confirmation_mail)
                    send_text_clean = func.normalize_text(send_msg_elem[-1].text)
                    while send_text_clean != send_message_clean:
                      # print(send_text_clean)
                      # print("~~~~~~~~~~~~~~~~~~~~~")
                      # print(send_message)
                      driver.refresh()
                      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                      time.sleep(5)
                      send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                      reload_cnt += 1
                      if reload_cnt == 3:
                          driver.refresh()
                          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                          time.sleep(1.5)
                          break
                  except Exception:
                    pass
            
              # みちゃいや（SP は ＋ メニュー、PC は右メニューから）
              register_mityaiya(driver, wait, name)
              _notify_replies_arrived_while_open(
                driver, received_texts_at_open, name, login_id, password, user_name, return_list)
              _back_to_mail_list(driver, wait)
              new_mail = driver.find_elements(By.CLASS_NAME, value="happy_blue_10")
              continue
          if len(send_message):
            # print(send_message[-1].get_attribute("outerHTML"))   
            img = send_message[-1].find_elements(By.CLASS_NAME, value="attached_media_link")
            if len(img):
              # print("画像あり")
              send_me_length -= 1
            
            # print(send_message[-2].text)
            # sent_text_element = send_message[-2]
          # script = """
          # var element = arguments[0];

          # // 除外するクラスを持つ子要素を取得
          # var elementsToRemove = element.querySelectorAll('.transit_info, .message__block__body__time');

          # // 一時的に削除
          # elementsToRemove.forEach(el => el.remove());

          # // 要素Aのテキストを取得
          # var textContent = element.textContent.trim();

          # // 削除した子要素を元に戻す
          # elementsToRemove.forEach(el => element.appendChild(el));

          # return textContent;
          # """
          # text_without_children = driver.execute_script(script, sent_text_element) 
          print(f"{send_message} len(send_message)")

          if not chat_ai_flug:
            # 募集経由かを all_received_text + post_title で判定（SPで .text が空の問題を回避）
            from_board = (
              ("募集から送信" in all_received_text)
              or (post_title and post_title in all_received_text)
            )
            # 通知メールを送るのは相手から2通目以降だけ。相手の1通目には2通目(second_message)を返す。
            # こちらの送信数だけで決めると、足跡返しとマッチング返しの両方を送っていた等で
            # 送信が2件以上あるとき、相手の最初の返信で通知していた
            # （実例: ペーさん「一回何万ですか？」が1通目なのに通知された）。
            partner_msg_cnt = len(received_elem)
            first_reply = send_me_length >= 1 and partner_msg_cnt <= 1
            print(f"  [DEBUG {name}] send_me_length={send_me_length} partner_msg_cnt={partner_msg_cnt} from_board={from_board} url={driver.current_url}")
            if send_me_length == 0:
              print(f"  [DEBUG {name}] fst_message 送信ブロックに入りました")
              send_message = fst_message.format(name=user_name)
              if from_board and post_return_message:
                send_message = post_return_message.format(name=user_name)
                print(f"  [{name}] 募集経由 → post_return_message を送信")
              text_area_list = driver.find_elements(By.ID, value="text-message")
              print(f"  [DEBUG {name}] text-message 要素数={len(text_area_list)}")
              if not text_area_list:
                print(f"  [DEBUG {name}] text-message 見つからず、ページ HTML 抜粋: {driver.execute_script('return document.body.innerText;')[:300]!r}")
              # 送信ボタンが画面外で空振りすることがあるため、
              # 入力欄が空になるまで押し直す共通処理を使う。
              # 失敗してもここで continue はしない（このループは末尾で
              # 一覧に戻って new_mail を取り直すまでが1件分の処理なので、
              # 飛ばすと同じメールを延々と処理してしまう）。
              fst_sent = send_message_text(driver, wait, name, send_message)
              if fst_sent:
                _count("check_first")
              else:
                print(f"  [{name}] 1通目の送信に失敗しました: {user_name}")
              # 送信内容が画面に反映されるまでリロードして待つ。
              # send_message_text が送信済みを確認しているので、
              # ここで送信ボタンを押し直すと二重送信になる（以前の android 分岐）。
              # 送れていないなら反映待ちも画像送信もしない（本文なしで画像だけ送らない）。
              send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
              reload_cnt = 0
              send_message_clean = func.normalize_text(send_message)
              while fst_sent and not len(send_msg_elem):
                if reload_cnt >= 3:
                  break
                driver.refresh()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(7 if android else 3)
                send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                reload_cnt += 1

              # 画像があれば送信（本文が送れたときだけ）
              try:
                if mail_img and fst_sent:
                  # 画像データを取得してBase64にエンコード
                  image_response = requests.get(mail_img)
                  image_base64 = base64.b64encode(image_response.content).decode('utf-8')
                  # ローカルに一時的に画像ファイルとして保存
                  image_filename = f"{name}_image.png"
                  with open(image_filename, 'wb') as f:
                      f.write(base64.b64decode(image_base64))
                  # 画像の保存パスを取得
                  image_path = os.path.abspath(image_filename)
                  # 上限つきで待ち、失敗時は確認画面を閉じる（以前は無限ループ）
                  send_media_file(driver, wait, name, image_path)
              except Exception as e:
                print("画像の送信に失敗しました", e)
                print(traceback.format_exc())
            elif send_me_length == 1 or first_reply:
              if send_me_length >= 2:
                print(f"  [{name}] {user_name} から1通目の返信（こちらは{send_me_length}通送信済み）→ 通知せず2通目を返します")
              send_message = second_message.format(name=user_name)
              # 募集経由なら second_message を送らず「やり取りしてます」記録のみ
              if from_board and post_return_message:
                send_message = ""
                if partner_msg_cnt >= 2:
                  print('やり取りしてます')
                  receive_contents = driver.find_elements(By.CLASS_NAME, value="message__block--receive")[-1]
                  receive_text = (driver.execute_script("return arguments[0].textContent;", receive_contents) or receive_contents.text or "").strip()
                  return_message = f"{name}happymail,{login_id}:{password}\n{user_name}「{receive_text}」"
                  return_list.append(return_message)
                  _count("check_more")
                else:
                  print(f"  [{name}] 募集経由で {user_name} から1通目のため通知しません（既読のみ）")
              if send_message:
                # 送信ボタンが画面外で空振りすることがあるため、
                # 入力欄が空になるまで押し直す共通処理を使う。
                # 失敗しても continue しない（同じメールの再処理になるため）。
                second_sent = send_message_text(driver, wait, name, send_message)
                if second_sent:
                  _count("check_second")
                else:
                  print(f"  [{name}] 2通目の送信に失敗しました: {user_name}")
                # 送信内容が画面に反映されるまでリロードして待つ（送れていなければ待たない）
                send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                reload_cnt = 0
                send_message_clean = func.normalize_text(send_message)
                send_text_clean = func.normalize_text(send_msg_elem[-1].text) if send_msg_elem else ""
                while second_sent and send_text_clean != send_message_clean:
                  if reload_cnt >= 3:
                    break
                  driver.refresh()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(5)
                  send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                  # 比較対象も更新しないと条件が変わらず、必ず上限まで回ってしまう
                  send_text_clean = func.normalize_text(send_msg_elem[-1].text) if send_msg_elem else ""
                  reload_cnt += 1
              # メルアド画像 (mail_address_image) はハッピーメールでは送らない。
              # 2026-11-20 まで2通目の直後に送っていたが、本人の指示でやめた。
            else:
              print('やり取りしてます')
              receive_contents = driver.find_elements(By.CLASS_NAME, value="message__block--receive")[-1]
              receive_text = (driver.execute_script("return arguments[0].textContent;", receive_contents) or receive_contents.text or "").strip()
              return_message = f"{name}happymail,{login_id}:{password}\n{user_name}「{receive_text}」"
              return_list.append(return_message)
              _count("check_more")
              # みちゃいや（SP は ＋ メニュー、PC は右メニューから）
              register_mityaiya(driver, wait, name)
          else:
            #AIチャット返信
            if chara_prompt:

              history = []
              male_history = []
              message__blocks = driver.find_elements(By.CLASS_NAME, value="message__block")
              for message__block in message__blocks:
                femail_flug = message__block.find_elements(By.CLASS_NAME, value="message__block__body__text--female") 
                if len(femail_flug):
                  history.append({"role": "model", "text": femail_flug[0].text})
                mail_flug = message__block.find_elements(By.CLASS_NAME, value="message__block__body__text--male") 
                if len(mail_flug):
                  history.append({"role": "user", "text": mail_flug[0].text})
                  male_history.append(mail_flug[0].text)
              if not male_history:
                user_input = None
              else:
                user_input = male_history[-1]
              print("AIチャット返信処理を開始します")
              print(history)
              print("-----------")
              ai_response, all_history = func.chat_ai(chara_prompt, history, fst_message, user_input) 
              if ai_response is None:
                print("Gemini制限中のため返信しません")
                return
              # 送信ボタンが画面外で空振りすることがあるため、
              # 入力欄が空になるまで押し直す共通処理を使う。
              # 失敗しても continue しない（同じメールの再処理になるため）。
              # 送れていないのに履歴を通知しないよう、通知だけ後で飛ばす。
              ai_sent = send_message_text(driver, wait, name, ai_response)
              if not ai_sent:
                print(f"  [{name}] AI返信の送信に失敗しました: {user_name}")
              # 送信内容が画面に反映されるまでリロードして待つ
              send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
              reload_cnt = 0
              send_message_clean = func.normalize_text(ai_response)
              send_text_clean = func.normalize_text(send_msg_elem[-1].text) if send_msg_elem else ""
              while send_text_clean != send_message_clean:
                if reload_cnt >= 3:
                  break
                driver.refresh()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(5)
                send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                # 比較対象も更新しないと条件が変わらず、必ず上限まで回ってしまう
                send_text_clean = func.normalize_text(send_msg_elem[-1].text) if send_msg_elem else ""
                reload_cnt += 1
              #やり取りを通知  
              # Improve formatting
              formatted_history = []
              formatted_history.append("==================================")
              formatted_history.append(f"   {user_name} (相手) との履歴")
              formatted_history.append("==================================")
              
              seen_messages = set() # To prevent exact duplicates if likely
              
              for h in all_history:
                  role = h["role"]
                  text = h["text"].strip()
                  
                  # Deduplication check (simple)
                  signature = f"{role}:{text}"
                  if signature in seen_messages:
                      continue
                  seen_messages.add(signature)

                  if role == "user":
                      header = f"▼ {user_name} (相手)"
                  else:  # assistant / model
                      header = f"▲ {name} (自分/AI)"
                  
                  formatted_history.append(f"\n{header}")
                  formatted_history.append("-" * 20)
                  formatted_history.append(text)
              
              mail_text = "\n".join(formatted_history)
              return_message = f"{name}happymail,{login_id}:{password}\n{user_name}\n{mail_text}"
              # 送信できていないなら通知しない（送ったことになってしまうため）
              if ai_sent:
                return_list.append(return_message)
          # 1通目・2通目の送信や画像送信の最中に届いた返信は、このページで既読になり
          # 未読一覧に出てこなくなるので、一覧に戻る前にここで通知に回す
          _notify_replies_arrived_while_open(
            driver, received_texts_at_open, name, login_id, password, user_name, return_list)
          _back_to_mail_list(driver, wait)
          new_mail = driver.find_elements(By.CLASS_NAME, value="happy_blue_10")
          print(777)
          print(f"新着メール数{len(new_mail)}")
        else:
          if len(new_mail):
            new_mail_cnt += 1
            if len(new_mail) <= new_mail_cnt:
              break
        loop_cnt += 1
        if loop_cnt >= return_check_cnt:
          print("新着メール確認ループ回数上限に達しました")
          break
    if len(return_list):
      return return_list
    else:
      return None

def _write_new_bulletin_post(name, driver, wait, title, post_text, area, wait_time=2.5):
  """その他掲示板に新規書き込み。成功なら True、上限到達などで失敗なら False。"""
  try:
    nav_list = driver.find_element(By.ID, value='ds_nav')
    bulletin_board = nav_list.find_element(By.LINK_TEXT, "募集")
    bulletin_board.click()
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    catch_warning_screen(driver)
    # 書き込みフローティングボタン
    write_btns = driver.find_elements(By.CLASS_NAME, value="icon-kakikomi_float")
    if not write_btns:
      print(f"  [{name}] icon-kakikomi_float が見つからない")
      return False
    write_btns[0].click()
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    # 上限到達モーダル
    adult = driver.find_elements(By.CLASS_NAME, value="remodal-wrapper")
    if adult:
      display_property = driver.execute_script(
        "return window.getComputedStyle(arguments[0]).getPropertyValue('display');", adult[0])
      if display_property == 'block':
        print(f"  [{name}] 24時間以内の掲示板書き込み回数の上限に達しています(1日5件まで)")
        cancel = driver.find_elements(By.CLASS_NAME, value="modal-cancel")
        if cancel:
          cancel[0].click()
        return False
    # その他掲示板タブ
    link_tab = driver.find_elements(By.CLASS_NAME, "ds_link_tab_text")
    if len(link_tab) < 2:
      print(f"  [{name}] ds_link_tab_text タブが見つからない")
      return False
    link_tab[1].click()
    time.sleep(2)
    # タイトル
    input_title = driver.find_element(By.NAME, value="Subj")
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", input_title)
    human_type(driver, input_title, title)
    time.sleep(1)
    # 本文
    text_field = driver.find_element(By.ID, value="text-message")
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", text_field)
    human_type(driver, text_field, post_text)
    time.sleep(1)
    # エリア
    select_area = driver.find_element(By.NAME, value="wrtarea")
    Select(select_area).select_by_visible_text(area)
    time.sleep(1)
    # メール返信件数
    mail_rep = driver.find_element(By.NAME, value="Rep")
    Select(mail_rep).select_by_visible_text("10件")
    time.sleep(1)
    # 送信
    writing = driver.find_element(By.ID, value="billboard_submit")
    writing.click()
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    # 成功判定
    success = driver.find_elements(By.CLASS_NAME, value="ds_keijiban_finish")
    return bool(success)
  except Exception as e:
    print(f"  [{name}] _write_new_bulletin_post エラー ({area}): {e}")
    return False


def re_post(name,  driver, wait, title, post_text, area_list=None):
  try:
    if area_list is None:
      area_list = ["東京都", "千葉県", "埼玉県", "神奈川県", "栃木県", "静岡県"]
    repost_flug_list = []  
    wait_time = random.uniform(2, 3)
    # TOPに戻る
    driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
    driver.delete_cookie("outbrain_cid_fetch")
    # 警告画面が出たらスキップ
    warning_flug = catch_warning_screen(driver)
    if warning_flug:
      print(f"{name}：警告画面が出ている可能性があります")
      return False
    # マイページをクリック
    nav_item_click("マイページ", driver, wait)
    # マイリストをクリック
    common_list = driver.find_element(By.CLASS_NAME, "ds_common_table")
    common_table = common_list.find_elements(By.CLASS_NAME, "ds_mypage_text")
    for common_table_elem in common_table:
      if "マイリスト" in common_table_elem.text:
          mylist = common_table_elem
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", mylist)
    time.sleep(wait_time)
    mylist.click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    # 掲示板履歴をクリック
    menu_list = driver.find_element(By.CLASS_NAME, "ds_menu_link_list")
    menu_link = menu_list.find_elements(By.CLASS_NAME, "ds_next_arrow")
    bulletin_board_history = menu_link[4]
    bulletin_board_history.click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    warning_flug = catch_warning_screen(driver)
    #その他掲示板をクリック
    link_tab = driver.find_elements(By.CLASS_NAME, "ds_link_tab_text")
    others_bulletin_board = link_tab[1]
    others_bulletin_board.click()
    time.sleep(1)
  
    # ジャンル選択
    # genre_dict = {0:"今すぐ会いたい", 1:"大人の出会い"}  
    genre = driver.find_elements(By.CLASS_NAME, value="ds_bd_none")
    road_cnt = 1
    while len(genre) <= 2:
      time.sleep(2)
      genre = driver.find_elements(By.CLASS_NAME, value="ds_bd_none")
      road_cnt += 1
      if road_cnt == 7:
          break
    
    if len(genre) == 1:
      print(f"{name} 掲示板履歴なし → area_list 各地域へ新規書き込みを試行")
      for new_area in area_list:
        ok = _write_new_bulletin_post(name, driver, wait, title, post_text, new_area, wait_time)
        if ok:
          print(f"{name} {new_area} 新規書き込み成功")
          repost_flug_list.append(f"{new_area}:◯(新規)")
        else:
          print(f"{name} {new_area} 新規書き込み失敗")
          repost_flug_list.append(f"{new_area}:×(新規)")
          break
        # 次の書き込みのため TOP に戻す
        driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
      return repost_flug_list
    genre = genre[1].text
    print("<<<再投稿する掲示板のジャンル取得>>>")
    print(genre)
    # 1日に書き込めるのは五回まで
      # for i, kanto in enumerate(area_list):
      #   # 掲示板重複を削除する
      #   driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
      #   time.sleep(2)
      #   area_texts = driver.find_elements(By.CLASS_NAME, value="ds_write_bbs_status")
      #   area_texts_list = []
      #   for area in area_texts:
      #     shaping_area = area.text.replace(" ", "").replace("\n", "")
      #     area_texts_list.append(shaping_area)
      #   area_cnt = 0
      #   list = []
      #   for area_text in area_texts_list:
      #     if area_text not in list:
      #         list.append(area_text)
      #         area_cnt += 1
      #     else:
      #         print("重複があった")
      #         duplication_area = driver.find_elements(By.CLASS_NAME, value="ds_round_btn_red")[area_cnt]
      #         driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", duplication_area)
      #         time.sleep(2)
      #         duplication_area.click()
      #         wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      #         time.sleep(wait_time)
      #         delete = driver.find_element(By.CLASS_NAME, "modal-confirm")
      #         delete.click()
      #         time.sleep(2)

      #   #  掲示板をクリック
      #   nav_list = driver.find_element(By.ID, value='ds_nav')
      #   bulletin_board = nav_list.find_element(By.LINK_TEXT, "募集")
      #   bulletin_board.click()
      #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      #   time.sleep(wait_time)
      #   # 書き込みをクリック
      #   write = driver.find_element(By.CLASS_NAME, value="icon-header_kakikomi")
      #   write.click()
      #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      #   time.sleep(wait_time)
      #   # 書き込み上限に達したらスキップ
      #   adult = driver.find_elements(By.CLASS_NAME, value="remodal-wrapper")
      #   print(len(adult))
      #   if len(adult):
      #       print("24時間以内の掲示板書き込み回数の上限に達しています(1日5件まで)")
      #       cancel = driver.find_element(By.CLASS_NAME, value="modal-cancel")
      #       cancel.click()
      #       driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
      #       continue
      #   # その他掲示板をクリック
      #   link_tab = driver.find_elements(By.CLASS_NAME, "ds_link_tab_text")
      #   others_bulletin_board = link_tab[1]
      #   others_bulletin_board.click()
      #   time.sleep(2)
      #   # ジャンルを選択
      #   select_genre = driver.find_element(By.ID, value="keijiban_adult_janl")
      #   select = Select(select_genre)
      #   select.select_by_visible_text(genre_dict[genre_flag])
      #   time.sleep(1)
      #   # タイトルを書き込む
      #   input_title = driver.find_element(By.NAME, value="Subj")
      #   driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", input_title)
      #   input_title.send_keys(title)
      #   time.sleep(1)
      #   # 本文を書き込む
      #   text_field = driver.find_element(By.ID, value="text-message")
      #   driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_field)
      #   text_field.send_keys(post_text)
      #   time.sleep(1)
      #   # 書き込みエリアを選択
      #   select_area = driver.find_element(By.NAME, value="wrtarea")
      #   select = Select(select_area)
      #   select.select_by_visible_text(kanto)
      #   time.sleep(1)
      #   mail_rep =driver.find_element(By.NAME, value="Rep")
      #   select = Select(mail_rep)
      #   select.select_by_visible_text("10件")
      #   time.sleep(1)
      #   # 書き込む
      #   writing = driver.find_element(By.ID, value="billboard_submit")
      #   writing.click()
      #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      #   time.sleep(wait_time)
      #   # 書き込み成功画面の判定
      #   success = driver.find_elements(By.CLASS_NAME, value="ds_keijiban_finish")
      #   if len(success):
      #     print(f"{name}: {i + 1} の書き込みに成功しました")
      #     # マイページをクリック
      #     nav_list = driver.find_element(By.ID, value='ds_nav')
      #     mypage = nav_list.find_element(By.LINK_TEXT, "マイページ")
      #     mypage.click()
      #     wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      #     time.sleep(wait_time)
      #     # マイリストをクリック
      #     common_list = driver.find_element(By.CLASS_NAME, "ds_common_table")
      #     common_table = common_list.find_elements(By.CLASS_NAME, "ds_mypage_text")
      #     mylist = common_table[4]
      #     driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", mylist)
      #     time.sleep(wait_time)
      #     mylist.click()
      #     wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      #     time.sleep(wait_time)
      #     # 掲示板履歴をクリック
      #     menu_list = driver.find_element(By.CLASS_NAME, "ds_menu_link_list")
      #     menu_link = menu_list.find_elements(By.CLASS_NAME, "ds_next_arrow")
      #     bulletin_board_history = menu_link[5]
      #     bulletin_board_history.click()
      #   else:
      #     print(str(i +1) + "の書き込みに失敗しました")
      #     driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
          
    
      
    # 掲示板重複を削除する
    driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
    time.sleep(2)
    area_texts = driver.find_elements(By.CLASS_NAME, value="ds_write_bbs_status")
    area_texts_list = []
    for area in area_texts:
      area = area.text.replace(" ", "").replace("\n", "")
      area_texts_list.append(area)
    area_cnt = 0
    list = []
    for area_text in area_texts_list:
      for area in area_list:
        if area in area_text:
          # print(area)
          if area not in list:
              list.append(area)
              area_cnt += 1
          else:
              # print("重複があった")
              # print(area_cnt)
              if area_cnt >= 4:
                  continue
              duplication_area = driver.find_elements(By.CLASS_NAME, value="ds_round_btn_red")[area_cnt]
              driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", duplication_area)
              time.sleep(2)
              duplication_area.click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(wait_time)
              delete = driver.find_element(By.CLASS_NAME, "modal-confirm")
              delete.click()
              time.sleep(2)
    # 再掲載をクリック
    # for repost_cnt in range(4):
    repost_cnt = 0
    not_be_repost_areas = []
    blue_round_buttons = driver.find_elements(By.CLASS_NAME, "ds_round_btn_blue2")
    if not len(blue_round_buttons):
      print(f"{name}掲示板投稿から２時間経過していない可能性があります")
    while len(blue_round_buttons):
      blue_round_button = blue_round_buttons[0]
      # 再掲載できなかった場合はスキップ
      js_parent_script = "return arguments[0].parentNode;"
      parent_blue_round_button = driver.execute_script(js_parent_script, blue_round_button)
      # area_text = driver.find_elements(By.CLASS_NAME, value="ds_write_bbs_status")
      area_text = parent_blue_round_button.text.replace(" ", "").replace("\n", "")
      skip_flug = False
      this_area = ""
      for area in area_list:
        if area in area_text:
          # print("今回のエリア")
          this_area = area
          # print(area)
          if area in not_be_repost_areas:
            # print("リポストできなかったのでスキップ")
            # print(area)
            skip_flug = True
      if skip_flug:
          break   
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", blue_round_button)
      time.sleep(wait_time)
      human_click(driver, blue_round_button)
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(wait_time)
      # 再掲載する
      re_posting = driver.find_element(By.CLASS_NAME, "modal-confirm")
      re_posting.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(wait_time)
      if this_area:
        print(str(this_area) + "の再投稿に成功しました")
        repost_flug_list.append(str(this_area) + "◯")
      # id=modalの要素が出たら失敗 class=remodal-wrapperが4つともdiplay:noneなら成功
      warning = driver.find_elements(By.CLASS_NAME, value="remodal-wrapper ")
      if len(warning):
          display_property = driver.execute_script("return window.getComputedStyle(arguments[0]).getPropertyValue('display');", warning[0])
          if display_property == 'block':
            # ２時間経ってない場合は終了
            modal_text = warning[0].find_element(By.CLASS_NAME, value="modal-content")
            if modal_text.text == "掲載から2時間以上経過していない為、再掲載できません":
                print("掲載から2時間以上経過していない為、再掲載できません")
                cancel = driver.find_element(By.CLASS_NAME, value="modal-cancel")
                cancel.click()
                driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
                break
            # リモーダルウィンドウを閉じる
            print("再投稿に失敗したので新規書き込みします")
            cancel = driver.find_element(By.CLASS_NAME, value="modal-cancel")
            cancel.click()
            time.sleep(wait_time)
            # 都道府県を取得
            js_parent_script = "return arguments[0].parentNode;"
            parent_blue_round_button = driver.execute_script(js_parent_script, blue_round_button)
            # area_text = driver.find_elements(By.CLASS_NAME, value="ds_write_bbs_status")
            area_text = parent_blue_round_button.text.replace(" ", "").replace("\n", "")
            for area in area_list:
              if area in area_text:
                #  掲示板をクリック
                nav_list = driver.find_element(By.ID, value='ds_nav')
                bulletin_board = nav_list.find_element(By.LINK_TEXT, "募集")
                bulletin_board.click()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(wait_time)
                catch_warning_screen(driver)
                # 書き込みをクリック
                write = driver.find_element(By.CLASS_NAME, value="icon-kakikomi_float")
                # write = driver.find_element(By.CLASS_NAME, value="icon-header_kakikomi")
                write.click()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(wait_time)
                # 書き込み上限に達したらスキップ
                adult = driver.find_elements(By.CLASS_NAME, value="remodal-wrapper")
                print(len(adult))
                if len(adult):
                    print("24時間以内の掲示板書き込み回数の上限に達しています(1日5件まで)")
                    cancel = driver.find_element(By.CLASS_NAME, value="modal-cancel")
                    cancel.click()
                    driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
                    continue
                # その他掲示板をクリック
                link_tab = driver.find_elements(By.CLASS_NAME, "ds_link_tab_text")
                others_bulletin_board = link_tab[1]
                others_bulletin_board.click()
                time.sleep(2)
                # タイトルを書き込む
                input_title = driver.find_element(By.NAME, value="Subj")
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", input_title)
                human_type(driver, input_title, title)
                # input_title.send_keys(title)
                time.sleep(1)
                # 本文を書き込む
                text_field = driver.find_element(By.ID, value="text-message")
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_field)
                human_type(driver, text_field, post_text)
                # text_field.send_keys(post_text)
                time.sleep(1)
                # 書き込みエリアを選択
                select_area = driver.find_element(By.NAME, value="wrtarea")
                select = Select(select_area)
                select.select_by_visible_text(area)
                time.sleep(1)
                mail_rep =driver.find_element(By.NAME, value="Rep")
                select = Select(mail_rep)
                select.select_by_visible_text("10件")
                time.sleep(1)
                # 書き込む
                writing = driver.find_element(By.ID, value="billboard_submit")
                writing.click()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(wait_time)
                # 書き込み成功画面の判定
                success = driver.find_elements(By.CLASS_NAME, value="ds_keijiban_finish")
                if len(success):
                  # print(str(area) + "の再投稿に成功しました")
                  repost_flug_list.append(str(area) + ":◯")
                  # マイページをクリック
                  nav_list = driver.find_element(By.ID, value='ds_nav')
                  mypage = nav_list.find_element(By.LINK_TEXT, "マイページ")
                  mypage.click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(wait_time)
                  # マイリストをクリック
                  common_list = driver.find_element(By.CLASS_NAME, "ds_common_table")
                  common_table = common_list.find_elements(By.CLASS_NAME, "ds_mypage_text")
                  for common_table_elem in common_table:
                    if common_table_elem.text == "マイリスト":  
                      mylist = common_table_elem
                  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", mylist)
                  time.sleep(wait_time)
                  mylist.click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(wait_time)
                  # 掲示板履歴をクリック
                  menu_list = driver.find_element(By.CLASS_NAME, "ds_menu_link_list")
                  menu_link = menu_list.find_elements(By.CLASS_NAME, "ds_next_arrow")
                  bulletin_board_history = menu_link[5]
                  bulletin_board_history.click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(wait_time)
                else:
                  print(str(area) + "の再投稿に失敗しました")
                  repost_flug_list.append(str(area) + "：×")
                  not_be_repost_areas.append(str(area))
                  driver.get("https://happymail.co.jp/sp/app/html/mbmenu.php")
                  # マイページをクリック
                  nav_list = driver.find_element(By.ID, value='ds_nav')
                  mypage = nav_list.find_element(By.LINK_TEXT, "マイページ")
                  mypage.click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(wait_time)
                  # マイリストをクリック
                  common_list = driver.find_element(By.CLASS_NAME, "ds_common_table")
                  common_table = common_list.find_elements(By.CLASS_NAME, "ds_mypage_text")
                  mylist = common_table[4]
                  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", mylist)
                  time.sleep(wait_time)
                  mylist.click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(wait_time)
                  # 掲示板履歴をクリック
                  menu_list = driver.find_element(By.CLASS_NAME, "ds_menu_link_list")
                  menu_link = menu_list.find_elements(By.CLASS_NAME, "ds_next_arrow")
                  bulletin_board_history = menu_link[4]
                  bulletin_board_history.click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(wait_time)
                  
                  
      blue_round_buttons = driver.find_elements(By.CLASS_NAME, "ds_round_btn_blue2")
      # print(f"「{name}」ハッピーメールの掲示板書き込みに成功しました")
      repost_cnt += 1
      if repost_cnt == 4:
          break
    if repost_flug_list == False:
      repost_flug_list = "0件"
    return repost_flug_list
  except WebDriverException as e:
    error_message = str(e)
    if "unexpectedly exited. Status code was: -9" in error_message:
        print("in repost")
        print("Chromedriverが予期せず終了しました。再起動して起動してください。")
        driver.quit()

def return_matching(name, wait, wait_time, driver, user_name_list, duplication_user, fst_message, return_foot_img, matching_cnt,  matching_daily_limit, oneday_total_match, send_cnt):
  # 待機時間の範囲。引数の wait_time を中心に、1件ごとにループ内で引き直す
  wait_min, wait_max = MATCHING_WAIT_RANGE
  return_matching_counted = 0
  mail_icon_cnt = 0
  user_icon = 0
  limit_flug = False
  send_user_list = []
  # 1件送ったあとは _back_to_matching_list で一覧へ戻る（「戻る」か、左メニューの
  # 「タイプ」→「マッチング」タブ。タブを押さないと「相手から」タブのままになり、
  # マッチングしていない相手の行を読んでしまう）。
  # #  タイプをクリック
  # nav_flug = nav_item_click("タイプ", driver, wait)
  # if not nav_flug:
  #   return
  # 「マッチング」をクリック
  catch_warning_screen(driver)
  # 直前のタイプ送信の確認モーダルが残っているとタブクリックが遮られる
  close_open_modal(driver, wait)
  tabs = driver.find_elements(By.CLASS_NAME, value="ds_common_tab_item")
  if len(tabs) < 3:
    print("マッチングタブが見つかりません")
    return return_matching_counted, limit_flug, send_user_list
  human_click(driver, tabs[2])
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(0.4)
  while return_matching_counted < matching_cnt:
    # 1件ごとに待機時間を引き直す（同じ間隔が続くと機械的に見えるため）。
    # マッチング返しは「開いて→即送信」になりがちなので 3〜7 秒に厚く取る。
    wait_time = random.uniform(3.0, 7.0)
    active = driver.find_element(By.CLASS_NAME, value="active")
    send_status = True
    matching_users = active.find_elements(By.CLASS_NAME, value="type_list_outer")
    matching_users_wait_cnt = 0
    while len(matching_users) == 0:
      time.sleep(0.5)
      matching_users = active.find_elements(By.CLASS_NAME, value="type_list_outer")
      matching_users_wait_cnt += 1
      if matching_users_wait_cnt == 3:
        return return_matching_counted, limit_flug, send_user_list
    name_field = matching_users[user_icon].find_element(By.CLASS_NAME, value="ds_like_list_name")
    user_name = name_field.text
    mail_icon = name_field.find_elements(By.TAG_NAME, value="img")   
    
    while len(mail_icon):
      # print(f'送信履歴あり {user_name}　~ skip ~')
      mail_icon_cnt += 1
      user_icon += 1
      # # メールアイコンが20つ続いたら終了
      if mail_icon_cnt == 18:
        # SP はロゴ、PC は左メニューの「ホーム」でトップへ戻る（PC 版にはロゴが無い）
        go_home(driver, wait)
        time.sleep(0.5)
        # print("マッチングリストで送信履歴のあるユーザーが20回続きました")
        # print(len(matching_users))
        # 呼び出し元は3つの値を受け取るので send_user_list も返す（以前は2つで ValueError）
        return return_matching_counted, limit_flug, send_user_list
      if 0 <= user_icon < len(matching_users):
        name_field = matching_users[user_icon].find_element(By.CLASS_NAME, value="ds_like_list_name")
      else:
        # print(len(matching_users))
        # print(user_icon)
        human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
        time.sleep(3)
        matching_users = active.find_elements(By.CLASS_NAME, value="type_list_outer")
        if user_icon <= len(matching_users):
          # 候補切れ。以前はここで一覧を URL で開き直していたが、すぐ抜けるので開き直さない
          time.sleep(random.uniform(1.0, 2.5))
          catch_warning_screen(driver)
          return return_matching_counted, limit_flug, send_user_list
        name_field = matching_users[user_icon].find_element(By.CLASS_NAME, value="ds_like_list_name")
      user_name = name_field.text
      mail_icon = name_field.find_elements(By.TAG_NAME, value="img")
    # ユーザー重複チェック
    if len(user_name_list):
      while user_name in user_name_list:
        # print(f'重複ユーザー {user_name}　~ skip ~')
        user_icon = user_icon + 1
        if len(matching_users) <= user_icon:
            duplication_user = True
            return return_matching_counted, limit_flug, send_user_list
        name_field = matching_users[user_icon].find_element(By.CLASS_NAME, value="ds_like_list_name")
        user_name = name_field.text
    # マッチングユーザーをクリック
    message_button = matching_users[user_icon].find_element(By.CLASS_NAME, value="message_button")
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(0.5)
    human_click(driver, message_button)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(random.uniform(1.0, 2.5))
    catch_warning_screen(driver)
    # 人間のようにプロフ・自己紹介を読んでから送信する（開いて即送りは不自然）。
    # スクロール＋少し滞在してから本文チェックに進む。
    try:
      human_scroll(driver, random.randint(1, 2))
    except Exception:
      pass
    time.sleep(random.uniform(1.5, 4.0))
    prof_text = driver.find_elements(By.CLASS_NAME, value="ds_common_text")
    # prof_text = driver.find_elements(By.ID, value="first_m_profile_introduce")
    if len(prof_text):
      if prof_text[0].text == "プロフィール情報の取得に失敗しました":
          user_icon += 1
      # 自己紹介文に業者、通報が含まれているかチェック
      else:
        contains_violations = prof_text[0]
        human_scroll_into_view(driver, contains_violations)  # 自己紹介を読む（ホイールで）
        self_introduction_text = contains_violations.text.replace(" ", "").replace("\n", "")
        ngword_list = ["通報", "業者", "金銭", "条件"]
        if any(ngword in self_introduction_text for ngword in ngword_list):
          # print(f'自己紹介文に危険なワードが含まれていました {user_name}')
          # icon_other_div = driver.find_element(By.ID, value="btn-other")
          # other_icon = icon_other_div.find_element(By.TAG_NAME, value="img")
          # driver.execute_script("arguments[0].click();", other_icon)
          # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          # time.sleep(1)
          # driver.find_elements(By.CLASS_NAME, value="footer_menu-list-item")[3].click()
          # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          # time.sleep(1)
          # regist_mushi = driver.find_element(By.CLASS_NAME, value="input__form__action__button__pink")
          # driver.execute_script("arguments[0].click();", regist_mushi)
          # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          # time.sleep(1)
          # user_name_list.append(user_name)
          # send_status = False

          print(f'自己紹介文に危険なワードが含まれていました {user_name}')
          send_status = False
          user_icon += 1
          if is_pc_mode(driver):
            # PC 版は ＋ ボタンが無いので右メニューの「無視登録」から登録する
            regist_ignore_user(driver, wait, user_name)
          else:
            plus_icon = driver.find_element(By.CLASS_NAME, value="icon-message_plus")
            human_click(driver, plus_icon)
            time.sleep(0.6)
            # 無視登録
            other_icon = driver.find_elements(By.CLASS_NAME, value="ds_message_txt_media_item")[4].find_element(By.TAG_NAME, value="a")
            human_click(driver, other_icon)
            time.sleep(0.5)
            submit = driver.find_element(By.CLASS_NAME, value="input__form__action__button__pink")
            human_click(driver, submit)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(0.5)

    # メールするをクリック
    if send_status and fst_message:
      fst_message = fst_message.format(name=user_name)
      catch_warning_screen(driver)
      text_area = driver.find_element(By.ID, value="text-message")
      # CDP で実際の打鍵のように入力する（value 直接代入は Bot 判定されるため）
      human_type(driver, text_area, fst_message)
      time.sleep(random.uniform(0.3, 0.9))
      # Enter も実打鍵で送る（send_keys("\n") は W3C 経路で insertText と
      # 入力シグネチャが混在するため、human_press_enter に統一）
      human_press_enter(driver)
      time.sleep(random.uniform(0.3, 0.8))
      # 送信（送信前に一呼吸おくのが人間らしい）。
      # 送信ボタンは画面下に固定されたバーの中にあり、ウィンドウが狭いと
      # 画面外にはみ出して空振りするので、横スクロールしてから押す。
      send_mail = driver.find_element(By.ID, value="submitButton")
      human_sleep(0.6, 1.8)
      scroll_into_view_and_click(driver, send_mail, label=f"[{name}] 送信ボタン")
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(wait_time)
      # 画像があれば送信 
      try:
        if return_foot_img:
          # 上限つきで待ち、失敗時は確認画面を閉じる（以前は無限ループ）
          send_media_file(driver, wait, name, return_foot_img)
      except Exception as e:
            print("画像の送信に失敗しました", e)
            print(traceback.format_exc())
      mail_icon_cnt = 0
      user_icon = 0
      return_matching_counted += 1
      now = datetime.now().strftime('%m-%d %H:%M:%S')
      send_user_list.append(f"{user_name} :{now}")
      print(f'{name}:マッチング返し {user_name} ~ {str(return_matching_counted)} ~ {now}')
      if send_cnt == return_matching_counted:
        return return_matching_counted, limit_flug, send_user_list
      if matching_daily_limit == return_matching_counted + oneday_total_match:
        print("マッチング上限に達しました")
        limit_flug = True
        return return_matching_counted, limit_flug, send_user_list
      _back_to_matching_list(driver, wait)
    else:
      user_name_list.append(user_name) 
      _back_to_matching_list(driver, wait)
    catch_warning_screen(driver)
  user_icon = 0
  return return_matching_counted, limit_flug, send_user_list

def _wait_type_sent_on_list(driver, row, timeout=6.0):
  """タイプ一覧で「タイプを返す」を押したあと、送れたかを待って判定する（PC 版用）。

  サイトの JS（type_list.min.js）は、送れたら行に content_out を付けて2秒後に消し、
  マッチングしたときだけ2秒後に案内のモーダルを出す。失敗時は alert のモーダル。
  戻り値: (True, None)        送れた
          (True, モーダル文言)  送れてマッチングした（モーダルは閉じる）
          (False, 文言)        サイトに弾かれた
          (None, None)         分からない（クリックが効いていない等）
  """
  started = time.time()
  sent = False
  while time.time() - started < timeout:
    time.sleep(0.5)
    modal = _visible_modal_text(driver)
    if modal:
      if "マッチング" in modal:
        close_open_modal(driver)
        return True, modal
      return False, modal
    if not sent:
      try:
        cls = row.get_attribute("class") or ""
        sent = "content_out" in cls or not row.find_elements(By.CLASS_NAME, value="type_button")
      except StaleElementReferenceException:
        sent = True  # 行が一覧から消えた = 送れた
      if sent:
        # マッチングの案内は送信の2秒後に出るので、少しだけ様子を見る
        started = time.time() - timeout + 2.6
  return (True, None) if sent else (None, None)


def _back_to_mail_list(driver, wait):
  """メールチェックの処理後、一覧へ戻る。

  半分の確率でブラウザの「戻る」、それ以外は左メニューの「メッセージ」を押す
  （URL を直接開く移動はしない）。戻れたら次のメールを開く前にリストを読む。
  """
  if random.random() < 0.5:
    try:
      driver.back()
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      if "message_list" in driver.current_url:
        if random.random() < 0.4:
          human_scroll(driver, random.randint(1, 2))
        time.sleep(random.uniform(1.5, 4.0))
        return
    except Exception:
      pass
  if nav_item_click("メッセージ", driver, wait, check_new=False):
    time.sleep(random.uniform(0.3, 1.5))


def _open_matching_list(driver, wait):
  """左メニューの「タイプ」→「マッチング」タブを押してマッチング一覧を開く。開けたら True。"""
  if not nav_item_click("タイプ", driver, wait):
    return False
  close_open_modal(driver, wait)
  tabs = driver.find_elements(By.CLASS_NAME, value="ds_common_tab_item")
  if len(tabs) < 3:
    print("マッチングタブが見つかりません")
    return False
  human_click(driver, tabs[2])
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(random.uniform(0.6, 1.6))
  return True


def _back_to_matching_list(driver, wait):
  """マッチング返しの処理後、一覧へ戻る。半分の確率でブラウザの「戻る」、
  それ以外は左メニューの「タイプ」→「マッチング」タブ（URL を直接開く移動はしない）。"""
  if random.random() < 0.5:
    try:
      driver.back()
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      if "type_list" in driver.current_url:
        time.sleep(random.uniform(1.2, 3.0))
        return
    except Exception:
      pass
  if _open_matching_list(driver, wait):
    time.sleep(random.uniform(0.6, 1.8))


def _type_list_pause(driver, wait):
  """タイプ返し送信後、一拍おいてタイプリストへ戻る。

  送信 → 即次へ進むと「滞在ゼロ・毎回同じ遷移」の機械パターンになる。
  45% の確率で一度現在のページをスクロール（リストを読んでいる形）してから
  左メニューの「タイプ」を押して戻り、遷移後の待機もばらつかせる。
  """
  if random.random() < 0.45:
    try:
      human_scroll(driver, random.randint(1, 2))
    except Exception:
      pass
    time.sleep(random.uniform(0.8, 2.5))
  nav_item_click("タイプ", driver, wait)
  time.sleep(random.uniform(0.2, 1.0))


def _open_ashiato(driver, wait, pause=None):
  """マイページ → 足あと をクリックして足あと一覧を開く。開けたら True。

  左メニューに「足あと」は無い（2026-12-15 に 9222 で確認）。マイページの
  「足あと」(.icon-ico_footprint) から入る。URL を直接開くことはしない。
  """
  if is_pc_mode(driver):
    if not _nav_item_click_pc("マイページ", driver, wait):
      return False
  else:
    nav_list = driver.find_elements(By.ID, value='ds_nav')
    if not len(nav_list):
      return False
    human_click(driver, nav_list[0].find_element(By.LINK_TEXT, "マイページ"))
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(pause if pause is not None else random.uniform(0.8, 2.0))
  icon = driver.find_elements(By.CLASS_NAME, value="icon-ico_footprint")
  if not icon:
    print("マイページに「足あと」が見つかりません")
    return False
  opened = human_click(driver, icon[0]) and _wait_until_url(driver, lambda u: "ashiato" in u)
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(random.uniform(2.0, 3.5))
  if not opened:
    print("足あと一覧にクリックで移動できませんでした（URL を直接開くことはしません）")
    return False
  return True


def _back_to_ashiato(driver, wait):
  """足跡返しで相手のページを開いたあと、足あと一覧へ戻る。戻れたら True。

  半分の確率でブラウザの「戻る」（メッセージ画面からだと2回押すことがある）、
  それ以外や戻れなかったときはマイページ → 足あと を押す。
  """
  if random.random() < 0.5:
    for _ in range(2):
      try:
        driver.back()
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        time.sleep(random.uniform(0.5, 1.2))
      except Exception:
        break
      if "ashiato" in driver.current_url:
        return True
  return _open_ashiato(driver, wait)


def return_type(name, wait, wait_time, driver, user_name_list, duplication_user, fst_message, return_foot_img, type_cnt, age_pattern=None):
  # age_pattern 未指定なら従来どおり 10代後半〜20代のみを対象にする
  if not age_pattern:
    age_pattern = AGE_PATTERN_20S
  return_type_counted = 0
  mail_icon_cnt = 0
  user_icon_type = 0
  unconfirmed_cnt = 0
  # 一覧の行のクラス。SP は ds_user_post_link_item_r、PC は type_list_outer
  row_cls = "type_list_outer" if is_pc_mode(driver) else "ds_user_post_link_item_r"
  #  タイプをクリック
  nav_flug = nav_item_click("タイプ", driver, wait)
  if not nav_flug:
    print("タイプ一覧に移動できないため、タイプ返しをやめます")
    return return_type_counted
  # 「相手から」をクリック
  close_open_modal(driver, wait)
  tabs = driver.find_elements(By.CLASS_NAME, value="ds_common_tab_item")
  if not tabs:
    print("タイプのタブが見つかりません")
    return return_type_counted
  human_click(driver, tabs[0])
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(0.5)
  under_scroll_count = 0
  while return_type_counted < type_cnt:
    type_list = driver.find_element(By.ID , value="list_myself")
    type_users = type_list.find_elements(By.CLASS_NAME, value=row_cls)
    type_users_wait_cnt = 0
    
    if len(type_users) <= user_icon_type: 
      # print("ページの最後までスクロール")
      human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      under_scroll_count += 1
      type_list = driver.find_element(By.ID , value="list_myself")
      type_users = type_list.find_elements(By.CLASS_NAME, value="type_list_outer")
      # print('---------')
      # print(len(type_users))
      # print(user_icon_type)
      # print('---------')
      if under_scroll_count > 7:
        print(999)
        break
    while len(type_users) == 0:
      time.sleep(2)
      type_users = driver.find_elements(By.CLASS_NAME, value=row_cls)
      type_users_wait_cnt += 1
      if type_users_wait_cnt == 3:
          return return_type_counted
    if len(type_users) <= user_icon_type:
      print("ユーザーアイコンの範囲を超えました1111")
      print(f"{len(type_users)}  {user_icon_type} ")
      duplication_user = True
      break
    name_field = type_users[user_icon_type].find_element(By.CLASS_NAME, value="ds_like_list_name")
    user_name = name_field.text
    mail_icon = name_field.find_elements(By.TAG_NAME, value="img")
    while len(mail_icon):
      # print(f'送信履歴あり {user_name} ~ skip ~ {mail_icon_cnt} {len(type_users)} ::{user_icon_type}')
      mail_icon_cnt += 1
      user_icon_type += 1
      # # メールアイコンが5つ続いたら終了
      if mail_icon_cnt == 20: 
        print("タイプリストで送信履歴のあるユーザーが20回続きました")
        return return_type_counted
      
      name_field = type_users[user_icon_type].find_element(By.CLASS_NAME, value="ds_like_list_name")
      user_name = name_field.text
      mail_icon = name_field.find_elements(By.TAG_NAME, value="img")
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(0.2)
      name_field = type_users[user_icon_type].find_element(By.CLASS_NAME, value="ds_like_list_name")
      user_name = name_field.text
      mail_icon = name_field.find_elements(By.TAG_NAME, value="img")
      if user_icon_type % 8 == 0:
        # ページの最後までスクロール
        human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(0.5)
        type_users = type_list.find_elements(By.CLASS_NAME, value=row_cls)
        # print(len(type_users))
      if user_name == "ユーザーネーム取得に失敗しました":
        print("ユーザーネーム取得に失敗しました")
        break  
    # ユーザー重複チェック
    if len(user_name_list):
      while user_name in user_name_list:
        # print('重複ユーザー')
        user_icon_type = user_icon_type + 1
        if len(type_users) <= user_icon_type:
            duplication_user = True
            break
        name_field = type_users[user_icon_type].find_element(By.CLASS_NAME, value="ds_like_list_name")
        user_name = name_field.text
    # 年齢チェック
    user_age = type_users[user_icon_type].find_element(By.CLASS_NAME, value="ds_like_list_age")
    # print(f"年齢チェック {user_age.text} {user_name}")
    if not re.search(age_pattern, user_age.text):
      # print("年齢が対象外のユーザー　スキップします")
      # print(len(type_users), user_icon_type)
      user_icon_type += 1
      continue
    # タイプユーザーをクリック
    human_scroll_into_view(driver, type_users[user_icon_type])
    if duplication_user:
      if len(type_users) <= user_icon_type + 1:
        print("重複スキップ先のユーザーが居ないためタイプ返しを終了します")
        return return_type_counted
      name_field = type_users[user_icon_type+1].find_element(By.CLASS_NAME, value="ds_like_list_name")
      user_name = name_field.text
      user_name_list.append(user_name)
      type_button = type_users[user_icon_type+1].find_elements(By.CLASS_NAME, value="type_button")
    else:
      print(f"タイプ返しユーザー: {user_name}")
      type_button = type_users[user_icon_type].find_elements(By.CLASS_NAME, value="type_button")
    # 既にタイプ済みなどでボタンが無い行は飛ばす（[0] で IndexError になっていた）
    if not type_button:
      print(f"タイプボタンが無いためスキップ: {user_name}")
      user_icon_type += 1
      if user_icon_type > 50:
        print("タイプ返し: 候補を50人見ても送信できないため終了します")
        return return_type_counted
      continue
    target_row = type_users[user_icon_type + 1] if duplication_user else type_users[user_icon_type]
    human_click(driver, type_button[0])
    if is_pc_mode(driver):
      # PC 版は押した時点でタイプが送られ、確認画面は出ない（サイトの type_list.js）。
      # 送れたら行が消え、マッチングしたときだけ案内のモーダルが出る。
      # SP 版のように確認モーダルを待つと、出ないので毎回1件目で中断してしまう。
      sent, modal = _wait_type_sent_on_list(driver, target_row)
      if sent is False:
        print(f"❌ タイプ返しがサイト側で弾かれました: {modal} 送信済み{return_type_counted}件")
        close_open_modal(driver, wait)
        return return_type_counted
      if sent is None:
        print(f"タイプ返しの結果が確認できないためスキップ: {user_name}")
        user_icon_type += 1
        unconfirmed_cnt += 1
        if unconfirmed_cnt >= 3:
          print("タイプ返しの結果が3回続けて確認できないため終了します")
          return return_type_counted
        continue
      unconfirmed_cnt = 0
      return_type_counted += 1
      print(f"タイプ返し　~{user_name}~ {return_type_counted}件" + ("（マッチング成立）" if modal else ""))
      _type_list_pause(driver, wait)
      continue
    return_type_counted += 1
    print(f"タイプ返し　~{user_name}~ {return_type_counted}件")
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(0.6)
    type_confirm = driver.find_elements(By.CLASS_NAME, value="modal-confirm")
    type_confirm_wait_cnt = 0
    while len(type_confirm) == 0:
      type_confirm_wait_cnt += 1
      time.sleep(1)
      type_confirm = driver.find_elements(By.CLASS_NAME, value="modal-confirm")
      if type_confirm_wait_cnt == 2:
        break
    if not len(type_confirm):
      # 確認モーダルが出ない場合でも、ここまでに送信済みの件数は返す
      # （None を返すと呼び出し側の合計上限計算が 0 件扱いになる）
      print(f"タイプ確認モーダルが出ないため中断 送信済み{return_type_counted}件")
      # 別のモーダルが開いたままだと後続処理のクリックを遮るので閉じておく
      close_open_modal(driver, wait)
      return return_type_counted
    human_click(driver, type_confirm[0])
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(0.5)
    _type_list_pause(driver, wait)

  return return_type_counted
      
def return_footpoint(name, driver, wait, return_foot_message, matching_cnt, type_cnt, return_foot_cnt, return_foot_img, fst_message, matching_daily_limit, daily_limit, oneday_total_match, oneday_total_returnfoot, send_cnt, total_limit=None, age_pattern=None):
  """タイプ返し → マッチング返し → 足跡返し をまとめて実行する。

  send_cnt: マッチング返し＋足跡返しの今回の合計上限。0 ならタイプ返しだけ行って戻る。
  total_limit: タイプ返しと足跡返しの合計上限。指定するとタイプ返しの実績件数を
               足跡返しの上限から差し引く（None なら従来どおり個別上限のみ）。
  age_pattern: 年齢フィルタの正規表現。None なら従来どおり 10代後半〜20代のみ。
  """
  # 待機時間の範囲。実際の値は送信1件ごとに引き直す（下の足跡返しループ内）
  wait_min, wait_max = MATCHING_WAIT_RANGE
  wait_time = random.uniform(wait_min, wait_max)
  # 年齢フィルタ（未指定なら従来どおり 10代後半〜20代のみ）
  foot_age_pattern = age_pattern or AGE_PATTERN_20S
  warning_pop = catch_warning_screen(driver)
  return_cnt = 0
  mail_icon_cnt = 0
  duplication_user = False
  user_name_list = []
  user_icon = 0
  send_users = []
  catch_warning_screen(driver)
  if return_foot_img:
    # 画像データを取得してBase64にエンコード
    image_response = requests.get(return_foot_img)
    image_base64 = base64.b64encode(image_response.content).decode('utf-8')
    # ローカルに一時的に画像ファイルとして保存
    image_filename = f"{name}_image.png"
    with open(image_filename, 'wb') as f:
        f.write(base64.b64decode(image_base64))
    # 画像の保存パスを取得
    image_path = os.path.abspath(image_filename)
  else:
    image_path = ""
    image_filename = None 
  # タイプ返し
  # total_limit 指定時はタイプ返し単体の上限も合計上限で頭打ちにする
  if total_limit is not None:
    type_cnt = min(type_cnt, total_limit)
  type_counted = 0
  try:
    type_counted = return_type(name, wait, wait_time, driver, user_name_list, duplication_user, fst_message, image_path, type_cnt, age_pattern=age_pattern)
    print(f"タイプ返し総数 {type_counted}")
  except Exception as e:
    print("タイプ返しエラー")
    print(traceback.format_exc())
  # 合計上限がある場合、タイプ返しで使った分を足跡返しの上限から差し引く
  if total_limit is not None:
    type_counted = type_counted or 0
    return_foot_cnt = max(0, min(return_foot_cnt, total_limit - type_counted))
    print(f"合計上限{total_limit}件 → タイプ返し{type_counted}件 / 足跡返し上限{return_foot_cnt}件")
  # マッチング返し
  matching_counted = 0
  matching_limit_flug = True
  # 今回の枠が 0 件ならマッチングのタブ自体を開かない（return_matching は件数 0 でもタブを押すため）
  if matching_cnt > 0 and send_cnt > 0 and matching_daily_limit >= oneday_total_match:
    try:
      print(f"マッチングリストチェック...")
      matching_counted, matching_limit_flug, send_users= return_matching(name, wait, wait_time, driver, user_name_list, duplication_user, fst_message, image_path, matching_cnt, matching_daily_limit, oneday_total_match, send_cnt)     
    except Exception as e:
      print("マッチング返しエラー")
      print(traceback.format_exc())
      close_open_modal(driver, wait)
      go_home(driver, wait)
      time.sleep(wait_time)
    else:
      # 次の足跡返しは左メニューの「マイページ」から入るので、毎回トップを経由しない
      if random.random() < 0.4:
        close_open_modal(driver, wait)
        go_home(driver, wait)
        time.sleep(wait_time)
  if send_cnt == matching_counted:
    # 以前は matching_counted を int で返していたが、呼び出し元は [0][1][2] で
    # 件数を読むので落ちる上、タイプ返しの件数が消えて進捗報告に載らなかった
    return [matching_counted, type_counted or 0, 0, matching_limit_flug, True]
  # 合計上限をタイプ返しで使い切った場合は足跡返しを行わない
  if total_limit is not None and return_foot_cnt <= 0:
    print(f"合計上限{total_limit}件に達したため足跡返しをスキップします")
    return [matching_counted, type_counted, 0, matching_limit_flug, True]
  returnfoot_limit_flug = True
  if daily_limit  >= oneday_total_returnfoot:
    returnfoot_limit_flug = False
    # 足跡返し
    print(f"足跡返し開始...")
    try:
      warning_pop = catch_warning_screen(driver)
      if warning_pop:
        print(f"{name}：警告画面が出ている可能性があります")
        print(warning_pop)
        return
      # マイページ → 足あと をクリック（SP は下部メニュー #ds_nav、PC は左メニュー）
      close_open_modal(driver, wait)
      if not _open_ashiato(driver, wait, pause=wait_time):
        print(f"{name}: 足あと一覧に移動できません。警告画面が出ている可能性があります。")
        return
      catch_warning_screen(driver)
      while return_foot_cnt >= return_cnt + 1:
        # print("足跡返しループ")
        # 1件ごとに待機時間を引き直す（同じ間隔が続くと機械的に見えるため）。
        # 足跡返しは「開いて→即メッセージ」になりがちなので 3〜8 秒に厚く取る。
        wait_time = random.uniform(3.0, 8.0)
        send_status = True
        f_user = driver.find_elements(By.CLASS_NAME, value="ds_post_head_main_info")
        # ページが完全に読み込まれるまで待機。
        # 足あとが0件のときは何度リロードしても増えないので、
        # 回数で打ち切る（以前は f_user を取り直しておらず無限ループしていた）。
        refresh_cnt = 0
        while len(f_user) < 1:
          # まず今のページで読み込み完了を待つ。一覧は Ajax で後から入り、
          # スピナーが回っている間は 0 件に見える。読み込みが遅いだけのことが
          # 多いので、すぐリロードせず FOOTPRINT_LOAD_WAIT_SEC 秒まで 1 秒おきに見る。
          for _ in range(FOOTPRINT_LOAD_WAIT_SEC):
            f_user = driver.find_elements(By.CLASS_NAME, value="ds_post_head_main_info")
            if len(f_user):
              break
            time.sleep(1)
          if len(f_user):
            break
          # 待っても出なければリロード。3 回やってダメなら諦める
          # （足あとが本当に 0 件のときは何度やっても増えない）
          if refresh_cnt >= 3:
            print(f"{name}: 足跡ユーザーが見つからないため足跡返しを終了します")
            return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
          print(f"足跡ユーザーが見つかりませんでした（{FOOTPRINT_LOAD_WAIT_SEC}秒待機）。ページをリフレッシュして再度取得します")
          driver.refresh()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(2)
          refresh_cnt += 1
        # user_icon は前の周から引き継がれるため、取り直した一覧の件数を
        # 超えていないか確認する
        if len(f_user) <= user_icon:
          print(f"{name}: 足跡の候補を使い切りました（{user_icon}人目 / 一覧{len(f_user)}件）")
          return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
        name_field = f_user[user_icon].find_element(By.CLASS_NAME, value="ds_like_list_name")
        user_name = name_field.text
        mail_icon = name_field.find_elements(By.TAG_NAME, value="img")
        send_skip_cnt = 0
        while len(mail_icon) or user_name in user_name_list:
          if len(mail_icon):
            # print("***")
            # print(send_skip_cnt)
            user_icon += 1
            # print(f'送信履歴あり {user_name} ~ skip ~')
            send_skip_cnt += 1
            if len(f_user) <= user_icon:
              # ページの最後までスクロール
              human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(0.7)
              f_user = driver.find_elements(By.CLASS_NAME, value="ds_post_head_main_info")
              # スクロールしても増えなければ候補切れ（そのまま添字アクセスすると IndexError）
              if len(f_user) <= user_icon:
                print(f"{name}: 足跡の候補を使い切りました（{user_icon}人目 / 一覧{len(f_user)}件）")
                return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
            name_field = f_user[user_icon].find_element(By.CLASS_NAME, value="ds_like_list_name")
            user_name = name_field.text
            mail_icon = name_field.find_elements(By.TAG_NAME, value="img")

            if send_skip_cnt > 50:
              # print("送れないユーザーが50回続きました")
              return return_cnt
          elif len(user_name_list):
            while user_name in user_name_list:
                # print('重複ユーザー')
                # print("~~~")
                # print(send_skip_cnt)
                send_skip_cnt += 1
                user_icon = user_icon + 1
                if len(f_user) <= user_icon:
                  duplication_user = True
                  break
                name_field = f_user[user_icon].find_element(By.CLASS_NAME, value="ds_like_list_name")
                user_name = name_field.text
                if send_skip_cnt > 19:
                  print("送れないユーザーが20回続きました")
                  return return_cnt
        # 足跡ユーザーをクリック
        human_scroll_into_view(driver, f_user[user_icon])
        time.sleep(0.1)
        # 年齢チェック

        age_elm = f_user[user_icon].find_elements(By.CLASS_NAME, value="ds_like_list_age")
        if not age_elm or not re.search(foot_age_pattern, age_elm[0].text):
          # print("年齢が対象外のユーザーです")
          # print(len(f_user))
          user_icon += 1
          if len(f_user) <= user_icon:
            # ページの最後までスクロール
            human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(0.7)
            f_user = driver.find_elements(By.CLASS_NAME, value="ds_post_head_main_info")
            print(888)
            break
          elif user_icon > 50:
            print("送信条件に当てはまらない足跡リストユーザーが50人を超えました")
            break
          else:
            continue
        if duplication_user:
          name_field = f_user[user_icon+1].find_element(By.CLASS_NAME, value="ds_like_list_name")
          user_name = name_field.text
          user_name_list.append(user_name) 
          f_user[user_icon+1].click()
        else:
          f_user[user_icon].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
        catch_warning_screen(driver)
        # プロフィールを読んでいる形にする（開いて即メッセージは不自然）。
        # 本文チェックより前に一度スクロール＋少し滞在する。
        try:
          human_scroll(driver, random.randint(1, 2))
        except Exception:
          pass
        time.sleep(random.uniform(0.8, 2.5))
        m = driver.find_elements(By.XPATH, value="//*[@id='ds_main']/div/p")
        if len(m):
          print(m[0].text)
          if m[0].text == "プロフィール情報の取得に失敗しました":
              user_icon += 1
              continue
        # 自己紹介文に業者、通報が含まれているかチェック
        if len(driver.find_elements(By.CLASS_NAME, value="translate_body")):
          contains_violations = driver.find_element(By.CLASS_NAME, value="translate_body")
          human_scroll_into_view(driver, contains_violations)  # 自己紹介を読む（ホイールで）
          self_introduction_text = contains_violations.text.replace(" ", "").replace("\n", "")
          ngword_list = ["通報", "業者", "金銭", "条件"]
          if any(ngword in self_introduction_text for ngword in ngword_list):
            print(f'自己紹介文に危険なワードが含まれていました {user_name}')
            if is_pc_mode(driver):
              # PC 版には btn-other が無く、右メニューの「無視登録」から登録する
              regist_ignore_user(driver, wait, user_name)
            else:
              icon_other_div = driver.find_element(By.ID, value="btn-other")
              other_icon = icon_other_div.find_element(By.TAG_NAME, value="img")
              human_click(driver, other_icon)
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
              driver.find_elements(By.CLASS_NAME, value="footer_menu-list-item")[3].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
              regist_mushi = driver.find_element(By.CLASS_NAME, value="input__form__action__button__pink")
              human_click(driver, regist_mushi)
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
            user_name_list.append(user_name)
            send_status = False
        # メッセージ履歴があるかチェック
        if send_status:
          if is_pc_mode(driver):
            # PC 版は下部メニュー(#ds_nav)が無い。履歴があると右メニューの
            # 「メッセージ」(#btn-mail) に mail_history_on が付き「履歴あり」と出る
            # （サイトの profile_detail_list.js が付け外しする）
            btn_mail = driver.find_elements(By.ID, value="btn-mail")
            has_history = bool(btn_mail) and "mail_history_on" in (btn_mail[0].get_attribute("class") or "")
          else:
            has_history = False
            mail_field = driver.find_element(By.ID, value="ds_nav")
            mail_history = mail_field.find_elements(By.ID, value="mail-history")
            if len(mail_history):
              has_history = mail_history[0].value_of_css_property("display") != "none"
          if has_history:
            # print('メール履歴があります')
            # print(user_name)
            user_name_list.append(user_name)
            send_status = False
            mail_icon_cnt += 1
        # メールするをクリック
        if send_status:
          if is_pc_mode(driver):
            # PC 版は右メニューの「メッセージ」(#btn-mail 内のリンク)。
            # サイトの JS がリンクのクリックを受けてメッセージ画面へ移動させる
            send_mail = driver.find_element(By.CSS_SELECTOR, "#btn-mail a")
            human_click(driver, send_mail)
          else:
            send_mail = driver.find_element(By.ID, value="btn-mail")
            send_mail = send_mail.find_element(By.CLASS_NAME, value="icon-float_message")
            send_mail.click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(wait_time)
          # 足跡返しを入力
          
          catch_warning_screen(driver)
          text_area = driver.find_element(By.ID, value="text-message")
          return_foot_message = return_foot_message.format(name=user_name)
          # CDP で実際の打鍵のように入力する（value 直接代入は Bot 判定されるため）
          human_type(driver, text_area, return_foot_message)
          time.sleep(random.uniform(0.3, 0.9))
          # Enter も実打鍵で送る（send_keys("\n") は W3C 経路で insertText と
          # 入力シグネチャが混在するため、human_press_enter に統一）
          human_press_enter(driver)
          time.sleep(random.uniform(0.3, 0.8))

          # 送信（送信前に一呼吸おくのが人間らしい）。
          # 送信ボタンは画面下に固定されたバーの中にあり、ウィンドウが狭いと
          # 画面外にはみ出して空振りするので、横スクロールしてから押す。
          send_mail = driver.find_element(By.ID, value="submitButton")
          human_sleep(0.6, 1.8)
          scroll_into_view_and_click(driver, send_mail, label=f"[{name}] 送信ボタン")
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(wait_time)
          send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
          reload_cnt = 0
          most_recent_msg = send_msg_elem[-1]
          script = """
            var element = arguments[0];

            // 除外するクラスを持つ子要素を取得
            var elementsToRemove = element.querySelectorAll('.transit_info, .message__block__body__time');

            // 一時的に削除
            elementsToRemove.forEach(el => el.remove());

            // 要素Aのテキストを取得
            var textContent = element.textContent.trim();

            // 削除した子要素を元に戻す
            elementsToRemove.forEach(el => element.appendChild(el));

            return textContent;
            """
          most_recent_msg = driver.execute_script(script, most_recent_msg) 
          most_recent_msg_clean = func.normalize_text(most_recent_msg)
          return_foot_message_clean = func.normalize_text(return_foot_message)
          while most_recent_msg_clean != return_foot_message_clean:
            # print(most_recent_msg)
            # print("~~~~~~~~~~~~~~~~~~~~")
            # print(return_foot_message)
            driver.refresh()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(wait_time)
            send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
            reload_cnt += 1
            if reload_cnt == 1:
              driver.refresh()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(wait_time)
              break
          # 画像があれば送信
          try:
            if image_path:
              # 上限つきで待ち、失敗時は確認画面を閉じる（以前は無限ループ）
              send_media_file(driver, wait, name, image_path)
          except Exception as e:
            print("画像の送信に失敗しました", e)
            print(traceback.format_exc())
          return_cnt += 1
          mail_icon_cnt = 0
          user_icon = 0
          now = datetime.now().strftime('%m-%d %H:%M:%S')
          print(f'{name}:足跡返し  ~ {str(return_cnt)} ~ {user_name} {now}')  
          if send_cnt == return_cnt + matching_counted:
            return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
          if daily_limit  <= oneday_total_returnfoot + return_cnt:
            print("足跡返し　送信上限に達しました")
            returnfoot_limit_flug = True
            return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
          # 足あと一覧へ戻る（ブラウザの「戻る」か、マイページ → 足あと。URL は直接開かない）
          if not _back_to_ashiato(driver, wait):
            print(f"{name}: 足あと一覧に戻れないため足跡返しを終了します")
            return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
          time.sleep(random.uniform(1.2, 3.0))
        else:
          user_name_list.append(user_name)
          if not _back_to_ashiato(driver, wait):
            print(f"{name}: 足あと一覧に戻れないため足跡返しを終了します")
            return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
          time.sleep(random.uniform(0.8, 2.0))
          if not is_pc_mode(driver):
            # TOPに戻る（SP 版の従来の動き）。
            # PC 版では戻らない: トップには足あと一覧が無いので、次の周で
            # 足跡ユーザーが見つからず10秒待ち×リロード3回のあと打ち切りになる。
            # 足あと一覧に留まれば、送らなかった相手は user_name_list で飛ばして次へ進める。
            ds_logo = driver.find_element(By.CLASS_NAME, value="ds_logo")
            top_link = ds_logo.find_element(By.TAG_NAME, value="a")
            human_click(driver, top_link)
            # top_link.click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(wait_time)

      # ファイルが存在しているか確認し、削除
      if image_filename:
        if os.path.exists(image_filename):
            os.remove(image_filename)
      if return_cnt == None:
        return_cnt = 0
    except WebDriverException as e:
      print("in return_footpoint")
      error_message = str(e)
      print(error_message)
      if "unexpectedly exited. Status code was: -9" in error_message:
          print("Chromedriverが予期せず終了しました。再起動して起動してください。")
          driver.quit()

    finally: 
      
      # ファイルが存在しているか確認し、削除
      if image_filename:
        if os.path.exists(image_filename):
            os.remove(image_filename)
      if return_cnt == None:
        return_cnt = 0
      
      return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug]
  

  return [matching_counted, type_counted, return_cnt, matching_limit_flug, returnfoot_limit_flug, send_users]
def set_mutidriver_make_footprints(driver,wait):
  # 並びの表示を設定
  # sort_order = driver.find_elements(By.ID, value="kind_select")
  # select = Select(sort_order[0])
  # select.select_by_visible_text("プロフ一覧")
  # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  # time.sleep(1)
  # user_list = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")

  user_list = driver.find_elements(By.CLASS_NAME, value="profile_list_big_item")
  reload_cnt = 0
  while not len(user_list):
    time.sleep(4)
    reload_cnt += 1
    driver.refresh()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    if reload_cnt == 2:
      break
    user_list = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
  if not len(user_list):
    print(f"足跡リストにユーザーがいません")
    return
  user_link = user_list[0].find_elements(By.TAG_NAME, value="a")
  human_click(driver, user_link[0])
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1.5)
  
# ===== 見るだけの寄り道（毎周同じページだけ回る機械っぽさを崩す）=====
# 押してよいのは、この左メニューの項目だけ（本人の指示 2026-12-16）。ページの中のリンク・
# ボタンは一切押さない（他人のプロフ＝足跡、いいね・タイプ、購入・交換、設定に触れないため）。
# メッセージ・タイプ・足あとは「新着」の既読化でメールチェック／返信系の判定を変えうるので入れない。
_WANDER_MENU = ("ホーム", "募集", "ハッピー日記", "マイページ", "プロフ画像検索")


def wander_browse(name, driver, wait, max_pages=2):
  """左メニューの見るだけのページを 1〜max_pages か所開き、ホイールで眺める。開けたページ数を返す。"""
  if not is_pc_mode(driver):
    return 0
  opened = 0
  for label in random.sample(_WANDER_MENU, k=random.randint(1, max_pages)):
    try:
      close_open_modal(driver, wait)
      if not _nav_item_click_pc(label, driver, wait, check_new=False):
        continue
      if catch_warning_screen(driver):
        return opened
      opened += 1
      print(f"[happy] {name}: 寄り道（見るだけ）→ {label}")
      human_scroll(driver, times=random.randint(1, 4))
      if random.random() < 0.3:
        # 少し上へ戻って見直す
        human_wheel(driver, -random.randint(150, 600))
      human_sleep(2.0, 8.0)
    except Exception as e:
      print(f"[happy] {name}: 寄り道で失敗（無視して続行）: {type(e).__name__}: {e}")
  return opened


# ===== 足跡帳（同じ相手に続けて足跡を付けないための記録）=====
# 一覧の「閲覧済み」の印(ds_ribbon)はサーバーが返す look_flag で付く（2026-12-16 に確認）が、
# それでも同じ人へ3周続けて足跡を付けた実ログがあり、印がどのくらいの期間残るかは分からない。
# 1回の足跡付けの中だけの記録(footprinted_names)は次の周に忘れるので、キャラ名ごとの
# ファイルに「相手 → 最後に足跡を付けた時刻」を残し、期間内の相手は印と関係なく飛ばす。
# ポート番号ではなくキャラ名で分けるので、別のポートで同じキャラを動かしても引き継がれる
# （同じキャラを2つのポートで同時に動かす運用はしない前提）。
HAPPY_FOOT_REVISIT_DAYS = 3      # 同じ相手にもう一度足跡を付けてよいまでの日数（本人の指示 2026-12-16）
HAPPY_FOOT_LOG_SKIP_LIMIT = 100  # 足跡帳に載っている相手がこの人数続いたら、この周は打ち切る
HAPPY_FOOT_LOG_DIR = os.path.join(
  os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logs", "happy_foot_log")

# プロフ一覧の1行から、相手を見分ける材料を読む（読むだけ。クリックはしない）
_FOOT_ROW_INFO_JS = r"""
const li = arguments[0];
const q = s => li.querySelector(s);
const txt = el => el ? el.textContent.replace(/\s+/g, ' ').trim() : '';
const thumb = q('.ds_thum_contain');
return {
  bg: thumb ? [thumb.style.backgroundImage, thumb.getAttribute('data-bg')].join(' ') : '',
  name: txt(q('.ds_post_body_name_small')),
  age: txt(q('.last_login_message_small')),
  appeal: txt(q('.ds_appeal_child_textBox')),
};
"""


def _foot_log_path(name):
  safe = re.sub(r'[\\/:*?"<>|\s]', "_", name or "").strip("._") or "_unknown"
  return os.path.join(HAPPY_FOOT_LOG_DIR, f"{safe}.json")


def load_foot_log(name):
  """キャラの足跡帳 {相手キー: 最後に足跡を付けた時刻(epoch秒)} を読む。期間切れは捨てる。"""
  try:
    with open(_foot_log_path(name), encoding="utf-8") as f:
      data = json.load(f)
  except FileNotFoundError:
    return {}
  except Exception as e:
    print(f"[足跡帳] {name}: 読み込みに失敗したので空から始めます: {type(e).__name__}: {e}")
    return {}
  cutoff = time.time() - HAPPY_FOOT_REVISIT_DAYS * 86400
  return {k: t for k, t in (data or {}).items() if isinstance(t, (int, float)) and t >= cutoff}


def save_foot_log(name, log):
  """足跡帳を書き込む（途中で落ちても壊れないよう、一時ファイルに書いてから置き換える）。"""
  try:
    os.makedirs(HAPPY_FOOT_LOG_DIR, exist_ok=True)
    path = _foot_log_path(name)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
      json.dump(log, f, ensure_ascii=False, indent=0)
    os.replace(tmp, path)
  except Exception as e:
    print(f"[足跡帳] {name}: 書き込みに失敗（足跡付けは続行）: {type(e).__name__}: {e}")


def foot_row_keys(driver, row):
  """プロフ一覧の1行から、相手を見分けるキーを作る。

  一覧のリンクは「上から何番目か」(idx=N) しか持っていないので、行の中身で見分ける:
    - img: プロフ画像のファイル名（例 251010-1422376394）。画像を変えない限り同じ
    - txt: 名前＋年代・地域＋自己紹介の書き出し（画像なしの人・画像を変えた人用）
  どちらか一方でも足跡帳に載っていれば「足跡済み」とみなす。
  """
  try:
    info = driver.execute_script(_FOOT_ROW_INFO_JS, row) or {}
  except Exception:
    return []
  keys = []
  m = re.search(r"pict\.happymail\.co\.jp/\S*?/([^/\s\"')]+?)\.(?:jpe?g|png|gif|webp)", info.get("bg") or "")
  if m:
    keys.append(f"img:{m.group(1)}")
  if info.get("name"):
    keys.append("txt:" + "|".join([info["name"], info.get("age") or "", (info.get("appeal") or "")[:40]]))
  return keys


def mutidriver_make_footprints(name,login_id, password, driver,wait, mf_cnt, type_cnt):
  """プロフ一覧から mf_cnt 人に足跡を付ける。実際に足跡を付けた人数を返す。"""
  done_cnt = 0   # 実際にプロフを開いた（足跡を付けた）人数
  pc = is_pc_mode(driver)
  # 毎回トップを経由しない（左メニューの「プロフ一覧検索」はどのページにもある）。
  # URL を直接開く移動はしない。
  if "mbmenu.php" not in driver.current_url and random.random() < 0.4:
    close_open_modal(driver, wait)
    go_home(driver, wait)
    time.sleep(random.uniform(0.5, 1.5))
  # 足跡と足跡の待機時間の範囲。実際の値は足跡1件ごとに引き直す（下の for ループ内）
  wait_min, wait_max = 0.25, 1.77
  wait_time = random.uniform(wait_min, wait_max)
  warning = catch_warning_screen(driver)
  bottom_scroll_cnt = 0
  if warning:
    print(f"{name} :{warning}")
  # print("足跡付け前のurl確認")
  # print(driver.current_url)
  mail_icon_cnt = 0
  user_icon = 0
  # この周で足跡を付けた相手。一覧が再読込されてインデックスがずれても
  # 同じ人を二度処理しないよう名前でも記録する。
  footprinted_names = []
  # 周をまたいだ記録（足跡帳）。HAPPY_FOOT_REVISIT_DAYS 日以内に足跡を付けた相手は飛ばす
  foot_log = load_foot_log(name)
  foot_log_skip_cnt = 0   # 足跡帳に載っていて飛ばした人数（続いた分）
  click_fail_cnt = 0      # プロフを押せなかった回数
  # num = random.randint(8)
  nav_flug = nav_item_click("プロフ検索", driver, wait)
  if not nav_flug:
    print(f"{name} :プロフ検索に移動できないため、足跡付けをやめます")
    return done_cnt
    # print(driver.current_url)
    # print(f"{name} {login_id} {password}  でログインします")
    # login_flug = login(name, login_id, password, driver, wait,)
    # if login_flug:
    #   print(f"{name} ::{login_flug}") 
    # warning = catch_warning_screen(driver)
    # if warning:
    #   print(f"{name} :::{warning}")
    #   return
    # print(f"{name}のログインに成功しました")
    # print(driver.current_url)
    # nav_flug = nav_item_click("プロフ検索", driver, wait)
    # return
  print(f"{mf_cnt}件足あと {type_cnt}件タイプ付けします")
  while done_cnt < mf_cnt:
    # 足跡1件ごとに待機時間を引き直す（周内で同じ間隔が続くと機械的に見えるため）
    wait_time = random.uniform(wait_min, wait_max)
    catch_warning_screen(driver)
    # 並びの表示を設定
    if pc:
      # PC 版の .active は一覧の外枠(tab-content)で子が行ではないため、行の有無で判定する。
      # 左メニューの「プロフ一覧検索」から入っても表示は「プロフ画像」のままなので、
      # kind_select で「プロフ一覧」に切り替える（profile_list.php?view=0 に移る）。
      need_list_view = not driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
    else:
      active_tab = driver.find_elements(By.CLASS_NAME, value="active")
      if not len(active_tab):
        print("アクティブなタブが見つかりません")
        print(driver.current_url)
        time.sleep(2)
        driver.refresh()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
        active_tab = driver.find_elements(By.CLASS_NAME, value="active")

      children = active_tab[0].find_elements(By.XPATH, "./*")
      need_list_view = not all("ds_user_post_link_item_r" in child.get_attribute("class") for child in children)
    if need_list_view:
      sort_order = driver.find_elements(By.ID, value="kind_select")
      if len(sort_order):
        select = Select(sort_order[0])
        if select.first_selected_option.text != "プロフ一覧":
          print("表示形式を「プロフ一覧」に切り替えます")
          select.select_by_visible_text("プロフ一覧")
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          # 表示切替は Ajax のことがあり readyState が変わらないため、
          # 一覧が実際に描画されるまで待つ
          for _ in range(15):
            time.sleep(1)
            if driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r"):
              break
    login_users_wait_cnt = 0
    login_users = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
    while len(login_users) == 0:
      time.sleep(1)
      login_users = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
      login_users_wait_cnt += 1
      if login_users_wait_cnt == 3:
        print(f"{name}: プロフ一覧のユーザーを取得できませんでした（表示形式を確認してください）")
        return done_cnt
    # user_icon は前の周から引き継がれるのに login_users は毎周取り直すため、
    # 足跡を付けた分だけ user_icon が進むと一覧の件数を超えて IndexError になる。
    # 足りなければ下までスクロールして読み込み、それでも足りなければ打ち切る。
    if len(login_users) <= user_icon:
      human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2.0)
      login_users = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
      if len(login_users) <= user_icon:
        print(f"{name}: 候補を使い切りました（{user_icon}人目 / 一覧{len(login_users)}件）")
        return done_cnt
    name_field = login_users[user_icon].find_element(By.CLASS_NAME, value="ds_post_body_name_small")
    user_name = name_field.text
    mail_icon = name_field.find_elements(By.TAG_NAME, value="img")
    while len(mail_icon):
      # print(f'送信履歴あり {user_name}　~ skip ~')
      mail_icon_cnt += 1
      user_icon += 1
      # # メールアイコンが5つ続いたら終了
      if mail_icon_cnt == 5:
        if pc:
          # PC 版にはロゴ(ds_logo)が無いので左メニューの「ホーム」で戻る
          go_home(driver, wait)
        else:
          ds_logo = driver.find_element(By.CLASS_NAME, value="ds_logo")
          top_link = ds_logo.find_element(By.TAG_NAME, value="a")
          try:
            top_link.click()
          except ElementClickInterceptedException:
            human_click(driver, top_link)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
        print("送信履歴のあるユーザーが5回続きました")
        return done_cnt
      # user_icon を進めた直後なので、一覧の件数を超えていないか確認する
      if len(login_users) <= user_icon:
        human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2.0)
        login_users = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
        if len(login_users) <= user_icon:
          print(f"{name}: 候補を使い切りました（{user_icon}人目 / 一覧{len(login_users)}件）")
          return done_cnt
      name_field = login_users[user_icon].find_element(By.CLASS_NAME, value="ds_post_body_name_small")
      user_name = name_field.text
      mail_icon = name_field.find_elements(By.TAG_NAME, value="img")
    # 「5つ続いたら」なので、メールアイコンの無い行に来たら数え直す
    # （足跡帳で一覧の奥まで見るようになり、通算で数えると早々に打ち切られるため）
    mail_icon_cnt = 0
    # user_icon を進めた結果リストを超えることがあるので、ここで一覧を取り直す
    if len(login_users) <= user_icon:
      human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1.0)
      login_users = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
      if len(login_users) <= user_icon:
        print(f"{name}: 候補を使い切りました（{user_icon}人目）")
        return done_cnt
    candidate_footprint = login_users[user_icon]
    while "ds_ribbon" in candidate_footprint.get_attribute("class"):
      # print(f"✅ {user_name} 確認済み")
      user_icon += 1
      # 一覧が増えなくなっても抜けられるよう回数で打ち切る
      # （以前は while の中だけで数えていたため、増えない一覧だと無限に回った）
      while len(login_users) <= user_icon:
        if bottom_scroll_cnt >= 5:
          break
        human_scroll_to_bottom(driver)  # 一覧の続きを読み込ませる（ホイールで下まで）
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(3)
        login_users = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
        bottom_scroll_cnt += 1

      if len(login_users) <= user_icon:
        print(f"{name}: ユーザーが見つかりません（{user_icon}人目 / 一覧{len(login_users)}件）")
        return done_cnt

      candidate_footprint = login_users[user_icon]
      name_field = login_users[user_icon].find_element(By.CLASS_NAME, value="ds_post_body_name_small")
      user_name = name_field.text
    # この周で既に足跡を付けた相手なら飛ばす（一覧再読込でインデックスが
    # 巻き戻っても二重に付けないため）
    if user_name and user_name in footprinted_names:
      print(f"{name}:足跡済みのためスキップ {user_name}")
      user_icon += 1
      continue
    # 足跡帳（周をまたいだ記録）に載っている相手も飛ばす。飛ばすだけなので件数(done_cnt)は減らない
    row_keys = foot_row_keys(driver, candidate_footprint)
    if any(k in foot_log for k in row_keys):
      foot_log_skip_cnt += 1
      if foot_log_skip_cnt >= HAPPY_FOOT_LOG_SKIP_LIMIT:
        print(f"{name}: 足跡帳に載っている相手が{foot_log_skip_cnt}人続いたので、この周の足跡付けは終わります")
        return done_cnt
      user_icon += 1
      continue
    if foot_log_skip_cnt:
      print(f"{name}: {HAPPY_FOOT_REVISIT_DAYS}日以内に足跡を付けた相手を{foot_log_skip_cnt}人飛ばしました")
      foot_log_skip_cnt = 0
    human_scroll_into_view(driver, candidate_footprint)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    catch_warning_screen(driver)
    # CDP で実際のマウス操作を再現してクリックする（JS クリックは isTrusted:false で Bot 判定されるため）。
    # 絞り込みバー(filter_wrapper)に遮られた場合は human_click 内でフォールバックする。
    target_link = candidate_footprint.find_element(By.TAG_NAME, "a")
    if not human_click(driver, target_link):
      # 押せなかった＝プロフは開いていない（一覧のまま）。この人は飛ばして次へ
      click_fail_cnt += 1
      if click_fail_cnt >= 3:
        print(f"{name}: プロフを押せないことが3回あったので、この周の足跡付けは終わります")
        return done_cnt
      print(f"{name}: {user_name} のプロフを押せなかったので次の相手へ進みます")
      user_icon += 1
      continue
    # ここで足跡が付く。足跡帳に記録してすぐ保存する（この後で落ちても記録が残るように）
    done_cnt += 1
    _ts = time.time()
    for _k in row_keys:
      foot_log[_k] = _ts
    save_foot_log(name, foot_log)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    catch_warning_screen(driver)
    type_flug = False
    if type_cnt > 0:
      type_button = driver.find_elements(By.ID, value="btn-type")
      type_loop_cnt = 0
      while not len(type_button):
        time.sleep(4)
        type_button = driver.find_elements(By.CLASS_NAME, value="btn-type")
        type_loop_cnt += 1
        if type_loop_cnt == 4:
          break
      # PC 版はタイプ済みだとボタンが灰色(type_btn_color_gray)になり、押しても何も起きない
      already_typed = bool(type_button) and pc and bool(
        type_button[0].find_elements(By.CLASS_NAME, value="type_btn_color_gray"))
      if already_typed:
        print(f"{name}: タイプ済みのためタイプはしません {user_name}")
      elif len(type_button):
        human_click(driver, type_button[0])
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(4)
        type_cnt -= 1
        type_flug = True
    now = datetime.now().strftime('%m-%d %H:%M:%S')
    if type_flug:
      print(f'{name}:足跡付け＋タイプ付け  {user_name}  {now}')
    else:
      print(f'{name}:足跡付け,  {user_name}  {now}')
    # プロフを開いたら実際に読んでいるように滞在・スクロールする
    # （開いて即戻るのは閲覧行動として不自然なため）
    human_dwell(driver, random.choice(["low", "normal", "normal", "high"]))
    if pc:
      # PC 版の「戻る」(ds_link_back) は profile_list.php（表示形式なし）へ飛ぶので、
      # 毎回「プロフ画像」表示に戻って切り替え直しになる。ブラウザの「戻る」で
      # 直前の一覧（?view=0 のプロフ一覧）に戻る。
      try:
        driver.back()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
      except Exception as e:
        print(f"{name}: 「戻る」で一覧へ戻れませんでした（左メニューから開き直します）: {type(e).__name__}")
    else:
      # 戻るリンクはページによって無いことがあるので、無ければ一覧へ直接戻る
      back_links = driver.find_elements(By.CLASS_NAME, value="ds_link_back")
      if back_links:
        human_click(driver, back_links[0])
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
    # 一覧（profile_list.php）に戻れていなければ、左メニューの「プロフ一覧検索」から開き直す
    # （URL は直接開かない。表示形式は次の周の頭で「プロフ一覧」に切り替える）。
    # プロフィール画面（profile_detail_list.php）に留まると次の周で行が見つからない。
    if pc:
      need_back_to_list = "profile_list.php" not in driver.current_url
    else:
      need_back_to_list = ("profile_list.php" not in driver.current_url
                           and "profile_detail_list.php" not in driver.current_url)
    if need_back_to_list:
      if not nav_item_click("プロフ検索", driver, wait):
        print(f"{name}: プロフ一覧に戻れないため足跡付けを終了します")
        return done_cnt
      time.sleep(wait_time)
    # 次の相手へ進める。これが無いと毎回 login_users[user_icon] が同じ人を指し、
    # 同一ユーザーに何度も足跡を付けてしまう（実ログで「り」に5回連続）。
    # 足跡済みの印(ds_ribbon)はページ再取得まで反映されないため、
    # インデックス側で確実に進める。
    footprinted_names.append(user_name)
    user_icon += 1

    # if not "https://happymail.co.jp/sp/app/html/profile_detail_list.php?a=a&from=prof&idx=" in driver.current_url:
    #   driver.get("https://happymail.co.jp/sp/app/html/profile_detail_list.php?a=a&from=prof&idx=1")
    #   if "https://happymail.co.jp/sp/app/html/profile_list.php" in driver.current_url:
    #     set_mutidriver_make_footprints(driver,wait)    
    # # ユーザ名を取得
    # user_name = driver.find_elements(By.CLASS_NAME, value="ds_user_display_name")
    # if user_name:
    #   user_name = user_name[0].text
    # else:
    #   print(f"{name} {login_id} {password}  でログインします")
    #   login_flug = login(name, login_id, password, driver, wait,)
    #   if login_flug:
    #     print(f"{name} ::{login_flug}")
    #     break
    #   warning = catch_warning_screen(driver)
    #   if warning:
    #     print(f"{name} :::{warning}")
    #     break
    #   print(f"{name}のログインに成功しました")
    #   print(driver.current_url)
    #   nav_flug = nav_item_click("プロフ検索", driver, wait)
    #   if not nav_flug:
    #     break
    #   set_mutidriver_make_footprints(driver,wait)
    #   print("スクショします")
    #   filename = f'screenshot_{time.strftime("%Y%m%d_%H%M%S")}.png'
    #   driver.save_screenshot(filename)
    #   user_name = "取得に失敗しました"
    # # タイプ実装
    # like_age_list = [
    #   "18~19歳", "20代前半", "20代半ば", "20代後半",
    # ]
    # like_height_list = [
    #   "〜149", "150〜154", "155〜159", "160〜164","165〜169"
    #   "170～174", "160～164", "165~169",
    # ]
    # like_etc_list = [
    #   "実家暮らし", "100〜300万円", "かわいい系", 
    # ]
    # active_profiles = driver.find_elements(By.CLASS_NAME, value="swiper-slide-active")
    # if len(active_profiles):
    #   user_profiles = active_profiles[0].find_elements(By.CLASS_NAME, value="ds_profile_select_choice")
    #   age_like = False
    #   height_like = False
    #   etc_like = False
    #   type_flug = False
    #   type_age, type_height, etc_type = "", "", ""
    #   for i in user_profiles:
    #     text = i.text.strip()
    #     if text in like_age_list:
    #       # print("✅ 年齢一致しました！ →", text)
    #       type_age = text
    #       age_like = True
    #     if text in like_height_list:
    #       # print("✅ 身長一致しました！ →", text)
    #       type_height = text
    #       height_like = True
    #     if text in like_etc_list:
    #       # print("✅ その他一致しました！ →", text)
    #       etc_type = text
    #       etc_like = True
    #   if age_like:
    #     if height_like:
    #       if etc_like:
    #       # age_like,type_height,etc_typeがそれぞれFalseじゃなければprintで表示する
    #         print(f"✅ タイプ一致しました！{user_name} {type_age} {type_height} {etc_type}")
    #         type_flug = True
    #   if type_flug:
    #     type_button = driver.find_elements(By.ID, value="btn-type")
    #     type_loop_cnt = 0
    #     while not len(type_button):
    #       time.sleep(4)
    #       type_button = driver.find_elements(By.CLASS_NAME, value="btn-type")
    #       type_loop_cnt += 1
    #       if type_loop_cnt == 4:
    #         break
    #     if len(type_button):
    #       driver.execute_script("arguments[0].click();", type_button[0])
    #       wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #       time.sleep(4)
    # mail_button = driver.find_elements(By.ID, value="btn-mail")
    # if not len(mail_button):
    #   print(f"{name}")
    #   print("メールをするボタンが見つかりません")
    #   current_url = driver.current_url
    #   # print(f"現在のURL: {current_url}")
    #   # print(driver.current_url)
    #   time.sleep(7)
    #   # ユーザ名を取得
    #   user_name = driver.find_elements(By.CLASS_NAME, value="ds_user_display_name")
    #   if user_name:
    #     user_name = user_name[0].text
    #   else:
    #     user_name = "取得に失敗しました"
    #   mail_button = driver.find_elements(By.CLASS_NAME, value="btn-mail")
    #   print(user_name)
    #   print(len(mail_button))
    #   time.sleep(1.5)
    # mail_button = mail_button[0].find_elements(By.TAG_NAME, value="a")
    # if len(mail_button):
    #   driver.execute_script("arguments[0].click();", mail_button[0])
    #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #   time.sleep(1.5)
    #   driver.back()
    #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #   time.sleep(1)
    #   now = datetime.now().strftime('%m-%d %H:%M:%S')
    #   print(f'{name}:足跡付け,  {user_name}  {now}')
    #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #   time.sleep(wait_time)
    #   warning_pop = catch_warning_screen(driver)
    #   if warning_pop:
    #     print(f"{name}：警告画面が出ている可能性があります")
    #     print(warning_pop)
    #     break
    #   swiper_button = driver.find_elements(By.CLASS_NAME, value="swiper-button-next")
    #   if not len(swiper_button):
    #     break
    #   driver.execute_script("arguments[0].click();", swiper_button[0])
    #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #   time.sleep(1)
    #   catch_warning_screen(driver)
  return done_cnt


def make_footprints(name, happymail_id, happymail_pass, driver, wait, foot_count):
  wait_time = random.uniform(2, 5)
  login(name, happymail_id, happymail_pass, driver, wait)
  warinig_flug = catch_warning_screen(driver)
  if warinig_flug:
    print(f"{name}:警告画面が出ている可能性があります")
    return
  # プロフ検索をクリック
  nav_flug = nav_item_click("プロフ検索", driver, wait)
  if not nav_flug:
    return
  # 並びの表示を設定
  sort_order = driver.find_elements(By.ID, value="kind_select")
  select = Select(sort_order[0])
  select.select_by_visible_text("プロフ一覧")
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(wait_time)
  foot_counted = 0
  for i in range(50):
    warinig_flug = catch_warning_screen(driver)
    if warinig_flug:
      print(f"{name}:警告画面が出ている可能性があります")
      return
    user_list = driver.find_elements(By.CLASS_NAME, value="ds_user_post_link_item_r")
    # print(f"ユーザーリストの数{len(user_list)}")
    if not len(user_list):
        print("ユーザーリストの取得に失敗しました")
        break
    mail_icon_flag = True
    mail_icon_try_cnt = 0
    while mail_icon_flag:
      # インデックスがリストの範囲外でないか確認
      if i >= len(user_list):
        break        
      user = user_list[i]
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", user)
      mail_icon_parent = user.find_elements(By.CLASS_NAME, value="text-male")
      mail_icon = mail_icon_parent[0].find_elements(By.TAG_NAME, value="img")
      print(f"メールアイコンの数{len(mail_icon)}")
      if  not len(mail_icon):
        mail_icon_flag = False
        break
      mail_icon_try_cnt += 1
      if mail_icon_try_cnt == 10:
          print("送信済ユーザーが10件続きました")
          break
    if i >= len(user_list):
      return
    user = user_list[i]
    # 閲覧済みユーザーをスキップ
    before_content = driver.execute_script(
    'return window.getComputedStyle(arguments[0], "::before").getPropertyValue("content");',
    user
    )
    if before_content != "none":
      continue

    user_link = user.find_elements(By.TAG_NAME, value="a")
    loader = driver.find_elements(By.CLASS_NAME, "loader")
    # loaderが表示されている場合は待機
    if len(loader):
      print("loaderが表示されています")      
      WebDriverWait(driver, 10).until_not(
        EC.presence_of_element_located((By.CLASS_NAME, "loader"))
      )
    user_link[0].click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    catch_warning_screen(driver)
    # ユーザ名を取得
    user_name = driver.find_elements(By.CLASS_NAME, value="ds_user_display_name")
    if user_name:
      user_name = user_name[0].text
    else:
      user_name = "取得に失敗しました"
    # タイプ
    # ランダムな数値を生成し、実行確率と比較
    type_flag = False
    # 実行確率
    probability = 0.01
    execution_probability = probability
    if random.random() < execution_probability:
      type_button = driver.find_element(By.ID, value="btn-type")
      type_button.click()
      type_flag = True
      time.sleep(2)
    # いいね
    # # ランダムな数値を生成し、実行確率と比較
    # like_flag = False
    # # 実行確率
    # execution_probability = probability
    # if random.random() < execution_probability:
    #   others_icon = driver.find_elements(By.CLASS_NAME, value="icon-profile_other_on")
    #   others_icon[0].click()
    #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #   time.sleep(1)
    #   like_icon = driver.find_elements(By.ID, value="btn-like")
    #   like_icon_classes = like_icon[0].get_attribute("class")
    #   if not "disabled" in like_icon_classes:
    #     like_flag = True
    #     # footer_menu-list-item-link
    #     like = like_icon[0].find_elements(By.CLASS_NAME, value="footer_menu-list-item-link")
    #     like[0].click()
    #     wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #     time.sleep(2)
    #     like_cancel = driver.find_elements(By.CLASS_NAME, value="modal-cancel")
    #     while not len(like_cancel):
    #        time.sleep(1)
    #        like_cancel = driver.find_elements(By.CLASS_NAME, value="modal-cancel")
    #     like_cancel[0].click()
    #     wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #     time.sleep(2)
    # print(f'{name}:足跡付け{i+1}件, いいね:{like_flag}、タイプ{type_flag}  {user_name}')
    # print(f'{name}:足跡付け{i+1}件, タイプ{type_flag}  {user_name}')
    now = datetime.now().strftime('%m-%d %H:%M:%S')
    foot_counted += 1
    print(f'{name}:足跡付け{foot_counted}件,  {user_name}  {now}')
    if foot_counted >= foot_count:
        return
    # 戻る
    catch_warning_screen(driver)
    back = driver.find_elements(By.CLASS_NAME, value="ds_prev_arrow")
    human_click(driver, back[0])
    # back[0].click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1.5)
    # たまに変なページに遷移するのでurl確認
    current_url = driver.current_url
    # 特定の文字列で始まっているか確認
    if not current_url.startswith("https://happymail.co.jp/sp/app/html/profile_list.php"):
        # print("URLは指定した文字列で始まっていません。")
        driver.get("https://happymail.co.jp/sp/app/html/profile_list.php")
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)


def send_fst_message(happy_user_list, driver, wait):
  for user_info in happy_user_list:
    name,login_id, passward, fst_message, mail_img = user_info
    limit_cnt = 1
    driver.delete_all_cookies()
    driver.get("https://happymail.jp/login/")
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    wait_time = random.uniform(3, 6)
    time.sleep(wait_time)
    id_form = driver.find_element(By.ID, value="TelNo")
    id_form.send_keys(login_id)
    pass_form = driver.find_element(By.ID, value="TelPass")
    pass_form.send_keys(passward)
    time.sleep(wait_time)
    send_form = driver.find_element(By.ID, value="login_btn")
    send_form.click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    #リモーダル画面が開いていれば閉じる
    catch_warning_screen(driver)
    # # プロフ検索をクリック
    nav_list = driver.find_element(By.ID, value='ds_nav')
    seach_profile = nav_list.find_element(By.LINK_TEXT, "プロフ検索")
    seach_profile.click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    send_cnt = 0
    user_colum = 0
    # 並びの表示を設定
    sort_order = driver.find_elements(By.ID, value="kind_select")
    select = Select(sort_order[0])
    select.select_by_visible_text("プロフ一覧")
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(wait_time)
    
    while send_cnt < limit_cnt:
      # ユーザーをクリック
      users = driver.find_elements(By.CLASS_NAME, value="ds_thum_contain")
      # print('取得したユーザー数')
      # print(len(users))
      styles = users[user_colum].get_attribute('style')
      e = driver.find_elements(By.CLASS_NAME, value="ds_mb2p")
      age_text = e[user_colum].find_elements(By.CLASS_NAME, value="ds_post_body_age_small")
      while not "20" in age_text[0].text:
        user_colum += 1
        e = driver.find_elements(By.CLASS_NAME, value="ds_mb2p")
        age_text = e[user_colum].find_elements(By.CLASS_NAME, value="ds_post_body_age_small")
        if user_colum == len(users):
          break
          
      # 画像なしのユーザーを探す
      # while "noimage" not in styles:
      #   user_colum += 1
      #   print(user_colum)
      #   styles = users[user_colum].get_attribute('style')
      
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", users[user_colum])
      users[user_colum].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(wait_time)
      send_status = True
      m = driver.find_elements(By.XPATH, value="//*[@id='ds_main']/div/p")
      if len(m):
        print(m[0].text)
        if m[0].text == "プロフィール情報の取得に失敗しました":
            send_status = False
            user_colum += 1
      # 自己紹介文に業者、通報が含まれているかチェック
      if len(driver.find_elements(By.CLASS_NAME, value="translate_body")):
        contains_violations = driver.find_element(By.CLASS_NAME, value="translate_body")
        driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", contains_violations)
        self_introduction_text = contains_violations.text.replace(" ", "").replace("\n", "")
        ngword_list = ["通報", "業者", "金銭", "条件"]
        if any(ngword in self_introduction_text for ngword in ngword_list):
          print('自己紹介文に危険なワードが含まれていました')
          send_status = False
          user_colum += 1
      # メール送信
      if send_status:
        do_mail_icon = driver.find_elements(By.CLASS_NAME, value="ds_profile_target_btn")
        human_click(driver, do_mail_icon[0])
        # 初めましてメッセージを入力（value/send_keys 直書きは Bot 判定の材料なので CDP 入力に統一）
        text_area = driver.find_element(By.ID, value="text-message")
        human_type(driver, text_area, fst_message)
        # 送信
        send_mail = driver.find_element(By.ID, value="submitButton")
        # 画面外で空振りしないよう横スクロールしてから押す
        scroll_into_view_and_click(driver, send_mail, label=f"[{name}] 送信ボタン")
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
        # 画像があれば送信
        # mail_img = setting.debug_img
        if mail_img:
          # 上限つきで待ち、失敗時は確認画面を閉じる（以前は無限ループ）
          send_media_file(driver, wait, name, mail_img)
        send_cnt += 1
        user_colum += 1
        print(f"fst_message {name}~{send_cnt}~")
      driver.get("https://happymail.co.jp/sp/app/html/profile_list.php")
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(wait_time)
      # リモーダル画面が出たら閉じる
      remodal = driver.find_elements(By.CLASS_NAME, value="remodal-close")
      if len(remodal):
        print('リモーダル画面')
        remodal[0].click()
        time.sleep(wait_time)
    
  print("fstmail end")
  

def check_new_mail(happy_info, driver, wait, android=False):
  return_list = []
  name = happy_info["name"]
  login_id = happy_info["login_id"]
  login_pass = happy_info["password"]
  fst_message = happy_info["fst_message"]
  conditions_message = happy_info["second_message"]   
  return_foot_message = happy_info["return_foot_message"]   
  # if name != 'ゆっこ':
  #    return
  print(f"{name} チェック開始")
  if not login_id:
    print(f"{name}のログインIDを取得できませんでした")
    return
  wait_time = random.uniform(2, 5)
  # login(name, login_id, login_pass, driver, wait)
  warinig_flug = catch_warning_screen(driver)
  if warinig_flug:
    print(f"{name}:警告画面が出ている可能性があります")
    return_list.append(f"ハッピーメール　{name}:警告画面が出ている可能性があります")
    return return_list
  # 画像チェック
  top_img_element = driver.find_elements(By.CLASS_NAME, value="ds_mypage_user_image")
  if len(top_img_element):
     top_img = top_img_element[0].get_attribute("style")
     if "noimage" in top_img:
        print(f"ハッピーメール、{name}のトップ画の設定がNoImageです")
        return_list.append(f"ハッピーメール、{name}のトップ画の設定がNoImageです")
  new_message_flug = nav_item_click("メッセージ", driver, wait)
  if "新着メールなし" == new_message_flug:
    return None
  elif not new_message_flug:
    print(driver.current_url)
    print(f"{name} {login_id} {login_pass}  でログインします")
    login_flug = login(name, login_id, login_pass, driver, wait,)
    if login_flug:
      print(f"{name} ::{login_flug}") 
    warning = catch_warning_screen(driver)
    if warning:
      print(f"{name} :::{warning}")
      return
    print(f"{name}のログインに成功しました")
    print(driver.current_url)
    nav_flug = nav_item_click("プロフ検索", driver, wait)
    if not nav_flug:
      print(12345689)
      return
  else:  
  # 新着があった
  # if True:
    #  未読のみ表示
     only_new_message = driver.find_elements(By.CLASS_NAME, value="ds_message_tab_item")[1]
     only_new_message.click()
     time.sleep(1)
     new_mail = driver.find_elements(By.CLASS_NAME, value="ds_message_list_mini")  
     if not len(new_mail):
         list_load = driver.find_elements(By.ID, value="load_bL")
         if len(list_load):
          list_load[0].click()
         time.sleep(2)
    #  新着がある間はループ
     
     while len(new_mail):
    #  while True:
        date = new_mail[0].find_elements(By.CLASS_NAME, value="ds_message_date") 
        date_numbers = re.findall(r'\d+', date[0].text)
        if not len(date_numbers):
           for_minutes_passed = True
        else:
          now = datetime.today()
          arrival_datetime = datetime(
            year=now.year,
            month=now.month,
            day=now.day,
            hour=int(date_numbers[0]),
            minute=int(date_numbers[1])
          )
          elapsed_time = now - arrival_datetime
          # print(f"メール到着からの経過時間{elapsed_time}")
          # 4分経過しているか
          # if True:
          if elapsed_time >= timedelta(minutes=4):
             for_minutes_passed = True
          else:
             for_minutes_passed = False
        if for_minutes_passed:
        # if True:
          # print("4分以上経過しているメッセージあり")          
          new_mail[0].click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(2)
          catch_warning_screen(driver)
          user_name = driver.find_elements(By.CLASS_NAME, value="app__navbar__item--title")[1]
          user_name = user_name.text
          send_message = driver.find_elements(By.CLASS_NAME, value="message__block--send")    
         
          if len(send_message):
            chara_img_senf_flug = send_message[-1].find_elements(By.CLASS_NAME, value="attached_photo_link")
            if len(chara_img_senf_flug):
              # print("画像あり")
              sent_text_element = send_message[-2]
            else:
              sent_text_element = send_message[-1]            
            script = """
            var element = arguments[0];

            // 除外するクラスを持つ子要素を取得
            var elementsToRemove = element.querySelectorAll('.transit_info, .message__block__body__time');

            // 一時的に削除
            elementsToRemove.forEach(el => el.remove());

            // 要素Aのテキストを取得
            var textContent = element.textContent.trim();

            // 削除した子要素を元に戻す
            elementsToRemove.forEach(el => element.appendChild(el));

            return textContent;
            """
            text_without_children = driver.execute_script(script, sent_text_element) 
            send_text = text_without_children
            # print("<<<<<<<<<<<send_text>>>>>>>>>>>>>")
            # print("<<<<<<<<<<<fst_message>>>>>>>>>>>>>")
            # print(fst_message)
            # print("<<<<<<<<<<<return_foot_message>>>>>>>>>>>>>")
            # print(return_foot_message)
            # 改行と空白を削除
            send_text_clean = func.normalize_text(send_text)
            fst_message_clean = func.normalize_text(fst_message)
            return_foot_message_clean = func.normalize_text(return_foot_message)
            conditions_message_clean = func.normalize_text(conditions_message)
            
            # 変換後のデバッグ表示
            # print("---------------------------------------")
            # print(f"変換後のsend_text: {repr(send_text_clean)}")
            # print("---------------------------------------")
            # print(f"変換後のfst_message: {repr(fst_message_clean)}")
            # print("---------------------------------------")
            # print(f"変換後のreturn_foot_message: {repr(return_foot_message_clean)}")
            
            # print("---------------------------------------")
            # print(fst_message_clean == send_text_clean)
            # print("---------------------------------------")
            # print(return_foot_message_clean == send_text_clean)
            # print("---------------------------------------")
            # print("募集メッセージ" in send_text)
            if fst_message_clean == send_text_clean or return_foot_message_clean == send_text_clean or "募集メッセージ" in send_text_clean:
              if conditions_message:
                text_area = driver.find_element(By.ID, value="text-message")
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
                # text_area.send_keys(return_foot_message)
                # （旧 document.body.click() は JS クリックで isTrusted:false。
                #  メニューを閉じるのは human_type 内の実クリック（フォーカス）が兼ねる）
                time.sleep(0.5)
                human_type(driver, text_area, conditions_message)
                time.sleep(0.5)
                human_press_enter(driver)
                time.sleep(0.5)
                # 送信
                send_mail = driver.find_element(By.ID, value="submitButton")
                # 画面外で空振りしないよう横スクロールしてから押す
                scroll_into_view_and_click(driver, send_mail, label="送信ボタン")
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(wait_time)
                send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                reload_cnt = 0
                send_text_clean = func.normalize_text(send_msg_elem[-1].text)
                while send_text_clean != conditions_message_clean:
                  # print(send_text_clean)
                  # print("~~~~~~~~~~~~~~~~~~~~~")
                  # print(conditions_message_clean)
                  driver.refresh()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(5)
                  send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
                  reload_cnt += 1
                  if reload_cnt == 3:
                      driver.refresh()
                      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                      time.sleep(wait_time)
                      break
              else:
                # print('やり取りしてます')
                
                receive_contents = driver.find_elements(By.CLASS_NAME, value="message__block--receive")[-1]
                return_message = f"{name}happymail,{login_id}:{login_pass}\n{user_name}「{receive_contents.text}」"
                return_list.append(return_message)
                # みちゃいや
                plus_icon_parent = driver.find_elements(By.CLASS_NAME, value="message__form__action")
                plus_icon = plus_icon_parent[0].find_elements(By.CLASS_NAME, value="icon-message_plus")
                
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", plus_icon[0])
                plus_icon[0].click()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(2)
                # ds_message_txt_media_text
                mityaiya = ""
                candidate_mityaiya = driver.find_elements(By.CLASS_NAME, value="ds_message_txt_media_text")
                for c_m in candidate_mityaiya:
                  if c_m.text == "見ちゃいや":
                      mityaiya = c_m
                if mityaiya:
                  # print('<<<<<<<<<<<<<<<<<みちゃいや登録>>>>>>>>>>>>>>>>>>>')
                  mityaiya.click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(2)
                  mityaiya_send = driver.find_elements(By.CLASS_NAME, value="input__form__action__button__send")
                  if len(mityaiya_send):
                    mityaiya_send[0].click()
                    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                    time.sleep(1)
                  
            else:
              # print('やり取りしてます')
              user_name = driver.find_elements(By.CLASS_NAME, value="app__navbar__item--title")[1]
              user_name = user_name.text
              receive_contents = driver.find_elements(By.CLASS_NAME, value="message__block--receive")[-1]
              return_message = f"{name}happymail,{login_id}:{login_pass}\n{user_name}「{receive_contents.text}」"
              return_list.append(return_message)

              # みちゃいや
              plus_icon_parent = driver.find_elements(By.CLASS_NAME, value="message__form__action")
              plus_icon = plus_icon_parent[0].find_elements(By.CLASS_NAME, value="icon-message_plus")
              
              driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", plus_icon[0])
              plus_icon[0].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(2)
              # ds_message_txt_media_text
              mityaiya = ""
              candidate_mityaiya = driver.find_elements(By.CLASS_NAME, value="ds_message_txt_media_text")
              for c_m in candidate_mityaiya:
                if c_m.text == "見ちゃいや":
                  mityaiya = c_m
              if mityaiya:
                # print('<<<<<<<<<<<<<<<<<みちゃいや登録>>>>>>>>>>>>>>>>>>>')
                mityaiya.click()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(2)
                mityaiya_send = driver.find_elements(By.CLASS_NAME, value="input__form__action__button__send")
                if len(mityaiya_send):
                  mityaiya_send[0].click()
                  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                  time.sleep(1)
          else:
            text_area = driver.find_element(By.ID, value="text-message")
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
            # （旧 document.body.click() は JS クリック。直後の human_click が
            #  フォーカスとメニュー閉じを兼ねるので不要）
            time.sleep(0.5)
            human_click(driver, text_area)
            human_type(driver, text_area, fst_message.format(name=user_name))
            time.sleep(0.5)
            human_press_enter(driver)
            time.sleep(0.5)
            # 送信
            send_mail = driver.find_element(By.CLASS_NAME, "icon-message_send")
            # 画面外で空振りしないよう横スクロールしてから押す
            scroll_into_view_and_click(driver, send_mail, label="送信ボタン")
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(wait_time)
            send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
            reload_cnt = 0
            while not len(send_msg_elem):
              driver.refresh()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(wait_time)
              send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
              reload_cnt += 1
              if reload_cnt == 3:
                driver.refresh()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(wait_time)
                break
            
        else:
          if len(return_list):
              return return_list
          else:
              return None
        driver.get("https://happymail.co.jp/sp/app/html/message_list.php")
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2)
        new_mail = driver.find_elements(By.CLASS_NAME, value="happy_blue_10")
  if len(return_list):
    
    return return_list
  else:
    return None
  
def re_registration(chara_data, driver, wait):
  login_flug = login(chara_data['name'], chara_data['login_id'], chara_data['password'], driver, wait)
  if login_flug:
    print(f"{i['name']} {login}")
    return 
  warning = catch_warning_screen(driver)
  if warning:
    print(f"{chara_data['name']} {warning}")
    return
  print(f"{chara_data['name']}のログインに成功しました")
  nav_flug = nav_item_click("マイページ", driver, wait)
  if not nav_flug:
    print("nav_listが見つかりません")
    return
  # プロフィールをクリック 
  profile = driver.find_element(By.CLASS_NAME, value="icon-ico_profile ")
  human_click(driver, profile)
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(6)
  # name 
  name_form = driver.find_elements(By.ID, value="nickname_frame")
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", name_form[0])
  name_form[0].click()
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1.5)
  # text_content
  name_text_area = driver.find_elements(By.CLASS_NAME, value="text_content")
  if name_text_area[0].get_attribute("value") != chara_data["name"]:
    name_text_area[0].clear()
    name_text_area[0].send_keys(chara_data["name"])
    time.sleep(1)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # save
    save_button = driver.find_elements(By.ID, value="save")
    save_button[0].click()
    time.sleep(2)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # modal-button-blue
    modal_save_button = driver.find_elements(By.CLASS_NAME, value="modal-button-blue")
    modal_save_button[0].click()
    time.sleep(2)
    print(f"名前{chara_data['name']}")
  else:
    driver.back()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1.5)
  # 年齢
  if chara_data["age"]:
    age_text_area = driver.find_elements(By.ID, value="age")    
    select = Select(age_text_area[0])
    select.select_by_visible_text(chara_data["age"])
    time.sleep(1)
    if age_text_area[0].get_attribute("value") != chara_data["age"]:
      select.select_by_visible_text(chara_data["age"])
      time.sleep(2)
    print(f"年齢：{chara_data['age']}")

  # 居住地
  if chara_data["activity_area"]:
    activity_area_text_area = driver.find_elements(By.ID, value="area")
    select = Select(activity_area_text_area[0])
    select.select_by_visible_text(chara_data["activity_area"])
    time.sleep(2)
    if activity_area_text_area[0].get_attribute("value") != chara_data["activity_area"]:
      select.select_by_visible_text(chara_data["activity_area"])
      time.sleep(2)
    print(f"居住地:{chara_data['activity_area']}")
  # 詳細エリア
  if chara_data["detail_activity_area"]:
    detail_activity_area_text_area = driver.find_elements(By.ID, value="city")
    select = Select(detail_activity_area_text_area[0])
    select.select_by_visible_text(chara_data["detail_activity_area"])
    time.sleep(2)
    if detail_activity_area_text_area[0].get_attribute("value") != chara_data["detail_activity_area"]:
      select.select_by_visible_text(chara_data["detail_activity_area"])
      time.sleep(2)
    print(f"詳細エリア:{chara_data['detail_activity_area']}")
  # member_birth_area 
  if chara_data["birth_place"]:
    member_birth_area_text_area = driver.find_elements(By.NAME, value="member_birth_area")
    select = Select(member_birth_area_text_area[0])
    select.select_by_visible_text(chara_data["birth_place"])
    time.sleep(2)
    if member_birth_area_text_area[0].get_attribute("value") != chara_data["birth_place"]:
      select.select_by_visible_text(chara_data["birth_place"])
      time.sleep(2)
    print(f"出身地:{chara_data['birth_place']}")
  # blood_type
  if chara_data["blood_type"]:
    blood_type_text_area = driver.find_elements(By.NAME, value="blood_type")
    select = Select(blood_type_text_area[0])
    select.select_by_visible_text(chara_data["blood_type"])
    time.sleep(2)
    if blood_type_text_area[0].get_attribute("value") != chara_data["blood_type"]:
      select.select_by_visible_text(chara_data["blood_type"])
      time.sleep(2)
    print(f"血液型:{chara_data['blood_type']}")
  # constellation
  if chara_data["constellation"]:
    constellation_text_area = driver.find_elements(By.NAME, value="constellation")
    select = Select(constellation_text_area[0])
    select.select_by_visible_text(chara_data["constellation"])
    time.sleep(2)
    if constellation_text_area[0].get_attribute("value") != chara_data["constellation"]:
      select.select_by_visible_text(chara_data["constellation"])
      time.sleep(2)
    print(f"星座:{chara_data['constellation']}")
  # height
  if chara_data["height"]:
    height_text_area = driver.find_elements(By.NAME, value="height")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", height_text_area[0])
    human_click(driver, height_text_area[0])
    time.sleep(2)
    height_choicises_elem = driver.find_elements(By.ID, value="height_choice")
    height_choices = height_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in height_choices:
      if i.text == chara_data["height"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          i.click()
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  # menu_modal_cancel
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"身長:{chara_data['height']}")
  # スタイル
  if chara_data["style"]:
    style_text_area = driver.find_elements(By.NAME, value="style")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", style_text_area[0])
    human_click(driver, style_text_area[0])
    time.sleep(1)
    style_choicises_elem = driver.find_elements(By.ID, value="style_choice")
    style_choices = style_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in style_choices:
      if i.text == chara_data["style"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          i.click()
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # menu_modal_cancel
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"スタイル:{chara_data['style']}")
  # ルックス
  if chara_data["looks"]:
    looks_text_area = driver.find_elements(By.NAME, value="type")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", looks_text_area[0])
    human_click(driver, looks_text_area[0])
    time.sleep(1)
    looks_choicises_elem = driver.find_elements(By.ID, value="type_choice")
    looks_choices = looks_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in looks_choices:
      if i.text == chara_data["looks"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          i.click()
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # menu_modal_cancel
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"ルックス:{chara_data['looks']}")
  # カップ
  if chara_data["cup"]:
    cup_text_area = driver.find_elements(By.NAME, value="bust_size")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", cup_text_area[0])
    human_click(driver, cup_text_area[0])
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
    cup_choicises_elem = driver.find_elements(By.ID, value="bust_size_choice")
    cup_choices = cup_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in cup_choices:
      if i.text == chara_data["cup"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
          human_click(driver, i)
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # menu_modal_cancel
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"カップ:{chara_data['cup']}")
  # 職業
  if chara_data["job"]:
    job_text_area = driver.find_elements(By.NAME, value="job")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", job_text_area[0])
    human_click(driver, job_text_area[0])
    time.sleep(1)
    job_choicises_elem = driver.find_elements(By.ID, value="job_choice")
    job_choices = job_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in job_choices:
      if i.text == chara_data["job"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          i.click()
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # menu_modal_cancel
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"職業:{chara_data['job']}")
  # educational_background
  if chara_data["education"]:
    education_text_area = driver.find_elements(By.NAME, value="educational_background")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", education_text_area[0])
    human_click(driver, education_text_area[0])
    time.sleep(1)
    education_choicises_elem = driver.find_elements(By.ID, value="educational_background_choice")
    education_choices = education_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in education_choices:
      if i.text == chara_data["education"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          i.click()
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"学歴:{chara_data['education']}")
  # holiday
  if chara_data["holiday"]:
    holiday_text_area = driver.find_elements(By.NAME, value="holiday")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", holiday_text_area[0])
    human_click(driver, holiday_text_area[0])
    time.sleep(1)
    holiday_choicises_elem = driver.find_elements(By.ID, value="holiday_choice")
    holiday_choices = holiday_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in holiday_choices:
      if i.text == chara_data["holiday"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
          human_click(driver, i)
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"休日:{chara_data['holiday']}")
  # 交際ステータス
  if chara_data["relationship_status"]:
    relationship_status_text_area = driver.find_elements(By.NAME, value="marriage")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", relationship_status_text_area[0])
    human_click(driver, relationship_status_text_area[0])
    time.sleep(1)
    relationship_status_elem = driver.find_elements(By.ID, value="marriage_choice")
    relationship_status_choices = relationship_status_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in relationship_status_choices:
      if i.text == chara_data["relationship_status"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            i.click()
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"交際ステータス:{chara_data['relationship_status']}")
  # child
  if chara_data["having_children"]:
    child_text_area = driver.find_elements(By.NAME, value="child")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", child_text_area[0])
    human_click(driver, child_text_area[0])
    time.sleep(1)
    child_choicises_elem = driver.find_elements(By.ID, value="child_choice")
    child_choices = child_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in child_choices:
      if i.text == chara_data["having_children"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            i.click()
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"子供:{chara_data['having_children']}")
  # 結婚に対する意思
  if chara_data["intention_to_marry"]:
    intention_to_marry_text_area = driver.find_elements(By.NAME, value="intention_to_marry")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", intention_to_marry_text_area[0])
    human_click(driver, intention_to_marry_text_area[0])
    time.sleep(1)
    intention_to_marry_choicises_elem = driver.find_elements(By.ID, value="intention_to_marry_choice")
    intention_to_marry_choices = intention_to_marry_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in intention_to_marry_choices:
      if i.text == chara_data["intention_to_marry"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            i.click()
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"結婚に対する意思:{chara_data['intention_to_marry']}")
  # tobacco
  if chara_data["smoking"]:
    tobacco_text_area = driver.find_elements(By.NAME, value="tobacco")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", tobacco_text_area[0])
    human_click(driver, tobacco_text_area[0])
    time.sleep(1)
    tobacco_choicises_elem = driver.find_elements(By.ID, value="tobacco_choice")
    tobacco_choices = tobacco_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in tobacco_choices:
      if i.text == chara_data["smoking"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            i.click()
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"タバコ:{chara_data['smoking']}")
  # liquor
  if chara_data["sake"]:
    liquor_text_area = driver.find_elements(By.NAME, value="liquor")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", liquor_text_area[0])
    human_click(driver, liquor_text_area[0])
    time.sleep(1)
    liquor_choicises_elem = driver.find_elements(By.ID, value="liquor_choice")
    liquor_choices = liquor_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in liquor_choices:
      if i.text == chara_data["sake"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
            human_click(driver, i)
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"酒:{chara_data['sake']}")
  # car
  if chara_data["car_ownership"]:
    car_text_area = driver.find_elements(By.NAME, value="car")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", car_text_area[0])
    human_click(driver, car_text_area[0])
    time.sleep(1)
    car_choicises_elem = driver.find_elements(By.ID, value="car_choice")
    car_choices = car_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in car_choices:
      if i.text == chara_data["car_ownership"]:
        classes = i.get_attribute("class")
        if not "chose" in classes.split():
          driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
          human_click(driver, i)
          time.sleep(2)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"クルマ:{chara_data['car_ownership']}")
  # housemate
  if chara_data["roommate"]:
    housemate_text_area = driver.find_elements(By.NAME, value="housemate")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", housemate_text_area[0])
    human_click(driver, housemate_text_area[0])
    time.sleep(1)
    housemate_choicises_elem = driver.find_elements(By.ID, value="housemate_choice")
    housemate_choices = housemate_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in housemate_choices:
      if i.text == chara_data["roommate"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
            human_click(driver, i)
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"同居人:{chara_data['roommate']}")
  # brother
  if chara_data["brothers_and_sisters"]:
    brother_text_area = driver.find_elements(By.NAME, value="brother")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", brother_text_area[0])
    human_click(driver, brother_text_area[0])
    time.sleep(1)
    brother_choicises_elem = driver.find_elements(By.ID, value="brother_choice")
    brother_choices = brother_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in brother_choices:
      if i.text == chara_data["brothers_and_sisters"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
            human_click(driver, i)
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"兄弟姉妹:{chara_data['brothers_and_sisters']}")
  # hope_before_meet
  if chara_data["until_we_met"]:
    hope_before_meet_text_area = driver.find_elements(By.NAME, value="hope_before_meet")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", hope_before_meet_text_area[0])
    human_click(driver, hope_before_meet_text_area[0])
    time.sleep(1)
    hope_before_meet_choicises_elem = driver.find_elements(By.ID, value="hope_before_meet_choice")
    hope_before_meet_choices = hope_before_meet_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in hope_before_meet_choices:
      if i.text == chara_data["until_we_met"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
            human_click(driver, i)
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    print(f"会うまでのプロセス:{chara_data['until_we_met']}")
  # first_date_cost
  if chara_data["date_expenses"]:
    first_date_cost_text_area = driver.find_elements(By.NAME, value="first_date_cost")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", first_date_cost_text_area[0])
    human_click(driver, first_date_cost_text_area[0])
    time.sleep(1)
    first_date_cost_choicises_elem = driver.find_elements(By.ID, value="first_date_cost_choice")
    first_date_cost_choices = first_date_cost_choicises_elem[0].find_elements(By.TAG_NAME, value="span")
    for i in first_date_cost_choices:
      if i.text == chara_data["date_expenses"]:
          classes = i.get_attribute("class")
          if not "chose" in classes.split():
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", i)
            human_click(driver, i)
            time.sleep(2)
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    modal_cancel = driver.find_elements(By.CLASS_NAME, value="menu_modal_cancel")
    modal_cancel[0].click()
    time.sleep(2)
    driver.execute_script("window.scrollTo(0, 0);")
    print(f"デート費用:{chara_data['date_expenses']}")
  # profile_confirmation
  profile_save = driver.find_elements(By.ID, value="profile_confirmation")
  profile_save[0].click()
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(2)


def profile_edit_without_login(chara_data, driver, wait):
  """既にログイン済みの状態からプロフィール編集を行う（ログイン処理をスキップ）"""
  warning = catch_warning_screen(driver)
  if warning:
    print(f"{chara_data['name']} {warning}")
    return
  # マイページへ直接移動（URL は UA に合わせる。PC デフォルト UA なら PC 版）
  driver.get(hm_url(driver, "mypage.php"))
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  # プロフィールをクリック
  profile = driver.find_element(By.CLASS_NAME, value="icon-ico_profile ")
  human_click(driver, profile)
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(6)
  # name
  # SP は同ページの入力欄、PC（profile.php）は nickname_frame のクリックで
  # nickname_setting.php へ遷移し、そこに textarea.text_content と div#save がある
  # （2026-12-12 実機確認）。クリック後は readyState 待ち＋少し待ってから見る。
  name_form = driver.find_elements(By.ID, value="nickname_frame")
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", name_form[0])
  human_click(driver, name_form[0])
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  # text_content
  name_text_area = driver.find_elements(By.CLASS_NAME, value="text_content")
  if not name_text_area:
    print("  名前: .text_content が見つかりません（スキップ）")
  elif name_text_area[0].get_attribute("value") != chara_data["name"]:
    human_type(driver, name_text_area[0], chara_data["name"])
    time.sleep(1)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    save_button = driver.find_elements(By.ID, value="save")
    if save_button:
      scroll_into_view_and_click(driver, save_button[0], label="名前 保存ボタン")
    time.sleep(2)
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # 確認モーダルは SP 版にある作り。PC 版では出ないことがあるので「あれば押す」。
    modal_save_button = [b for b in driver.find_elements(By.CLASS_NAME, value="modal-button-blue")
                         if b.is_displayed()]
    if modal_save_button:
      human_click(driver, modal_save_button[0])
    time.sleep(2)
    print(f"名前:{chara_data['name']}")
  else:
    driver.back()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1.5)
  def _save_field(field_name, elem):
    """happyMailSP.api.update_profile_item を直接呼んで保存し、サーバーの返事を返す。

    返り値: {"ok": bool, "res": 返事の要約文字列}
    サーバーは error_no が 0 以外だと失敗。以前は投げっぱなしで返事を見て
    いなかったため、途中から保存に失敗してもログには設定済みと出ていた
    (2026-11-19: スタイルより後の項目がすべて未反映だった)。
    HTTP エラー時は API のラッパーが完了しないので、JS 側で 15 秒で打ち切る。
    """
    numeric_val = elem.get_attribute('value')
    return driver.execute_async_script("""
      var field = arguments[0], value = arguments[1];
      var done = arguments[arguments.length - 1];
      var finished = false;
      function finish(ok, r) {
        if (finished) return;
        finished = true;
        var txt;
        try { txt = JSON.stringify(r); } catch (e) { txt = String(r); }
        done({ok: ok, res: String(txt).slice(0, 300)});
      }
      setTimeout(function () { finish(false, 'timeout(15s): 返事なし'); }, 15000);
      try {
        // token は API のラッパーが自動で付ける（ページ自身もそう呼んでいる）。
        // 以前は #uid の値を渡していたが、スマホ版のページに #uid は無い
        happyMailSP.api.update_profile_item({type: field, value: value})
          .done(function (r) { finish(!r || r.error_no == 0, r); })
          .fail(function (r) { finish(false, r); });
      } catch (e) {
        finish(false, 'JSエラー: ' + e);
      }
    """, field_name, numeric_val)

  # (By, locator, API の type 名, 設定したい表示テキスト, ログ用ラベル)
  profile_items = [
    (By.ID, "age", "age", chara_data.get("age"), "年齢"),
    (By.ID, "area", "area", chara_data.get("activity_area"), "居住地"),
    (By.ID, "city", "city", chara_data.get("detail_activity_area"), "詳細エリア"),
    (By.NAME, "member_birth_area", "member_birth_area", chara_data.get("birth_place"), "出身地"),
    (By.NAME, "blood_type", "blood_type", chara_data.get("blood_type"), "血液型"),
    (By.NAME, "constellation", "constellation", chara_data.get("constellation"), "星座"),
  ] + [
    (By.NAME, name, name, value, name)
    for name, value in [
      ("height", chara_data.get("height")),
      ("style", chara_data.get("style")),
      ("type", chara_data.get("looks")),
      ("bust_size", chara_data.get("cup")),
      ("job", chara_data.get("job")),
      ("educational_background", chara_data.get("education")),
      ("holiday", chara_data.get("holiday")),
      ("marriage", chara_data.get("relationship_status")),
      ("child", chara_data.get("having_children")),
      ("intention_to_marry", chara_data.get("intention_to_marry")),
      ("tobacco", chara_data.get("smoking")),
      ("liquor", chara_data.get("sake")),
      ("car", chara_data.get("car_ownership")),
      ("housemate", chara_data.get("roommate")),
      ("brother", chara_data.get("brothers_and_sisters")),
      ("hope_before_meet", chara_data.get("until_we_met")),
      ("first_date_cost", chara_data.get("date_expenses")),
    ]
  ]

  # 身長〜初デート費用は、欄を押すと開くモーダル（ルックス / 仕事 / ライフスタイル）で
  # 選ぶ作り。API を直接呼ぶと身長・スタイル以外は error_no=0 で「成功」と返るのに
  # 保存されなかった (2026-11-19)。人と同じくモーダルで選び、保存はページ自身の
  # 処理に任せる。年齢〜星座はモーダルの無い普通の select なので API のまま。
  modal_fields = {
    "height", "style", "type", "bust_size", "job", "educational_background",
    "holiday", "marriage", "child", "intention_to_marry", "tobacco", "liquor",
    "car", "housemate", "brother", "hope_before_meet", "first_date_cost",
  }

  # ページが実際に何を送ったかを記録する（次に保存されなかったとき原因が分かるように）。
  # API のラッパーは毎回 $.ajax を呼ぶので、jQuery.ajax を包めば全部拾える。
  # token / device_id はログに残さない。
  # ページが再読み込みされると消えるので、項目ごとに入れ直す（二重には入らない）。
  hook_js = """
    if (window.__hmAjaxHooked || !window.jQuery) return;
    window.__hmAjaxHooked = true;
    window.__hmAjax = [];
    var orig = jQuery.ajax;
    jQuery.ajax = function (url, opts) {
      try {
        var u = (typeof url === 'string') ? url : ((url && url.url) || '');
        var o = (typeof url === 'string') ? opts : url;
        var d = o && o.data;
        if (d && typeof FormData !== 'undefined' && d instanceof FormData) {
          var obj = {}; d.forEach(function (v, k) { obj[k] = v; }); d = obj;
        }
        if (typeof d === 'string') {
          d = d.replace(/(token|device_id)=[^&]*/g, '$1=***');
        } else if (d && typeof d === 'object') {
          d = jQuery.extend({}, d);
          delete d.token; delete d.device_id; delete d.HTTP_X_HAPPY_USER_AGENT;
        }
        if (/update_|profile/.test(u)) {
          window.__hmAjax.push(String(u).split('/').pop() + ' ' + JSON.stringify(d));
        }
      } catch (e) {}
      return orig.apply(this, arguments);
    };
  """

  def _close_modal():
    for btn in driver.find_elements(By.CLASS_NAME, "menu_modal_cancel"):
      if btn.is_displayed():
        human_click(driver, btn)
        time.sleep(1.5)
        return

  def _choose_in_modal(field_name, text_value):
    """欄を押してモーダルを開き、選択肢を押して閉じる。

    返り値: (問題があればその説明 / 無ければ None, ページが送った内容のリスト)
    """
    elems = driver.find_elements(By.NAME, field_name)
    if not elems:
      return "要素が見つかりません", []
    # 記録を入れ直し、前の項目（年齢〜星座の API 呼び出し含む）の分は捨てておく
    driver.execute_script(hook_js)
    driver.execute_script("if (window.__hmAjax) window.__hmAjax.length = 0;")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", elems[0])
    time.sleep(0.5)
    human_click(driver, elems[0])
    box = None
    for _ in range(10):
      found = driver.find_elements(By.ID, f"{field_name}_choice")
      if found and found[0].is_displayed():
        box = found[0]
        break
      time.sleep(0.5)
    if box is None:
      # モーダルではなくネイティブのプルダウンが開いていたら閉じておく
      try:
        driver.switch_to.active_element.send_keys(Keys.ESCAPE)
      except Exception:
        pass
      return "モーダルが開きませんでした", []
    target = None
    for span in box.find_elements(By.CSS_SELECTOR, "span.modal_choice_btn"):
      if span.text.strip() == str(text_value).strip():
        target = span
        break
    problem = None
    if target is None:
      problem = f"選択肢に「{text_value}」がありません"
    elif "chose" in (target.get_attribute("class") or "").split():
      problem = "既に選択済み"
    else:
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", target)
      time.sleep(0.5)
      human_click(driver, target)
      time.sleep(2)
    _close_modal()
    sent = driver.execute_script("return (window.__hmAjax || []).splice(0);") or []
    return problem, sent

  # 失敗したらこの秒数だけ待ってやり直す（短時間に保存しすぎて弾かれている場合に備える）
  retry_waits = [5, 20]
  for by, locator, field_name, text_value, label in profile_items:
    if not text_value:
      continue
    if field_name in modal_fields:
      problem, sent = _choose_in_modal(field_name, text_value)
      sent_txt = " / ".join(sent)[:300] if sent else "送信なし"
      if problem:
        print(f"  {label}: {text_value} … {problem}（ページの送信: {sent_txt}）")
      else:
        print(f"  {label}: {text_value} を選択（ページの送信: {sent_txt}）")
      continue
    elems = driver.find_elements(by, locator)
    if not elems:
      print(f"  {label}: 要素が見つかりません")
      continue
    try:
      Select(elems[0]).select_by_visible_text(str(text_value))
    except Exception as e:
      print(f"  {label}: 選択肢に「{text_value}」がありません ({e.__class__.__name__})")
      continue
    result = _save_field(field_name, elems[0])
    for wait_sec in retry_waits:
      if result.get("ok"):
        break
      print(f"  {label}: 保存失敗 → {wait_sec}秒後に再試行  返事: {result.get('res')}")
      time.sleep(wait_sec)
      result = _save_field(field_name, elems[0])
    if result.get("ok"):
      print(f"  {label}: {text_value} ✅")
    else:
      print(f"  {label}: {text_value} ❌ 保存できませんでした  返事: {result.get('res')}")
    time.sleep(2)

  # 実際に反映されたかを、ページを読み込み直して確認する
  driver.refresh()
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(3)
  not_saved = []
  for by, locator, field_name, text_value, label in profile_items:
    if not text_value:
      continue
    elems = driver.find_elements(by, locator)
    try:
      current = Select(elems[0]).first_selected_option.text.strip() if elems else "(要素なし)"
    except Exception as e:
      current = f"(読めない: {e.__class__.__name__})"
    if current != str(text_value).strip():
      not_saved.append(f"{label}: 期待「{text_value}」/ 実際「{current}」")
  if not_saved:
    print(f"  ⚠️ 反映されていない項目が {len(not_saved)} 件あります:")
    for line in not_saved:
      print(f"    - {line}")
  else:
    print("  ✅ 読み込み直して確認: 全項目が反映されています")
  # 自己紹介
  self_promotion = chara_data.get("self_promotion")
  if self_promotion:
    driver.get(hm_url(driver, "profileComment.php"))
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    textarea = driver.find_elements(By.ID, "self_introduction")
    if textarea:
      # textareaはモバイルビューではdisabledになっているためJSで解除
      driver.execute_script("arguments[0].removeAttribute('disabled'); arguments[0].removeAttribute('readonly');", textarea[0])
      # send_keys は BMP 範囲外（絵文字等）を扱えないため JS で直接代入
      human_type(driver, textarea[0], self_promotion)
      time.sleep(0.5)
      driver.execute_script("arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", textarea[0])
      driver.execute_script("arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", textarea[0])
      time.sleep(0.5)
      # 審査ボタン（#save）をクリック
      save_btn = driver.find_elements(By.ID, "save")
      if save_btn:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", save_btn[0])
        human_click(driver, save_btn[0])
        time.sleep(2)
        # 確認モーダルの「提出する」ボタンをクリック
        submit_btn = driver.find_elements(By.XPATH, "//*[contains(text(),'提出する')]")
        if submit_btn:
          human_click(driver, submit_btn[0])
          time.sleep(3)
          print(f"  自己紹介: 審査に提出しました")
        else:
          print(f"  自己紹介: 提出するボタンが見つかりません")
      else:
        print(f"  自己紹介: 審査ボタン(#save)が見つかりません")
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
    else:
      print(f"  自己紹介: textarea が見つかりません")
  time.sleep(1)
  print(f"\n{chara_data['name']} のプロフィール編集が完了しました")


HAPPYMAIL_AREA_MAP = {
  '北海道(道央)': 51, '北海道(道東)': 52, '北海道(道南)': 54, '北海道(道北)': 55,
  '青森県': 2, '岩手県': 3, '宮城県': 4, '秋田県': 5, '山形県': 6, '福島県': 7,
  '茨城県': 8, '栃木県': 9, '群馬県': 10, '埼玉県': 11, '千葉県': 12,
  '神奈川県': 13, '東京都': 14, '新潟県': 15, '山梨県': 19, '長野県': 20,
  '富山県': 16, '石川県': 17, '福井県': 18,
  '岐阜県': 21, '静岡県': 22, '愛知県': 23, '三重県': 24,
  '滋賀県': 25, '京都府': 26, '大阪府': 27, '兵庫県': 28, '奈良県': 29, '和歌山県': 30,
  '鳥取県': 31, '島根県': 32, '岡山県': 33, '広島県': 34, '山口県': 35,
  '徳島県': 36, '香川県': 37, '愛媛県': 38, '高知県': 39,
  '福岡県': 40, '佐賀県': 41, '長崎県': 42, '熊本県': 43, '大分県': 44,
  '宮崎県': 45, '鹿児島県': 46, '沖縄県': 47,
  '福岡(北九州)': 48, '福岡(久留米・筑後)': 49, '長崎県(佐世保)': 50,
}


def set_search_conditions(chara_data, driver, wait):
  """プロフ一覧検索の検索条件を設定して保存する"""
  # URL は UA に合わせる（PC デフォルト UA なら /app/html/ の PC 版）
  driver.get(hm_url(driver, "profile_list_search.php"))
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)

  # 年齢(下)
  age_low = chara_data.get("prof_search_youngest_age")
  elems = driver.find_elements(By.NAME, "interest_age_low")
  if elems and age_low:
    try:
      Select(elems[0]).select_by_visible_text(str(age_low))
      print(f"  希望年齢(下): {age_low}")
    except Exception as e:
      print(f"  希望年齢(下): 設定失敗 ({e})")

  # 年齢(上)
  age_high = chara_data.get("prof_search_oldest_age")
  elems = driver.find_elements(By.NAME, "interest_age_high")
  if elems and age_high:
    try:
      Select(elems[0]).select_by_visible_text(str(age_high))
      print(f"  希望年齢(上): {age_high}")
    except Exception as e:
      print(f"  希望年齢(上): 設定失敗 ({e})")

  # 身長(下)
  height_low = chara_data.get("prof_search_height_min")
  elems = driver.find_elements(By.NAME, "interest_height_low")
  if elems and height_low:
    try:
      Select(elems[0]).select_by_visible_text(str(height_low))
      print(f"  希望身長(下): {height_low}")
    except Exception as e:
      print(f"  希望身長(下): 設定失敗 ({e})")

  # 身長(上)
  height_high = chara_data.get("prof_search_height_max")
  elems = driver.find_elements(By.NAME, "interest_height_high")
  if elems and height_high:
    try:
      Select(elems[0]).select_by_visible_text(str(height_high))
      print(f"  希望身長(上): {height_high}")
    except Exception as e:
      print(f"  希望身長(上): 設定失敗 ({e})")

  # エリア（チェックボックス）
  search_areas = chara_data.get("prof_search_area")
  if search_areas:
    area_names = [a.strip() for a in search_areas.split(",") if a.strip()]
    want_vals = []
    for area_name in area_names:
      area_val = HAPPYMAIL_AREA_MAP.get(area_name)
      if area_val is None:
        print(f"  エリア '{area_name}': マッピングなし")
        continue
      want_vals.append(str(area_val))

    # 地域は「居住地」の “値” （例: 東京都）を押すと選択画面が開く。
    # ラベル側(「居住地」の文字)ではなく値のリンクが入口（実機で確認）。
    # リンクは JS で探すだけにして、押すのはマウスで行う（JS の click は isTrusted:false）
    area_link = driver.execute_script("""
      // 居住地の行にある <a>（現在値が書かれたリンク）
      for (const e of document.querySelectorAll('*')) {
        if (e.children.length) continue;
        if ((e.textContent || '').trim() !== '居住地') continue;
        const row = e.closest('li, dl, div');
        const a = row && row.querySelector('a');
        if (a) return a;
      }
      return null;
    """)
    opened = bool(area_link) and human_click(driver, area_link)
    if not opened:
      print("  エリア: 「居住地」の行が見つからないため設定をスキップします")
    else:
      time.sleep(2.0)
      # 地域は2段階。都道府県の行を押すと市区町村が展開され、
      # その先頭に「○○県」（県全体）のチェックがある。そこを押して選ぶ。
      # 一覧の dt 側のチェックボックスは disabled なので直接は操作できない。
      # 手動と同じ操作にするため、すべて CDP の実クリックで行う。
      for area_name in area_names:
        area_val = HAPPYMAIL_AREA_MAP.get(area_name)
        if area_val is None:
          continue
        sel = f'dt.list-area-pref[data-area-no="{area_val}"]'
        try:
          # 既に選択済みなら触らない
          cur = driver.find_elements(By.CSS_SELECTOR, f'{sel} input[name="area[]"]')
          if cur and cur[0].is_selected():
            print(f"  エリア: {area_name} (val={area_val}) ✅ (既に選択済み)")
            continue
          # 1) 都道府県の行を押して市区町村を展開する
          pref_labels = driver.find_elements(By.CSS_SELECTOR, f'{sel} label')
          if not pref_labels:
            print(f"  エリア: {area_name} ⚠️ 行が見つかりません")
            continue
          human_click(driver, pref_labels[0])
          time.sleep(random.uniform(1.2, 2.0))
          # 2) 展開された先頭（県全体）を押す
          city_labels = driver.find_elements(
            By.CSS_SELECTOR, f'{sel} + dd label.check_label')
          if not city_labels:
            print(f"  エリア: {area_name} ⚠️ 展開されませんでした")
            continue
          human_click(driver, city_labels[0])
          time.sleep(random.uniform(0.8, 1.5))
          cur = driver.find_elements(By.CSS_SELECTOR, f'{sel} input[name="area[]"]')
          ok = bool(cur) and cur[0].is_selected()
          print(f"  エリア: {area_name} (val={area_val}) {'✅' if ok else '⚠️未チェック'}")
        except Exception as e:
          print(f"  エリア: {area_name} ⚠️ {type(e).__name__}: {str(e).splitlines()[0][:50]}")
      # 「地域を決定する」で選択を確定する
      decide = [e for e in driver.find_elements(By.TAG_NAME, "button")
                if e.is_displayed() and "地域を決定" in (e.text or "")]
      if decide:
        scroll_into_view_and_click(driver, decide[0], "「地域を決定する」")
        print("  地域を決定: ✅")
        time.sleep(2.0)
      else:
        print("  地域を決定: ⚠️ ボタンが見つかりません")

  # 「検索する」(btn-search) を押すと条件が保存される（実機で確認）。
  # 「この条件を保存する」ではなくこちらが確定操作。手動と同じく
  # 検索結果へ遷移し、次に検索条件を開いたとき設定が残っている。
  search_btn = [e for e in driver.find_elements(By.ID, "btn-search") if e.is_displayed()]
  if not search_btn:
    search_btn = [e for e in driver.find_elements(By.XPATH, "//*[contains(text(),'検索する')]")
                  if e.is_displayed()]
  if search_btn:
    # 本番のウィンドウは小さく、ボタンが画面外にあるとクリック座標が
    # ビューポートから外れて押せない。表示範囲に入るまでスクロールする。
    scroll_into_view_and_click(driver, search_btn[0], "「検索する」")
    time.sleep(4)
    print(f"  検索して条件を保存しました（{driver.current_url.split('/')[-1][:30]}）")
  else:
    print(f"  「検索する」ボタンが見つかりません")


def scroll_into_view_and_click(driver, element, label=""):
  """要素を画面内に出してからマウスで押す。押せたら True。

  本番のウィンドウは小さく、ボタンが画面外にあるとクリック座標が
  ビューポートから外れて押せない（is_displayed() は画面外でも True）。
  human_click が、見えていなければホイールでスクロールして出してから押す
  （scrollIntoView は使わない）。祖先が position:fixed で画面より広い送信バー等、
  スクロールしても一部しか出せない要素は、見えている部分を押す。
  """
  ok = human_click(driver, element)
  if not ok and label:
    print(f"  {label}: 画面内に出せず押せませんでした")
  return ok


def _visible_modal_text(driver):
  """開いているモーダル（remodal / 情報ダイアログ）の文言を返す。無ければ None。

  サイトの送信 API が失敗すると happyMailSP.util.alert(error_msg) で
  remodal のダイアログが出て、入力欄には本文が残ったままになる。
  その状態で送信ボタンを押し直しても overlay に当たるだけなので、
  文言を拾ってログに出し、押し直しはやめる。
  """
  try:
    return driver.execute_script("""
      const sels = ['.remodal-is-opened', '#_information_dialog', '#information__dialog',
                    '.modal-content', '.remodal'];
      for (const s of sels) {
        for (const el of document.querySelectorAll(s)) {
          const r = el.getBoundingClientRect();
          const cs = getComputedStyle(el);
          if (cs.display === 'none' || cs.visibility === 'hidden') continue;
          if (r.width < 1 || r.height < 1) continue;
          const t = (el.innerText || '').replace(/\\s+/g, ' ').trim();
          if (t) return t.slice(0, 160);
        }
      }
      return null;
    """)
  except Exception:
    return None


def _send_state(driver):
  """送信まわりの状態をまとめて返す（診断ログと待機判定に使う）。"""
  try:
    return driver.execute_script("""
      const t = document.getElementById('text-message');
      const b = document.getElementById('submitButton');
      const svg = b ? b.querySelector('.svg-block') : null;
      const l = document.getElementById('loading');
      const r = b ? b.getBoundingClientRect() : null;
      return {
        left: t ? (t.value || '') : '',
        icon_on: svg ? svg.classList.contains('icon-float_type_on') : null,
        loading: l ? l.classList.contains('in') : false,
        focused: t ? document.activeElement === t : false,
        btn: r ? [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)] : null,
        vp: [window.innerWidth, window.innerHeight],
      };
    """) or {}
  except Exception:
    return {}


def _press_key_cdp(driver, key, code, vk, text=None):
  """CDP で実際の打鍵（keyDown → keyUp）を送る。"""
  down = {"type": "keyDown", "key": key, "code": code,
          "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk}
  if text is not None:
    down["text"] = text
    down["unmodifiedText"] = text
  driver.execute_cdp_cmd("Input.dispatchKeyEvent", down)
  time.sleep(random.uniform(0.04, 0.1))
  driver.execute_cdp_cmd("Input.dispatchKeyEvent", {
    "type": "keyUp", "key": key, "code": code,
    "windowsVirtualKeyCode": vk, "nativeVirtualKeyCode": vk})


def _nudge_textarea_input(driver, text_area):
  """入力欄の末尾で「スペース → Backspace」を実打鍵し、input イベントを起こす。

  サイトの送信処理(X)は、送信アイコンに icon-float_type_on が付いていないと
  クリックを黙って無視する。このクラスは textarea の input イベントで付くので、
  何らかの理由で付いていないときに本文を変えずに付け直す。
  """
  try:
    st = _send_state(driver)
    if not st.get("focused"):
      human_click(driver, text_area)
      time.sleep(random.uniform(0.2, 0.5))
    # 末尾にカーソルを置く（選択状態だとスペースで本文が消える）
    driver.execute_script(
      "const t=arguments[0]; const n=(t.value||'').length;"
      "if (t.setSelectionRange) t.setSelectionRange(n, n);", text_area)
    _press_key_cdp(driver, " ", "Space", 32, text=" ")
    time.sleep(random.uniform(0.08, 0.2))
    _press_key_cdp(driver, "Backspace", "Backspace", 8)
    time.sleep(random.uniform(0.2, 0.5))
    return True
  except Exception as e:
    print(f"  入力欄の打ち直しに失敗: {type(e).__name__}: {e}")
    return False


def send_message_text(driver, wait, name, send_message, max_retry=3):
  """メッセージ本文を入力して送信する。送信できたら True。

  送信ボタン(#submitButton)は position:fixed の入力バーの中にあり、
  本文が複数行に伸びるとバーごと画面下へはみ出して空振りすることがある。
  （本番のウィンドウは小さいので特に起きやすい）
  空振りすると入力欄に本文が残ったまま先へ進んでしまうため、
  「入力欄が空になったか」を送信できた証拠として押し直す。

  ただし押し直して意味があるのは「クリックが効いていない」ときだけ。
  サイトの JS（messagedetail.js の X）を読むと、
    - 送信中(#loading.in)は 2 回目以降のクリックを無視する（G フラグ）
    - 送信アイコンに icon-float_type_on が無いとクリックを無視する
    - API が失敗すると alert ダイアログを出し、本文は残る
  ので、送信中なら待ち、アイコンが無効なら入力を打ち直し、
  ダイアログが出たら文言を記録して打ち切る。

  scroll_into_view_and_click を使うのは、祖先が fixed だと
  scrollIntoView しても座標が動かず、見えている部分を狙う必要があるため。
  """
  text_area = driver.find_element(By.ID, value="text-message")
  # 押し直す前に「実は送れていた」を見分けるため、送信前の送信メッセージ数を覚えておく
  sent_before = _send_block_count(driver)
  # CDP で実際の打鍵のように入力する（value 直接代入は Bot 判定されるため）
  human_type(driver, text_area, send_message)

  def _sent_already():
    now_cnt = _send_block_count(driver)
    return sent_before is not None and now_cnt is not None and now_cnt > sent_before

  for attempt in range(1, max_retry + 1):
    btns = driver.find_elements(By.ID, value="submitButton")
    if not btns:
      print(f"  [{name}] submitButton が見つかりません")
      return False
    # 入力欄に本文が残っていても、スレッドに送信が増えていれば送れている。
    # ここで押し直すと同じメッセージを二重に送ってしまう。
    if attempt > 1 and _sent_already():
      print(f"  [{name}] 送信メッセージが増えているので送信済みとみなします（押し直しません）")
      return True

    # サイトが入力を認識していない（送信アイコンが無効のまま）なら押しても無視される
    st = _send_state(driver)
    if st.get("icon_on") is False:
      print(f"  [{name}] 送信アイコンが有効になっていないため入力を打ち直します")
      _nudge_textarea_input(driver, text_area)
      st = _send_state(driver)
      if st.get("icon_on") is False:
        print(f"  [{name}] 送信アイコンが有効になりません（本文{len(st.get('left') or '')}文字）")

    human_sleep(0.6, 1.8)
    scroll_into_view_and_click(driver, btns[0], label=f"[{name}] 送信ボタン")
    try:
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    except Exception:
      pass

    # 結果を待つ: 入力欄が空になれば送信できている。
    # スピナーが出ている間は送信中なので押し直さない。
    # ダイアログが出たらサイト側で弾かれているので押し直さない。
    started = time.time()
    quiet_since = None
    while time.time() - started < SEND_RESULT_WAIT_SEC:
      time.sleep(0.5)
      st = _send_state(driver)
      left = st.get("left") or ""
      modal = _visible_modal_text(driver)
      if not left.strip():
        if modal:
          # 送信後の案内ポップアップ（または error 204 のように本文だけ消える失敗）
          print(f"  [{name}] 送信後にダイアログ: {modal}")
        return True
      if modal:
        print(f"  [{name}] ❌ 送信がサイト側で弾かれました: {modal}")
        return False
      if st.get("loading"):
        quiet_since = None  # 送信中
        continue
      if _sent_already():
        print(f"  [{name}] 入力欄に本文が残っていますが、送信メッセージが増えているので送信済みとみなします")
        return True
      # スピナーもダイアログも無く本文が残っている → クリックが効いていない
      if quiet_since is None:
        quiet_since = time.time()
      elif time.time() - quiet_since >= 2.0:
        break

    if attempt < max_retry:
      print(f"  [{name}] 入力欄に本文が残っています → 送信ボタンを押し直します({attempt}/{max_retry - 1})")
      time.sleep(1.0)

  st = _send_state(driver)
  print(f"  [{name}] ❌ メッセージを送信できませんでした（入力欄に本文が残っています）"
        f" 診断: icon_on={st.get('icon_on')} loading={st.get('loading')}"
        f" focused={st.get('focused')} btn={st.get('btn')} viewport={st.get('vp')}"
        f" 本文{len(st.get('left') or '')}文字")
  return False


def _leave_media_confirm(driver, name):
  """画像の確認画面(#media-confirm)から「キャンセル」で元の画面へ戻る。戻れなければリロード。"""
  try:
    img_conform = driver.find_element(By.ID, value="media-confirm")
    if not img_conform.is_displayed():
      return True
    cancels = [e for e in img_conform.find_elements(By.CLASS_NAME, value="switch_content")
               if e.is_displayed()]
    if cancels:
      human_click(driver, cancels[0])
      time.sleep(1.0)
    if not img_conform.is_displayed():
      return True
  except Exception:
    pass
  print(f"  [{name}] 画像の確認画面を閉じられないためリロードします")
  try:
    driver.refresh()
    WebDriverWait(driver, 15).until(
      lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
  except Exception:
    pass
  return False


def _choose_file_via_chooser(driver, trigger, input_id, file_path, name=""):
  """trigger をマウスで押してファイル選択画面を開き、そこで file_path を選ぶ。選べたら True。

  Chrome の DevTools の機能（Page.setInterceptFileChooserDialog）で、OS のファイル選択
  ダイアログを画面に出す代わりに「選択画面が開いた」ことだけを受け取り、
  DOM.setFileInputFiles でファイルを渡す（Puppeteer の FileChooser と同じ仕組み）。
  ページから見ると「写真・動画を押す → 選択画面が開く → 少ししてファイルが選ばれる」になる。
  受け取りを有効にできないときは押さない（OS のダイアログが開くと自動操作で閉じられないため）。
  """
  try:
    driver.execute_cdp_cmd("Page.setInterceptFileChooserDialog", {"enabled": True})
  except Exception as e:
    print(f"  [{name}] ファイル選択画面を受け取れないため、画像は送りません: {type(e).__name__}: {e}")
    return False
  obj = None
  try:
    if not human_click(driver, trigger):
      print(f"  [{name}] 「写真・動画」を押せませんでした")
      return False
    # 選択画面でファイルを探して選ぶ間
    time.sleep(random.uniform(1.8, 4.5))
    res = driver.execute_cdp_cmd("Runtime.evaluate", {
      "expression": f"document.getElementById({json.dumps(input_id)})"})
    obj = (res.get("result") or {}).get("objectId")
    if not obj:
      print(f"  [{name}] ファイル欄(#{input_id})が見つかりません")
      return False
    driver.execute_cdp_cmd("DOM.setFileInputFiles", {
      "files": [os.path.abspath(file_path)], "objectId": obj})
    return True
  except Exception as e:
    print(f"  [{name}] ファイルを選べませんでした: {type(e).__name__}: {e}")
    return False
  finally:
    if obj:
      try:
        driver.execute_cdp_cmd("Runtime.releaseObject", {"objectId": obj})
      except Exception:
        pass
    try:
      driver.execute_cdp_cmd("Page.setInterceptFileChooserDialog", {"enabled": False})
    except Exception:
      pass


def send_media_file(driver, wait, name, image_path, max_wait=MEDIA_SEND_WAIT_SEC):
  """メッセージ詳細ページで画像ファイルを送る。送れたら True。

  流れ: 「写真・動画」（PC は右メニュー、SP は ＋アイコン）→ ファイル選択(#upload_file)
        → 確認画面(#media-confirm) → 「送信する」(#submit_button)

  サイトの JS（messagedetail.js）を読むと、アップロード API が
  ポイント不足(110)以外で失敗したときは何も表示せず、ボタンを無効化したまま
  確認画面に留まる。以前は while img_conform.is_displayed() で無限に待っていて、
  画像送信画面のまま止まっていたので、上限を設けて失敗時は「キャンセル」で戻る。
  """
  img_conform = driver.find_element(By.ID, value="media-confirm")
  if is_pc_mode(driver):
    # PC 版には ＋ ボタンが無い。右メニューの「写真・動画」をマウスで押して
    # ファイル選択画面を開き、そこでファイルを選ぶ（_choose_file_via_chooser）。
    # 以前は押さずにファイル欄へ直接渡していたが、人の操作ではありえない流れだった。
    trigger = driver.find_elements(
      By.CSS_SELECTOR, ".pc_right_bar .ds_message_detail_menu_item.upload_picture")
    if not trigger:
      print(f"  [{name}] 右メニューに「写真・動画」が見つかりません")
      return False
    time.sleep(random.uniform(0.5, 1.2))
    if not _choose_file_via_chooser(driver, trigger[0], "upload_file", image_path, name):
      return False
  else:
    plus_icon = driver.find_elements(By.ID, value="ds_js_media_display_btn")
    if not plus_icon:
      print(f"  [{name}] 画像の＋アイコンが見つかりません")
      return False
    time.sleep(1)
    human_click(driver, plus_icon[0])
    time.sleep(1)
    upload_file = driver.find_element(By.ID, "upload_file")
    upload_file.send_keys(image_path)

  # 確認画面はファイル読み込み後に出る（サイト側に 3 秒のタイムアウト保険あり）
  for _ in range(16):
    if img_conform.is_displayed():
      break
    time.sleep(0.5)
  else:
    print(f"  [{name}] 画像の確認画面が表示されませんでした")
    return False
  time.sleep(random.uniform(0.8, 1.6))

  def _click_submit():
    submit = driver.find_element(By.ID, value="submit_button")
    human_click(driver, submit)  # 画面外ならホイールで出してから押す

  _click_submit()
  clicks = 1
  started = time.time()
  idle = 0
  while time.time() - started < max_wait:
    time.sleep(1.0)
    if not img_conform.is_displayed():
      return True
    modal = _visible_modal_text(driver)
    if modal:
      # ポイント不足 / お相手が年齢確認されていない 等
      print(f"  [{name}] ❌ 画像の送信がサイト側で弾かれました: {modal}")
      break
    st = driver.execute_script("""
      const b = document.getElementById('submit_button');
      const l = document.getElementById('loading');
      return {disabled: b ? b.disabled : null, loading: l ? l.classList.contains('in') : false};
    """) or {}
    if st.get("loading"):
      idle = 0  # アップロード中
      continue
    if st.get("disabled"):
      # スピナーが消えたのにボタンが無効のまま = API が失敗して何も表示されない経路
      print(f"  [{name}] ❌ 画像の送信がサイト側で失敗しました（確認画面のまま）")
      break
    idle += 1
    if idle >= 4 and clicks < 3:
      # 何も起きていない → クリックが効いていない
      print(f"  [{name}] 画像の「送信する」を押し直します({clicks}/2)")
      _click_submit()
      clicks += 1
      idle = 0
  else:
    print(f"  [{name}] ❌ 画像の送信を{max_wait}秒待ちましたが完了しませんでした")

  _leave_media_confirm(driver, name)
  return False


def _select_option_value(driver, select_el, value):
  """<select> の値を選ぶ。選べたら True。

  プルダウン本体をマウスで押して開き、キー操作で選ぶ（human_click → _human_select_option）。
  このサイトの select は option が display:none のことがあるが、option は
  クリック位置ではなくラベルで選ぶので問題ない。
  選べなかったときに JS で値を入れることはしない（本人の方針 2026-12-15:
  マウス以外の方法での選択は絶対にしない）。
  """
  if str(select_el.get_attribute("value")) == str(value):
    return True
  target = None
  for opt in select_el.find_elements(By.TAG_NAME, "option"):
    if str(opt.get_attribute("value")) == str(value):
      target = opt
      break
  if target is None:
    print(f"[select] 値 {value} の項目がありません")
    return False
  try:
    human_click(driver, target)
  except HumanSelectError:
    return False
  return str(select_el.get_attribute("value")) == str(value)


def set_footprint_settings(driver, wait):
  """足あと設定を確認し、違っていたら直す。

  TOP → マイページ → 各種設定 → 足あと設定 と辿った先のページ。
  望ましい状態:
    足あとを残す   : ON          (enable=1)
    女性を表示する : OFF(男性のみ) (view=1)
  既に正しければ何も変更せず、保存も行わない。
  """
  driver.get(hm_url(driver, "ashiato_setting.php"))
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1.5)

  from selenium.webdriver.support.ui import Select

  changed = False

  # 足あとを残す (enable: 0=残さない, 1=残す)
  enable_sel = driver.find_elements(By.CSS_SELECTOR, "select[name='enable']")
  if not enable_sel:
    print("  足あと設定: enable が見つかりません")
  else:
    s = Select(enable_sel[0])
    cur = s.first_selected_option.get_attribute("value")
    if cur == "1":
      print(f"  足あとを残す: ON（変更なし）")
    elif _select_option_value(driver, enable_sel[0], "1"):
      changed = True
      print(f"  足あとを残す: OFF → ON に変更")
    else:
      print(f"  足あとを残す: ⚠️ 変更できませんでした")

  # 女性を表示する (view: 0=すべて, 1=男性のみ, 2=女性のみ)
  # 「女性を表示する」を OFF にする＝男性のみ表示
  view_sel = driver.find_elements(By.CSS_SELECTOR, "select[name='view']")
  if not view_sel:
    print("  足あと設定: view が見つかりません")
  else:
    s = Select(view_sel[0])
    cur = s.first_selected_option.get_attribute("value")
    if cur == "1":
      print(f"  女性を表示する: OFF（男性のみ・変更なし）")
    elif _select_option_value(driver, view_sel[0], "1"):
      changed = True
      print(f"  女性を表示する: ON → OFF（男性のみ）に変更")
    else:
      print(f"  女性を表示する: ⚠️ 変更できませんでした")

  # 変更があったときだけ保存する
  if not changed:
    print("  足あと設定: 既に正しいため保存は行いません")
    return
  submit_btn = [e for e in driver.find_elements(By.ID, "submit") if e.is_displayed()]
  if not submit_btn:
    submit_btn = [e for e in driver.find_elements(By.XPATH, "//*[contains(text(),'変更')]")
                  if e.is_displayed()]
  if submit_btn:
    scroll_into_view_and_click(driver, submit_btn[0], "「変更」")
    time.sleep(2.5)
    print("  足あと設定を保存しました")
  else:
    print("  変更ボタンが見つかりません")


# =====================================================================
# ユーザープロフィール解析・スコアリング
# =====================================================================

def get_profile_image_urls(driver):
  """プロフィール詳細ページからユーザー画像URLリストを取得（background-image形式）"""
  import re
  result = driver.execute_script('''
    var found = [];
    document.querySelectorAll("*").forEach(function(el){
      var bg = window.getComputedStyle(el).backgroundImage;
      if(bg && bg !== "none" && bg.includes("pict.happymail.co.jp")){
        var match = bg.match(/url\\(["']?([^"')]+)["']?\\)/);
        if(match) found.push(match[1]);
      }
    });
    // 重複除去・サムネ除外（800px幅を優先）
    return [...new Set(found)].filter(function(u){ return u.includes("/ph/800/") || u.includes("/ph/"); });
  ''')
  return result


def analyze_image_with_claude(image_url, cookies_dict=None):
  """
  Claude APIで画像を解析して「芋っぽい・真面目そう」スコアを返す。
  戻り値: (score: int, reason: str)
  """
  import anthropic
  import httpx
  import base64
  import os

  api_key = os.environ.get('ANTHROPIC_API_KEY', '')
  if not api_key:
    try:
      import settings
      api_key = getattr(settings, 'anthropic_api_key', '')
    except Exception:
      pass
  if not api_key:
    return 0, '(APIキー未設定のためスキップ)'

  try:
    # ブラウザのCookieを使って画像をダウンロード
    headers = {'Referer': 'https://happymail.co.jp/'}
    if cookies_dict:
      headers['Cookie'] = '; '.join([f'{k}={v}' for k, v in cookies_dict.items()])

    resp = httpx.get(image_url, headers=headers, timeout=10, follow_redirects=True)
    if resp.status_code != 200:
      return 0, f'(画像取得失敗: {resp.status_code})'

    image_data = base64.standard_b64encode(resp.content).decode('utf-8')
    media_type = resp.headers.get('content-type', 'image/jpeg').split(';')[0]

    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
      model='claude-haiku-4-5-20251001',
      max_tokens=256,
      messages=[{
        'role': 'user',
        'content': [
          {
            'type': 'image',
            'source': {'type': 'base64', 'media_type': media_type, 'data': image_data},
          },
          {
            'type': 'text',
            'text': (
              'この男性の写真を見て、以下の観点で-10~10点のスコアをつけてください。\n'
              '・芋っぽい・地味・オタク系の見た目: 高スコア\n'
              '・真面目そう・おとなしそう: 高スコア\n'
              '・女性慣れしていなそう・モテなそう: 高スコア\n'
              '・イケメン・チャラい・自信ありそう: 低スコア\n\n'
              '必ず以下の形式のみで答えてください（説明不要）:\n'
              'SCORE:数字 REASON:一言理由'
            ),
          },
        ],
      }],
    )
    text = message.content[0].text.strip()
    import re
    m = re.search(r'SCORE:(\d+)\s+REASON:(.+)', text)
    if m:
      return int(m.group(1)), m.group(2).strip()
    return 0, f'(解析結果: {text[:50]})'

  except Exception as e:
    return 0, f'(画像解析エラー: {e})'


def get_profile_detail(driver, wait):
  """現在開いている詳細ページからプロフィール情報を全取得してdictで返す"""
  profile = {}

  def _text(el):
    """element.text が空でも textContent からテキストを拾う（SP対応）"""
    if el is None:
      return ''
    try:
      val = (el.text or '').strip()
    except Exception:
      val = ''
    if val:
      return val
    try:
      return (driver.execute_script("return arguments[0].textContent;", el) or '').strip()
    except Exception:
      return ''

  # 基本項目（ds_profile_select_list_item: 「ラベル\n値」形式）
  items = driver.find_elements(By.CLASS_NAME, 'ds_profile_select_list_item')
  for item in items:
    text = _text(item)
    if '\n' in text:
      label, value = text.split('\n', 1)
      label = label.strip()
      # 重複キーは最初の値（基本情報）を優先
      if label and label not in profile:
        profile[label] = value.strip()

  # 興味・関心（PC: ds_circle_text_list_item_pc / SP: 該当無の可能性あり）
  interests = driver.find_elements(By.CLASS_NAME, 'ds_circle_text_list_item_pc')
  if not interests:
    interests = driver.find_elements(By.CSS_SELECTOR, '[class*="circle_text_list_item"]')
  profile['興味'] = [t for t in (_text(el) for el in interests) if t]

  # 自己紹介文
  intro_els = driver.find_elements(By.CLASS_NAME, 'translate_body')
  profile['自己紹介'] = _text(intro_els[0]) if intro_els else ''

  # ニックネーム：「XXXさんを通報する」要素から抽出（最も確実）
  tuhou_el = driver.find_elements(By.CSS_SELECTOR, '[class*=tuhou]')
  if tuhou_el:
    profile['名前'] = _text(tuhou_el[0]).replace('さんを通報する', '')
  else:
    name_el = driver.find_elements(By.CSS_SELECTOR, '.profile_name_text, [class*=profile_name], [class*=nickname]')
    profile['名前'] = _text(name_el[0]) if name_el else ''

  login_el = driver.find_elements(By.CSS_SELECTOR, '[class*=login_date], [class*=last_login]')
  profile['最終ログイン'] = _text(login_el[0]) if login_el else ''

  # プロフ画像URL（background-imageから取得）
  image_urls = get_profile_image_urls(driver)
  profile['画像あり'] = len(image_urls) > 0
  profile['画像urls'] = image_urls

  # 現在のURL（user_id取得用）
  profile['url'] = driver.current_url

  return profile


def score_user(profile):
  """
  プロフィール情報から「好みタイプ」スコアを算出する。
  点数が高いほど好みに合致。

  判定基準:
    - 道程・女性慣れしていない (inexperienced)
    - 年収が低い
    - 真面目そう・芋っぽい
  """
  score = 0
  reasons = []
  intro = profile.get('自己紹介', '')
  interests = profile.get('興味', [])

  # ── 年収スコア ──────────────────────────────
  income = profile.get('年収', '')
  if not income:
    score += 3
    reasons.append('年収未記入(+0)')
  elif '～300' in income or '300万円未満' in income:
    score += 5
    reasons.append(f'年収低め {income}(+20)')
  elif '300～600' in income:
    score += 2
    reasons.append(f'年収やや低め {income}(+10)')
  elif '600～1000' in income:
    score += 1
  elif '1000万' in income or '5000万' in income:
    score -= 1
    reasons.append(f'高収入 {income}(-10)')

  # ── 年齢スコア ──────────────────────────────
  age = profile.get('年齢', '') or profile.get('age', '')
  age_score_map = {
    "18～19": 4, "18~19": 4,
    "20代前半": 4, "20代半ば": 4, "20代後半": 4,
    "30代前半": 2, "30前半": 2,
  }
  age_matched = False
  for key, val in age_score_map.items():
    if key and key in age:
      score += val
      reasons.append(f'年齢:{age}(+{val})')
      age_matched = True
      break
  if not age_matched and age:
    score += 1
    reasons.append(f'年齢:{age}(+1)')

  # ── 職業スコア ──────────────────────────────
  job = profile.get('職業', '')
  job_scores = {
    "看護師": 3, "医療": 3,
    "会社員": 2, "公務員": 2, "飲食": 2,
    "大学生": 1, "フリーランス": 1,
    "院生": 0, "アパレル": 0,
    "夜職": -5, "風俗": -5,
  }
  for key, val in job_scores.items():
    if key in job:
      score += val
      sign = '+' if val >= 0 else ''
      reasons.append(f'職業:{job}({sign}{val})')
      break

  # ── 道程・女性慣れしていない ──────────────────────────
  inexperienced_words = [
    '奥手', '人見知り', '草食', 'コミュ障', '慣れていない', '初めて', '初心者',
    '緊張', 'モテない', '女性と話す', '苦手', '話しかけてください', 'リードして',
    'リードされたい', 'ぼっち', '友達いない', '孤独', '引きこもり', '内気',
  ]
  hit_words = [w for w in inexperienced_words if w in intro]
  if hit_words:
    add = min(len(hit_words) * 8, 30)
    score += add
    reasons.append(f'道程ワード{hit_words}(+{add})')

  # 自己紹介が短い・ぎこちない
  if len(intro) < 30 and intro:
    score += 8
    reasons.append(f'自己紹介が短い({len(intro)}文字)(+8)')
  elif len(intro) == 0:
    score += 12
    reasons.append('自己紹介なし(+12)')

  # ── 芋っぽい・真面目系 ──────────────────────────────
  nerdy_words = [
    'アニメ', 'ゲーム', '漫画', 'マンガ', 'フィギュア', '鉄道', '電車',
    'プログラム', 'コード', 'パソコン', 'PC', '読書', '映画鑑賞', '一人',
    '在宅', 'テレワーク', 'インドア', 'ニコニコ', 'YouTube', '料理',
  ]
  nerdy_interests = [w for w in nerdy_words if w in intro or w in ' '.join(interests)]
  if nerdy_interests:
    add = min(len(nerdy_interests) * 5, 25)
    score += add
    reasons.append(f'芋系ワード{nerdy_interests}(+{add})')

  # ── 画像なし ──────────────────────────────────
  if not profile.get('画像あり'):
    score += 15
    reasons.append('プロフ画像なし(+15)')

  # ── スタイル ──────────────────────────────────
  style = profile.get('スタイル', '')
  if style in ['やや細め', '細め']:
    score += 5
    reasons.append(f'スタイル:{style}(+5)')
  elif style == 'ぽっちゃり':
    score += 8
    reasons.append(f'スタイル:{style}(+8)')

  # ── タバコ ────────────────────────────────────
  tobacco = profile.get('タバコ', '')
  if '吸わない' in tobacco:
    score += 5
    reasons.append('非喫煙(+5)')

  # ── 出会いの目的（真面目系）──────────────────────
  purpose_text = ' '.join(profile.get('興味', []))
  if '友達' in purpose_text or '真剣' in purpose_text or '結婚' in purpose_text:
    score += 8
    reasons.append('真剣系目的(+8)')

  return score, reasons


def analyze_profile_list(driver, wait, top_n=10):
  """
  プロフ一覧の上位top_nユーザーを順に詳細ページで解析してスコア一覧を返す。
  戻り値: list of dict {name, score, reasons, profile, url}
  """
  driver.get('https://happymail.co.jp/app/html/profile_list.php?a=a')
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)

  results = []
  for idx in range(1, top_n + 1):
    try:
      url = f'https://happymail.co.jp/app/html/profile_detail_list.php?a=a&from=profp&idx={idx}'
      driver.get(url)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1)

      # 存在チェック（一覧の範囲外なら終了）
      if 'profile_list' in driver.current_url and 'detail' not in driver.current_url:
        break

      profile = get_profile_detail(driver, wait)
      score, reasons = score_user(profile)

      # 画像がある場合はClaude APIで画像解析してスコア加算
      image_urls = profile.get('画像urls', [])
      if image_urls:
        cookies_dict = {c['name']: c['value'] for c in driver.get_cookies()}
        img_score, img_reason = analyze_image_with_claude(image_urls[0], cookies_dict)
        if img_score > 0:
          score += img_score
          reasons.append(f'画像解析+{img_score}点({img_reason})')

      name = profile.get('名前') or profile.get('ニックネーム', f'user{idx}')
      results.append({
        'name': name,
        'score': score,
        'reasons': reasons,
        'profile': profile,
        'url': profile['url'],
      })
      print(f"  [{idx}] {name} | 年収:{profile.get('年収','-')} | 職業:{profile.get('職業','-')} | スコア:{score}")

    except Exception as e:
      print(f"  [{idx}] エラー: {e}")
      continue

  # スコア降順にソート
  results.sort(key=lambda x: x['score'], reverse=True)
  return results


def print_score_report(results):
  """スコアリング結果をわかりやすく表示"""
  print(f"\n{'='*55}")
  print(f"  スコアランキング (高スコア = 好みタイプ)")
  print(f"{'='*55}")
  for i, r in enumerate(results, 1):
    p = r['profile']
    print(f"\n{i}位 {r['name']}  スコア:{r['score']}点")
    print(f"  年齢:{p.get('年齢','-')} 居住地:{p.get('居住地','-')} 年収:{p.get('年収','-')}")
    print(f"  職業:{p.get('職業','-')} スタイル:{p.get('スタイル','-')}")
    print(f"  自己紹介: {p.get('自己紹介','')[:60]}")
    print(f"  理由: {', '.join(r['reasons'])}")
    print(f"  URL: {r['url']}")


def score_and_send_fst_message(name, driver, wait, fst_message, image_path, user_check_cnt=None):
  """
  プロフ一覧からuser_check_cnt人をスコアリングして、
  最高スコアのユーザーにfst_messageを送信する。

  Args:
    name: 自キャラ名（ログ用）
    driver: WebDriver
    wait: WebDriverWait
    fst_message: 送信する初回メッセージ（{name}で相手名を埋め込み可）
    user_check_cnt: 確認するユーザー数（Noneの場合は8〜14のランダム）
  Returns:
    送信先ユーザー名（送信できなかった場合はNone）
  """
  if user_check_cnt is None:
    user_check_cnt = random.randint(8, 14)

  print(f"  [{name}] プロフ一覧から{user_check_cnt}人をスコアリング中...")

  driver.get('https://happymail.co.jp/app/html/profile_list.php?a=a')
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)

  results = []
  cookies_dict = {c['name']: c['value'] for c in driver.get_cookies()}

  for idx in range(1, user_check_cnt + 1):
    try:
      url = f'https://happymail.co.jp/app/html/profile_detail_list.php?a=a&from=profp&idx={idx}'
      driver.get(url)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1)

      if 'detail' not in driver.current_url:
        break

      # メッセージ履歴チェック（mail_history_off = 未送信、それ以外はスキップ）
      mail_el = driver.find_elements(By.CLASS_NAME, 'ds_profile_detail_mail')
      if mail_el and 'mail_history_off' not in mail_el[0].get_attribute('class'):
        print(f"    [{idx}] 送信済みスキップ")
        continue

      profile = get_profile_detail(driver, wait)
      score, reasons = score_user(profile)

      # 画像解析
      image_urls = profile.get('画像urls', [])
      if image_urls:
        img_score, img_reason = analyze_image_with_claude(image_urls[0], cookies_dict)
        print(f"    [{idx}] 画像解析スコア: {img_score}点 ({img_reason})")
        if img_score > 0:
          score += img_score
          reasons.append(f'画像+{img_score}({img_reason})')

      # NGワードチェック
      intro = profile.get('自己紹介', '')
      ngword_list = ['通報', '業者', '金銭', '条件', 'サクラ']
      if any(ng in intro for ng in ngword_list):
        print(f"    [{idx}] NGワード検出スキップ")
        continue

      user_name = profile.get('名前') or f'user{idx}'

      results.append({
        'name': user_name,
        'score': score,
        'reasons': reasons,
        'profile': profile,
        'url': driver.current_url,
        'idx': idx,
      })
      print(f"    [{idx}] {user_name} スコア:{score} ({', '.join(reasons[:3])})")

    except Exception as e:
      print(f"    [{idx}] エラー: {e}")
      continue

  if not results:
    print(f"  [{name}] 送信対象が見つかりませんでした")
    return None

  # 最高スコアのユーザーへ移動
  results.sort(key=lambda x: x['score'], reverse=True)
  best = results[0]
  print(f"  [{name}] 最高スコア: {best['name']} ({best['score']}点) → メッセージ送信")

  driver.get(best['url'])
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1.5)

  try:
    # メッセージボタンをクリック（ds_profile_target_btn）
    mail_btn = driver.find_elements(By.CLASS_NAME, 'ds_profile_target_btn')
    if not mail_btn:
      print(f"  [{name}] メッセージボタンが見つかりません")
      return None
    human_click(driver, mail_btn[0])
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(1.5)
    # メッセージ入力
    text_area = driver.find_elements(By.ID, 'text-message')
    if not text_area:
      print(f"  [{name}] テキストエリアが見つかりません")
      return None
    message = generate_fst_message_with_ai(name, fst_message, best['profile'])
    human_type(driver, text_area[0], message)
    driver.execute_script("arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", text_area[0])
    driver.execute_script("arguments[0].dispatchEvent(new Event('change', {bubbles:true}));", text_area[0])
    human_sleep(1.0, 3.0)

    # テキスト送信（青い三角アイコン）
    send_icon = driver.find_elements(By.CSS_SELECTOR, '.icon-message_send')
    if not send_icon:
      send_icon = driver.find_elements(By.ID, 'submit_button')
    if not send_icon:
      print(f"  [{name}] 送信ボタンが見つかりません")
      return None
    driver.execute_script('arguments[0].scrollIntoView({block:"center"});', send_icon[0])
    human_click(driver, send_icon[0])
    time.sleep(3)

    # 年齢確認ポップアップ対応
    age_confirm = driver.find_elements(By.CSS_SELECTOR, 'button.modal-confirm.modal-button-blue')
    if age_confirm and age_confirm[0].is_displayed():
      print(f"  [{name}] 年齢確認ポップアップ → はい をクリック")
      age_confirm[0].click()
      time.sleep(3)
    send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
    reload_cnt = 0
    if not send_msg_elem:
      print(f"  [{name}] → {best['name']} にテキスト送信完了（送信確認要素なし）")
      # 画像送信へスキップ
      local_img_path = None
      if image_path:
        try:
          local_img_path = f"{name}_fst_img.png"
          func.download_image(image_path, local_img_path)
          file_input = driver.find_elements(By.CSS_SELECTOR, 'input[type="file"]')
          if file_input:
            file_input[0].send_keys(os.path.abspath(local_img_path))
            time.sleep(2)
            confirm_btn = driver.find_elements(By.CSS_SELECTOR, '.preview__btn--send, #submit_button')
            if confirm_btn:
              human_click(driver, confirm_btn[0])
              time.sleep(2)
              print(f"  [{name}] → 画像送信完了")
        except Exception as img_e:
          print(f"  [{name}] 画像送信エラー: {img_e}")
        finally:
          if local_img_path and os.path.exists(local_img_path):
            os.remove(local_img_path)
      return best['name']
    most_recent_msg = send_msg_elem[-1]
    script = """
      var element = arguments[0];

      // 除外するクラスを持つ子要素を取得
      var elementsToRemove = element.querySelectorAll('.transit_info, .message__block__body__time');

      // 一時的に削除
      elementsToRemove.forEach(el => el.remove());

      // 要素Aのテキストを取得
      var textContent = element.textContent.trim();

      // 削除した子要素を元に戻す
      elementsToRemove.forEach(el => element.appendChild(el));

      return textContent;
      """
      
    most_recent_msg = driver.execute_script(script, most_recent_msg) 
    most_recent_msg_clean = func.normalize_text(most_recent_msg)
    fst_message_clean = func.normalize_text(message)
    while most_recent_msg_clean != fst_message_clean:
      # print(most_recent_msg)
      # print("~~~~~~~~~~~~~~~~~~~~")
      # print(return_foot_message)
      driver.refresh()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(wait_time)
      send_msg_elem = driver.find_elements(By.CLASS_NAME, value="message__block__body__text--female")
      reload_cnt += 1
      if reload_cnt == 1:
        driver.refresh()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(wait_time)
        break
    print(f"  [{name}] → {best['name']} にテキスト送信完了")

    # 画像送信
    local_img_path = None
    if image_path:
      try:
        local_img_path = f"{name}_fst_img.png"
        img_response = requests.get(image_path)
        with open(local_img_path, 'wb') as f:
          f.write(img_response.content)
        local_img_path = os.path.abspath(local_img_path)

        # +アイコンをクリックして画像アップロード
        plus_icon = driver.find_elements(By.CLASS_NAME, 'icon-message_plus')
        if plus_icon:
          human_click(driver, plus_icon[0])
          time.sleep(1)
        upload_file = driver.find_elements(By.ID, 'upload_file')
        if upload_file:
          upload_file[0].send_keys(local_img_path)
          time.sleep(2)
          img_submit = driver.find_elements(By.ID, 'submit_button')
          if img_submit:
            driver.execute_script('arguments[0].scrollIntoView({block:"center"});', img_submit[0])
            human_click(driver, img_submit[0])
            time.sleep(2)
            print(f"  [{name}] 画像送信完了")
      except Exception as e:
        print(f"  [{name}] 画像送信エラー: {e}")
      finally:
        if local_img_path and os.path.exists(local_img_path):
          os.remove(local_img_path)

    return best['name']
  except Exception as e:
    print(f"  [{name}] メッセージ送信エラー: {e}")
    return None


def return_matching_one(name, driver, wait, fst_message):
  """
  マッチング一覧（タイプ→マッチングタブ）から未返信の先頭ユーザー1人に
  fst_message を送信する。1ラウンド1件版（軽量・上限なし）。

  Args:
    name: 自キャラ名（ログ用）
    driver: WebDriver
    wait: WebDriverWait
    fst_message: 初回メッセージ（{name} で相手名埋め込み可）
  Returns:
    送信先ユーザー名 / 送れなければ None
  """
  if not fst_message:
    print(f"  [{name}] fst_message 未設定のためスキップ")
    return None

  if catch_warning_screen(driver):
    print(f"  [{name}] 警告画面の可能性")
    return None

  driver.get("https://happymail.co.jp/sp/app/html/type_list.php")
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1.5)
  catch_warning_screen(driver)

  # マッチングタブ（ds_common_tab_item[2]）をクリック
  tab_items = driver.find_elements(By.CLASS_NAME, value="ds_common_tab_item")
  if len(tab_items) < 3:
    print(f"  [{name}] マッチングタブが見つかりません")
    return None
  human_click(driver, tab_items[2])
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1)

  active = driver.find_elements(By.CLASS_NAME, value="active")
  if not active:
    print(f"  [{name}] active タブが見つかりません")
    return None
  matching_users = active[0].find_elements(By.CLASS_NAME, value="type_list_outer")
  if not matching_users:
    print(f"  [{name}] マッチングユーザーなし")
    return None

  target_idx = None
  for i, u in enumerate(matching_users):
    try:
      name_field = u.find_element(By.CLASS_NAME, value="ds_like_list_name")
      # 送信済みは name 横に img アイコンが付くのでスキップ
      if name_field.find_elements(By.TAG_NAME, value="img"):
        continue
      target_idx = i
      break
    except Exception:
      continue

  if target_idx is None:
    print(f"  [{name}] 未返信マッチングなし")
    return None

  try:
    name_field = matching_users[target_idx].find_element(By.CLASS_NAME, value="ds_like_list_name")
    user_name = (name_field.text or "").strip()
    msg_btn = matching_users[target_idx].find_element(By.CLASS_NAME, value="message_button")
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", msg_btn)
    time.sleep(0.5)
    human_click(driver, msg_btn)
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(1.5)
    catch_warning_screen(driver)
  except Exception as e:
    print(f"  [{name}] message_button クリック失敗: {e}")
    return None

  # NGワードチェック
  prof_text = driver.find_elements(By.CLASS_NAME, value="ds_common_text")
  if prof_text:
    intro_raw = prof_text[0].text or ""
    if "プロフィール情報の取得に失敗しました" in intro_raw:
      print(f"  [{name}] プロフィール取得失敗スキップ: {user_name}")
      return None
    intro = intro_raw.replace(" ", "").replace("\n", "")
    if any(ng in intro for ng in ["通報", "業者", "金銭", "条件"]):
      print(f"  [{name}] NGワード検出スキップ: {user_name}")
      return None

  try:
    text_area = driver.find_element(By.ID, value="text-message")
    msg = fst_message.format(name=user_name) if user_name else fst_message
    human_type(driver, text_area, msg)
    driver.execute_script("arguments[0].dispatchEvent(new Event('input', {bubbles:true}));", text_area)
    human_sleep(1.0, 2.0)

    submit_btn = driver.find_element(By.ID, value="submitButton")
    # 送信ボタンは画面下に固定されたバーの中にあり scrollIntoView が効かないので、
    # 横スクロールしてから押す
    scroll_into_view_and_click(driver, submit_btn, label="送信ボタン")
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    print(f"  [{name}] → {user_name} にマッチング返し送信完了")
    return user_name
  except Exception as e:
    print(f"  [{name}] マッチング返し送信エラー: {e}")
    print(traceback.format_exc())
    return None


def score_and_type(name, driver, wait, user_check_cnt=None):
  """
  プロフ一覧から user_check_cnt 人をスコアリングして、
  最高スコアのユーザーに「タイプ」を送信する。

  Args:
    name: 自キャラ名（ログ用）
    driver: WebDriver
    wait: WebDriverWait
    user_check_cnt: スコアリングする候補数（Noneで 8〜14 のランダム）
  Returns:
    タイプ送信先ユーザー名（送信できなかった場合は None）
  """
  if user_check_cnt is None:
    user_check_cnt = random.randint(8, 14)

  print(f"  [{name}] プロフ一覧から{user_check_cnt}人をスコアリング中...")

  if catch_warning_screen(driver):
    print(f"  [{name}] 警告画面の可能性")
    return None

  driver.get('https://happymail.co.jp/app/html/profile_list.php?a=a')
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)

  results = []
  cookies_dict = {c['name']: c['value'] for c in driver.get_cookies()}

  for idx in range(1, user_check_cnt + 1):
    try:
      url = f'https://happymail.co.jp/app/html/profile_detail_list.php?a=a&from=profp&idx={idx}'
      driver.get(url)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1)

      if 'detail' not in driver.current_url:
        break

      profile = get_profile_detail(driver, wait)
      score, reasons = score_user(profile)

      intro = profile.get('自己紹介', '')
      ngword_list = ['通報', '業者', '金銭', '条件', 'サクラ']
      if any(ng in intro for ng in ngword_list):
        print(f"    [{idx}] NGワード検出スキップ")
        continue

      image_urls = profile.get('画像urls', [])
      if image_urls:
        img_score, img_reason = analyze_image_with_claude(image_urls[0], cookies_dict)
        if img_score > 0:
          score += img_score
          reasons.append(f'画像+{img_score}({img_reason})')

      user_name = profile.get('名前') or f'user{idx}'

      results.append({
        'name': user_name,
        'score': score,
        'reasons': reasons,
        'url': driver.current_url,
        'idx': idx,
      })
      print(f"    [{idx}] {user_name} スコア:{score} ({', '.join(reasons[:3])})")
    except Exception as e:
      print(f"    [{idx}] エラー: {e}")
      continue

  if not results:
    print(f"  [{name}] スコア対象なし")
    return None

  results.sort(key=lambda x: x['score'], reverse=True)
  best = results[0]
  print(f"  [{name}] 最高スコア: {best['name']} ({best['score']}点) → タイプ送信")

  driver.get(best['url'])
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1.5)
  catch_warning_screen(driver)

  try:
    type_button = driver.find_elements(By.ID, value="btn-type")
    if not type_button:
      print(f"  [{name}] タイプボタンが見つかりません")
      return None
    classes = type_button[0].get_attribute("class") or ""
    # class に 'on' が無い / 'disabled' があるなら送信不可
    if "disabled" in classes or " on" not in (" " + classes):
      print(f"  [{name}] タイプ送信不可（class='{classes}'）")
      return None
    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", type_button[0])
    human_click(driver, type_button[0])
    time.sleep(2)
    print(f"  [{name}] → {best['name']} にタイプ送信完了")
    return best['name']
  except Exception as e:
    print(f"  [{name}] タイプ送信エラー: {e}")
    print(traceback.format_exc())
    return None


def return_foot_message_roll(name, driver, wait, login_id, password, return_foot_message, return_foot_img):
  warning_pop = catch_warning_screen(driver)
  daily_limit = 111

  if return_foot_img:
    # 画像データを取得してBase64にエンコード
    image_response = requests.get(return_foot_img)
    image_base64 = base64.b64encode(image_response.content).decode('utf-8')
    # ローカルに一時的に画像ファイルとして保存
    image_filename = f"{name}_image.png"
    with open(image_filename, 'wb') as f:
        f.write(base64.b64decode(image_base64))
    # 画像の保存パスを取得
    image_path = os.path.abspath(image_filename)
  else:
    image_path = ""
    image_filename = None 
  nav_item_click("マイページ", driver, wait)
  # 足あとをクリック
  return_footpoint = driver.find_element(By.CLASS_NAME, value="icon-ico_footprint")
  human_click(driver, return_footpoint)
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1.5)


# ===== Bot対策ヘルパー関数群 =====

# human_sleep は widget/human_input.py に共通化（下の import で再公開）

def human_scroll(driver, times=None):
  """人間的なスクロール動作を模倣（本物の wheel イベント＋豊かなランダム性）。

  window.scrollBy は wheel/タッチのデルタが残らないため計測側に不自然に見える。
  human_input.human_wheel（直前のカーソル位置で回す。Windows はホイールの目盛り、
  Mac はトラックパッドのスワイプ）を使い、さらに:
    - スクロール量の分布を3種（短くさっと / 通常 / 長い読み）
    - 約15%で「少し読み過ぎて戻す」補正
    - 各スクロール後のポーズを重み付きでばらつかせる（素早い走査〜長い読了）
  ホイールが回せなくても JS でのスクロールには切り替えない。
  """
  if times is None:
    times = random.randint(1, 3)
  for _ in range(times):
    # スクロール量の分布: さっと見る / 通常 / 長い読み
    amount = random.choice([
      random.randint(80, 250),
      random.randint(200, 500),
      random.randint(400, 900),
    ])
    if not human_wheel(driver, amount):
      return
    # 読み過ぎ補正: 少し下まで行ってから戻す（約15%）
    if random.random() < 0.15:
      over = random.randint(60, 160)
      human_wheel(driver, over)
      time.sleep(random.uniform(0.3, 0.9))
      human_wheel(driver, -over)
    # 読んでから次のスクロールまで（重み付き: 素早い走査が中心、時々長い読了）
    r = random.random()
    if r < 0.55:
      time.sleep(random.uniform(0.3, 1.0))
    elif r < 0.9:
      time.sleep(random.uniform(1.0, 2.5))
    else:
      time.sleep(random.uniform(2.5, 5.0))


def human_dwell(driver, interest_level="normal"):
  """ページ滞在を模倣（interest_levelで閲覧時間を変える）"""
  if interest_level == "high":
    human_scroll(driver, random.randint(2, 4))
    human_sleep(5.0, 15.0)
  elif interest_level == "low":
    human_sleep(1.0, 3.0)
  else:
    human_scroll(driver, random.randint(1, 2))
    human_sleep(2.0, 6.0)


# ===== CDP ベースの入力（Bot 検出対策） ==================================
# execute_script("arguments[0].value = ...") による直接代入は
#   - keydown/keypress/input/keyup が一切発生しない
#   - 0ms で全文が出現する（日本語なら composition イベントも無い）
#   - click も isTrusted:false になる
# ため Bot 判定の決定的な材料になる。
# CDP の Input.* はブラウザの入力層に直接イベントを注入するので
# isTrusted:true になり、実際の打鍵・クリックと区別がつかない。

# CDP ベースの入力は widget/human_input.py に共通化した。
# 既存コードが happymail.human_click(...) のまま呼べるよう再公開する。
from widget.human_input import (  # noqa: E402,F401
  _element_center, human_click, human_type, human_sleep, ensure_focused,
  human_press_enter, _glide, human_wheel, human_scroll_into_view,
  human_scroll_to_bottom, HumanSelectError,
)


def stealth_setup(driver):
  """自動化痕跡を除去する（PC デフォルト UA 版）。

  --user-agent を指定しない運用なので、UA・Client Hints・WebGL は実物のまま通る。
  iPhone 偽装の分岐も Emulation.setUserAgentOverride も不要
  （sec-ch-ua-platform: "Windows" と navigator.platform=iPhone の矛盾を作るため）。
  残すのは chromedriver 接続が残りうるものだけ:
    - navigator.webdriver → true のときだけ false に（実Chromeは false。
      undefined に上書きすると Fingerprint2 のハッシュに "undefined" という
      変な値が入り、それ自体が痕跡になる）
    - window.chrome.runtime の最低限
    - permissions.query の notifications 整合
  languages は上書きしない（Accept-Language ヘッダと矛盾するため）。
  """
  _stealth_js = r'''
    (function() {
      // navigator.webdriver: true のときだけ false に寄せる（実測では既に false）
      try {
        if (navigator.webdriver === true) {
          Object.defineProperty(navigator, 'webdriver', {get: () => false});
        }
      } catch(e){}
      // window.chrome を最低限それらしく
      try { if (!window.chrome) { window.chrome = {runtime: {}}; } } catch(e){}
      // permissions.query の矛盾を修正（notifications が prompt を返すのが自然）
      try {
        const origQuery = window.navigator.permissions && window.navigator.permissions.query;
        if (origQuery) {
          window.navigator.permissions.query = (params) => (
            params && params.name === 'notifications'
              ? Promise.resolve({ state: Notification.permission })
              : origQuery(params)
          );
        }
      } catch(e){}
      // plugins が空のときだけ実物っぽいダミー（実Chromeは5個あり通常発動しない）
      try {
        if (navigator.plugins.length === 0) {
          Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
        }
      } catch(e){}

      // --- chromedriver の cdc_ 変数を列挙から隠す -------------------------
      // chromedriver は全ページに window.cdc_adoQpoasnfa76pfcZLmcfl_*（8個）を
      // 定義する（attach モードでも注入されることを 9222 で実測）。Object.keys /
      // for-in スキャンは定番の検出方法なので、非列挙のアクセサ記述子に差し替える。
      //   - 名詞アクセスはそのまま動く → chromedriver 本体の要素検索も正常
      //   - 列挙には出ない → スキャン系検出を回避
      //   - 注入より先に走っても後で走っても成立（順序非依存）
      // ※バイナリパッチ（patch_chromedriver_cdc）は WDAC/App Control にブロック
      //   されるため、この JS 方式に一本化した（2026-12-12 実測）。
      try {
        const CDC_NS = "cdc_adoQpoasnfa76pfcZLmcfl_";
        for (const s of ["Array","Object","Promise","Proxy","ShadowRoot","Symbol","JSON","Window"]) {
          const name = CDC_NS + s;
          let v;
          try { v = window[name]; } catch(e) {}
          Object.defineProperty(window, name, {
            configurable: true, enumerable: false,
            get() { return v; }, set(nv) { v = nv; },
          });
        }
      } catch(e){}
    })();
  '''
  try:
    driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {'source': _stealth_js})
  except Exception as e:
    print(f"[stealth] JS注入スキップ（{type(e).__name__}: {e}）")


def generate_fst_message_with_ai(chara_name, base_message, profile):
  """Geminiで相手プロフに合わせたfstメッセージを生成"""
  import settings
  from google import genai

  user_name = profile.get('名前', '')
  intro = profile.get('自己紹介', '')[:200]
  job = profile.get('職業', '')
  interests = profile.get('興味', [])
  interests_str = '、'.join(interests[:5]) if interests else ''
  age = profile.get('年齢', '')

  prompt = f"""あなたは「{chara_name}」というマッチングアプリの女性ユーザーです。
以下の男性に最初のメッセージを送ります。

【相手のプロフィール】
名前: {user_name}
年齢: {age}
職業: {job}
興味: {interests_str}
自己紹介: {intro}

【あなたの元のメッセージ例】
{base_message}

【ルール】
- 元のメッセージのテンションや文体・絵文字の使い方を維持
- 相手のプロフから1つだけ具体的に触れる（趣味や職業など）
- 50〜100文字程度
- 「はじめまして」系の挨拶から始める
- 具体的な内容がない場合は「自己紹介を見て興味を持った」などの無難な理由で触れる
- プロフに触れるポイントがなければ元のメッセージをそのまま使う

メッセージだけを出力してください。"""

  try:
    client = genai.Client(api_key=settings.Gemini_API_KEY)
    response = client.models.generate_content(
      model="gemini-2.0-flash-lite-001",
      contents=prompt,
    )
    result = response.text.strip()
    if result:
      print(f"  [{chara_name}] AI生成メッセージ: {result[:50]}...")
      return result
  except Exception as e:
    print(f"  [{chara_name}] メッセージ生成失敗、デフォルト使用: {e}")

  return base_message.format(name=user_name) if '{name}' in base_message else base_message
