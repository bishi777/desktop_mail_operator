from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
import time
from widget import func, pcmax_2, happymail, progress_report
import settings
import random
import os
from email.utils import formatdate
from email.mime.text import MIMEText
import time
import smtplib
import traceback
from selenium.webdriver.support.ui import WebDriverWait
from datetime import datetime
import sys
import argparse
import re
from widget.human_input import make_driver

POST_SLOTS = [(6, 30), (9, 0), (17, 0), (20, 0)]
# 進捗報告を締める時刻（PCMAX・ハッピーメール共通）
REPORT_HOURS = (10, 14, 18, 22)
HAPPY_METRIC_KEYS = func.progress_metric_keys(func.PROGRESS_METRICS_HAPPYMAIL)

# ページ読み込みの上限秒数。
# Selenium と chromedriver の間の通信は 120 秒で打ち切られ、そうなると
# ReadTimeoutError がループの外まで抜けてドライバー全体が止まる
# （2026-11-26 に PCMAX のトップへの移動で発生）。読み込み上限を未設定だと
# chromedriver は 300 秒待つので、120 秒より短くして chromedriver 側で
# 打ち切らせる（セッションは生きたまま TimeoutException になる）。
PAGE_LOAD_TIMEOUT = 100


def goto(driver, wait, url):
  """url へ移動して読み込み完了を待つ。

  失敗しても例外は投げず、読み込みを止めて False を返す
  （プロキシが絞られて遅いときなど。そのタブは次のループで再試行する）。
  """
  try:
    driver.get(url)
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    return True
  except Exception as e:
    msg = (str(e).strip().splitlines() or [""])[0]
    print(f"⚠️ {url} の読み込みに失敗（次のループで再試行）: {type(e).__name__}: {msg}")
    try:
      driver.execute_script("window.stop();")
    except Exception:
      pass
    return False

# --- ハッピーメール巡回の設定 ---
# トップの URL は UA に合わせて happymail.hm_url(driver, "mbmenu.php") で作る。
# PC の UA なら PC 版 (/app/html/)、iPhone 等の UA ならスマホ版 (/sp/app/html/)。
HAPPY_RETURN_CHECK_CNT = 10      # 新着メール確認のループ上限
HAPPY_MATCHING_CNT = 2           # マッチング返しのチェック件数
HAPPY_REPLY_TOTAL_LIMIT = 2      # タイプ返し＋足跡返しの1ループ合計上限
HAPPY_REPLY_DAILY_LIMIT = 50     # タイプ返し＋足跡返しの1日合計上限（キャラごと）
HAPPY_TYPE_CNT = 2               # タイプ返しの上限（合計上限で頭打ちになる）
HAPPY_RETURN_FOOT_CNT = 2        # 足跡返しの上限（合計上限から差し引かれる）
HAPPY_MATCHING_DAILY_LIMIT = 30  # マッチング返しの1日上限
HAPPY_RETURNFOOT_DAILY_LIMIT = 30  # 足跡返しの1日上限
# タイプ返し・足跡返しの実行間隔。1ループ=約10分なので 2 で約20分おき。
HAPPY_REPLY_EVERY_N_ROLL = 2

def reset_metrics_keep_check_date(d: dict, metric_keys=None) -> dict:
    metric_keys = metric_keys or func.progress_metric_keys(func.PROGRESS_METRICS_PCMAX)
    new_d = {}
    for name, v in (d or {}).items():
        if isinstance(v, dict):
            cd = v.get("check_date", None)
        else:
            # 旧仕様: v が int の場合は fst の値、check_date は無し
            cd = None
        new_d[name] = {k: 0 for k in metric_keys}
        new_d[name]["check_date"] = cd
    return new_d

def parse_port():
    p = argparse.ArgumentParser()
    p.add_argument("port", nargs="?", type=int, help="remote debugging port")
    args = p.parse_args()
    if args.port is not None:
        return args.port
    return getattr(settings, "pcmax_ch_port", None)

def happy_daily_used(daily_counter, name, today):
  """キャラ name の本日分のタイプ返し＋足跡返し送信数を返す。日付が変わっていたらリセットする。"""
  rec = daily_counter.get(name)
  if rec is None or rec["date"] != today:
    rec = {"date": today, "count": 0}
    daily_counter[name] = rec
  return rec["count"]


def happy_daily_add(daily_counter, name, today, n):
  """キャラ name の本日分の送信数に n 件を加算する。"""
  happy_daily_used(daily_counter, name, today)  # 日付リセットを先に通す
  daily_counter[name]["count"] += n


# --- 警告画面（「この登録は利用できません」等）の通知 ----------------------
# 警告画面はキャラ名を読む前に検知されるため、その時点ではどのキャラか分からない。
# 前回までの巡回で特定できた タブ(window handle) → キャラ名 を覚えておき、通知に使う。
_happy_tab_last_name = {}
# 通知済みのキー（キャラ名が分かればキャラ名、分からなければ handle）。
# 同じ警告が毎ループ出ても通知は最初の 1 回だけ（プロセスを再起動するとリセット）。
_happy_warning_notified = set()


def notify_happy_warning_once(handle, tab_no, tab_total, warning_text, url, mail_info, now):
  """ハッピーメールの警告画面を検知したタブについて、通知メールを 1 通だけ送る。

  戻り値: 送信したら True、既に通知済みなら False。
  """
  name = _happy_tab_last_name.get(handle)
  key = name or handle
  if key in _happy_warning_notified:
    return False
  # 送信の成否にかかわらず 1 回で打ち切る（SMTP 不調で毎ループ試行し続けないため）
  _happy_warning_notified.add(key)
  who = name if name else f"不明（タブ {tab_no}/{tab_total}）"
  body = (
    "ハッピーメールで警告画面を検知しました。\n"
    f"キャラ: {who}\n"
    f"警告: {warning_text}\n"
    f"URL: {url}\n"
    f"日時: {now.strftime('%Y-%m-%d %H:%M:%S')}\n"
    "このタブの巡回はスキップしています。同じ警告が続いても再通知はしません。"
  )
  try:
    func.send_mail(body, mail_info, f"happymail 警告画面 {who}")
    print(f"[happy] 警告画面の通知メールを送信しました: {who}")
    return True
  except Exception as e:
    print(f"[happy] 警告画面の通知メール送信に失敗: {type(e).__name__}: {e}")
    return False


def count_reply_result(result):
  """return_footpoint() の戻り値から タイプ返し＋足跡返し の実績件数を取り出す。

  戻り値は [matching_counted, type_counted, return_cnt, ...] のリストだが、
  途中 return で int が返るパスもあるため防御的に扱う。
  """
  if isinstance(result, (list, tuple)):
    type_counted = result[1] if len(result) > 1 else 0
    return_cnt = result[2] if len(result) > 2 else 0
    return (type_counted or 0) + (return_cnt or 0)
  if isinstance(result, int):
    return result
  return 0


def split_reply_result(result):
  """return_footpoint() の戻り値を (マッチング返し, タイプ返し, 足跡返し) の件数に分ける（進捗報告用）。"""
  if isinstance(result, (list, tuple)):
    vals = [(result[i] if len(result) > i else 0) or 0 for i in range(3)]
    return tuple(v if isinstance(v, int) else 0 for v in vals)
  return (0, 0, 0)


def process_happymail_tabs(driver, wait, happy_chara_by_name, mail_info, roll_cnt, now, happy_daily_counter, happy_report=None):
  """ハッピーメールのタブを巡回して メールチェック → タイプ返し/足跡返し → タイプ付け/足跡付け を行う。

  PCMAX のタブ巡回が終わったあと、同じループ内から呼ばれる。
  タイプ返し・マッチング返し・足跡返しは happymail.return_footpoint() が内包しており、
  タイプ付け・足跡付けは happymail.mutidriver_make_footprints() が担当する。

  happy_daily_counter: キャラごとのタイプ返し＋足跡返しの日次実績 {name: {"date", "count"}}。
                       呼び出し元で保持し、日付が変わると自動的にリセットされる。
  happy_report: 6時間進捗報告の集計 {name: {項目: 件数, "check_date": ...}}。
                呼び出し元で保持し、締めのたびにリセットされる。
  """
  if happy_report is None:
    happy_report = {}
  if not happy_chara_by_name:
    return
  handles = driver.window_handles
  print("<<<<<<<ハッピーメール巡回スタート💌💌💌>>>>>>>>>>>>")
  for idx, handle in enumerate(handles):
    try:
      driver.switch_to.window(handle)
    except Exception as e_switch:
      print(f"⚠️ [happy] タブ {idx+1}/{len(handles)} に切り替えできません: {type(e_switch).__name__}: {e_switch}")
      continue
    if "happymail.co.jp" not in driver.current_url:
      continue
    try:
      top_url = happymail.hm_url(driver, "mbmenu.php")
      # SP 版のトップ（/sp/app/html/mbmenu.php）に居る場合も PC 版へ移すので完全一致で見る
      if driver.current_url.split("?", 1)[0] != top_url:
        driver.get(top_url)
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        happymail.human_sleep(1.0, 2.5)
      # PC 版は幅 1100px 固定。ウィンドウが狭いと送信ボタンや右メニューが
      # 画面外にはみ出すので、足りなければウィンドウを広げる（足りていれば何もしない）
      happymail.ensure_min_window_width(driver)
      ban_flug = happymail.catch_warning_screen(driver)
      if ban_flug:
        print(f"[happy] 警告画面を検知したためスキップ: {ban_flug}")
        # 毎ループ同じ警告が出るので、通知メールは最初の 1 回だけ
        notify_happy_warning_once(handle, idx + 1, len(handles), ban_flug, driver.current_url, mail_info, now)
        continue
      name_ele = driver.find_elements(By.CLASS_NAME, 'ds_user_display_name')
      if not name_ele:
        print("[happy] キャラ名の取得に失敗しました")
        continue
      name = name_ele[0].text
      # 警告画面ではキャラ名が読めないので、分かった時点でタブと紐付けて覚えておく
      _happy_tab_last_name[handle] = name
    except Exception as e:
      print(f"[happy] ❌ タブ判定でエラー: {type(e).__name__}: {e}")
      traceback.print_exc()
      continue
    chara = happy_chara_by_name.get(name)
    if not chara:
      print(f"[happy] キャラデータに {name} が見つかりません（タブをスキップ）")
      continue
    print(f"~~~~~~~~~~~[happy] {name}~~~~~{now.strftime('%m-%d %H:%M:%S')}~~~~~~~~~~")
    stats = happy_report.setdefault(name, dict({k: 0 for k in HAPPY_METRIC_KEYS}, check_date=None))

    login_id = chara["login_id"]
    password = chara["password"]
    return_foot_message = chara["return_foot_message"]
    fst_message = chara["fst_message"]
    post_return_message = chara["post_return_message"]
    second_message = chara["second_message"]
    conditions_message = chara["condition_message"]
    confirmation_mail = chara["confirmation_mail"]
    return_foot_img = chara["chara_image"]
    gmail_address = chara["mail_address"]
    gmail_password = chara["gmail_password"]
    chara_prompt = chara["system_prompt"]
    post_title = chara.get("post_title", "")

    # --- メールチェック ---
    if 6 <= now.hour < 24:
      try:
        print("💌新着メールチェック開始")
        happymail_new = happymail.multidrivers_checkmail(
          name, driver, wait, login_id, password, return_foot_message,
          fst_message, post_return_message, second_message, conditions_message,
          confirmation_mail, return_foot_img, gmail_address, gmail_password,
          HAPPY_RETURN_CHECK_CNT, False, chara_prompt,
          post_title=post_title, stats=stats,
        )
        print("新着メールチェック終了💌")
        if happymail_new:
          title = f"happy新着 {name}"
          text = ""
          img_path = None
          for new_mail in happymail_new:
            text = text + new_mail + ",\n"
            if "警告" in text or "NoImage" in text or "利用" in text:
              if mail_info:
                img_path = f"{name}_ban.png"
                driver.save_screenshot(img_path)
                img_path = func.compress_image(img_path)
                title = "メッセージ"
                text = f"ハッピーメール {name}:{login_id}:{password}:  {text}"
          if mail_info:
            # 通知メールの失敗でメールチェック自体を失敗扱いにしない
            try:
              func.send_mail(text, mail_info, title, img_path)
            except Exception as e_mail:
              print(f"[happy] {name}⚠️ 新着通知メールの送信に失敗（処理は継続）: {type(e_mail).__name__}: {e_mail}")
      except Exception as e:
        print(f"[happy] {name}❌ メールチェックでエラー: {type(e).__name__}: {e}")
        traceback.print_exc()

    # --- タイプ返し / マッチング返し / 足跡返し ---
    # 約20分おき（1ループ=約10分なので HAPPY_REPLY_EVERY_N_ROLL 回に1回）に実行し、
    # タイプ返し＋足跡返しの合計が1日 HAPPY_REPLY_DAILY_LIMIT 件を超えないようにする。
    if 6 <= now.hour < 23:
      today = now.date()
      used = happy_daily_used(happy_daily_counter, name, today)
      remaining = HAPPY_REPLY_DAILY_LIMIT - used
      if roll_cnt % HAPPY_REPLY_EVERY_N_ROLL != 0:
        print(f"[happy] タイプ返し・足跡返しスキップ (roll_cnt={roll_cnt} / {HAPPY_REPLY_EVERY_N_ROLL}回に1回)")
      elif remaining <= 0:
        print(f"[happy] {name} 本日のタイプ返し・足跡返しは上限{HAPPY_REPLY_DAILY_LIMIT}件に達しました (実績{used}件)")
      else:
        # 1ループ上限と本日の残枠の小さい方を今回の合計上限にする
        total_limit = min(HAPPY_REPLY_TOTAL_LIMIT, remaining)
        send_cnt = total_limit
        try:
          print(f"🏃‍♀️[happy] タイプ返し・足跡返し開始 今回上限:{total_limit}件 本日{used}/{HAPPY_REPLY_DAILY_LIMIT}件")
          result = happymail.return_footpoint(
            name, driver, wait, return_foot_message,
            HAPPY_MATCHING_CNT, HAPPY_TYPE_CNT, HAPPY_RETURN_FOOT_CNT,
            return_foot_img, fst_message,
            HAPPY_MATCHING_DAILY_LIMIT, HAPPY_RETURNFOOT_DAILY_LIMIT,
            0, 0, send_cnt,
            total_limit=total_limit,
            age_pattern=happymail.AGE_PATTERN_UNDER_35,
          )
          sent = count_reply_result(result)
          happy_daily_add(happy_daily_counter, name, today, sent)
          matching_n, type_n, foot_n = split_reply_result(result)
          stats["matching_return"] += matching_n
          stats["type_return"] += type_n
          stats["foot_return"] += foot_n
          print(f"[happy] タイプ返し・足跡返し終了 今回{sent}件 / 本日{happy_daily_used(happy_daily_counter, name, today)}件🏃‍♀️")
        except Exception as e:
          print(f"[happy] {name}❌ タイプ返し・足跡返しでエラー: {type(e).__name__}: {e}")
          traceback.print_exc()

    # --- タイプ付け / 足跡付け ---
    # 6〜22時台は毎周、深夜(0〜5時台)はループ3回に1回だけ実行
    do_footprint = (6 <= now.hour < 23) or (0 <= now.hour < 6 and roll_cnt % 3 == 0)
    if do_footprint:
      mf_cnt = random.randint(9, 14)
      type_cnt = random.randint(0, 2)
      try:
        print(f"🐾[happy] 足跡付け{mf_cnt}件 タイプ付け{type_cnt}件開始🐾")
        happymail.mutidriver_make_footprints(
          name, login_id, password, driver, wait, mf_cnt, type_cnt,
        )
        print("[happy] 足跡付け・タイプ付け終了🐾")
      except Exception as e:
        print(f"[happy] {name}❌ 足跡付け・タイプ付けでエラー: {type(e).__name__}: {e}")
        traceback.print_exc()

    happymail.human_sleep(1.5, 4.0)
  print("💌💌💌<<<<<<<ハッピーメール巡回終了>>>>>>>>💌💌💌")


def main_syori():
  PORT = parse_port()
  user_data = func.get_user_data()
  user_mail_info = [
    user_data['user'][0]['user_email'],
    user_data['user'][0]['gmail_account'],
    user_data['user'][0]['gmail_account_password'],
    ]
  # 予備の通知アカウント（settings.py の spare_mail_infos。未設定なら本人アカウントだけで送る）
  spare_mail_infos = func.spare_mail_infos()
  
  pcmax_datas = user_data["pcmax"]
  happymail_datas = user_data.get("happymail", []) or []
  # ハッピーメールのキャラ名 → キャラデータ の高速ルックアップ
  happy_chara_by_name = {h["name"]: h for h in happymail_datas}
  options = Options()

  if PORT is not None:
      options.add_experimental_option("debuggerAddress", f"127.0.0.1:{PORT}")
  else:
      print("[INFO] No remote-debugging port provided. Launching Chrome normally.")
  # --- cdc_ パッチ: 接続に使う chromedriver から自動化痕跡(cdc_)を除去 ---
  # Chrome が更新されて新ドライバが来ても、debug_drivers 起動のたびに再パッチされる。
  # bat を経由せず直接 python 実行した場合の保険も兼ねる。
  try:
    import patch_chromedriver_cdc
    n = patch_chromedriver_cdc.patch_all(quiet=True)
    if n:
      print(f"[cdc_パッチ] {n}個の chromedriver をパッチしました")
  except Exception as e:
    print(f"[cdc_パッチ] スキップ（{type(e).__name__}: {e}）")
  driver = make_driver(options, port=PORT)
  driver.set_page_load_timeout(PAGE_LOAD_TIMEOUT)
  # --- 接続後 stealth: 自動化痕跡を JS で上書き（新規ドキュメント読込前に注入）---
  # UA に自動追従: iPhone UA のときだけ platform/touch/vendor を iPhone 相当にし、
  # それ以外(Windows等)では OS 由来の値をそのまま保つ（UAとの矛盾を作らない）。
  _stealth_js = r'''
    (function() {
      const ua = navigator.userAgent || "";
      const isIphone = /iPhone|iPad|iPod/i.test(ua);

      // --- UA に依存しない共通の痕跡除去 ---
      // navigator.webdriver を消す（最重要）
      try { Object.defineProperty(navigator, 'webdriver', {get: () => undefined}); } catch(e){}
      // window.chrome を最低限それらしく（iPhone Safari には無いので iPhone時は付けない）
      try {
        if (!isIphone && !window.chrome) { window.chrome = {runtime: {}}; }
      } catch(e){}
      // languages（日本語環境の自然な並び）
      try { Object.defineProperty(navigator, 'languages', {get: () => ['ja-JP','ja','en-US','en']}); } catch(e){}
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

      if (isIphone) {
        // --- iPhone UA のときだけ iPhone 相当の値に偽装（UAと整合させる）---
        try { Object.defineProperty(navigator, 'platform', {get: () => 'iPhone'}); } catch(e){}
        try { Object.defineProperty(navigator, 'vendor', {get: () => 'Apple Computer, Inc.'}); } catch(e){}
        try { Object.defineProperty(navigator, 'maxTouchPoints', {get: () => 5}); } catch(e){}
        // iPhone Safari は plugins が空
        try { Object.defineProperty(navigator, 'plugins', {get: () => []}); } catch(e){}
        try { Object.defineProperty(navigator, 'mimeTypes', {get: () => []}); } catch(e){}
        // WebGL レンダラを Apple GPU に偽装（Mac の GPU 名が漏れるのを防ぐ）
        try {
          const getParam = WebGLRenderingContext.prototype.getParameter;
          WebGLRenderingContext.prototype.getParameter = function(p) {
            // UNMASKED_VENDOR_WEBGL=37445, UNMASKED_RENDERER_WEBGL=37446
            if (p === 37445) return 'Apple Inc.';
            if (p === 37446) return 'Apple GPU';
            return getParam.apply(this, arguments);
          };
          if (window.WebGL2RenderingContext) {
            const getParam2 = WebGL2RenderingContext.prototype.getParameter;
            WebGL2RenderingContext.prototype.getParameter = function(p) {
              if (p === 37445) return 'Apple Inc.';
              if (p === 37446) return 'Apple GPU';
              return getParam2.apply(this, arguments);
            };
          }
        } catch(e){}
      } else {
        // --- 非iPhone(Windows等): plugins が空だと不自然なので実物っぽいダミーを入れる ---
        try {
          if (navigator.plugins.length === 0) {
            Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
          }
        } catch(e){}
      }
    })();
  '''
  try:
    driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {'source': _stealth_js})
  except Exception as e:
    print(f"[stealth] JS注入スキップ（{type(e).__name__}: {e}）")
  # navigator.platform は read-only で JS 上書きが効かない環境があるため、
  # UA が iPhone のときだけ CDP レベルで platform=iPhone を確実に設定する。
  try:
    _real_ua = driver.execute_script("return navigator.userAgent;") or ""
    if any(k in _real_ua for k in ("iPhone", "iPad", "iPod")):
      driver.execute_cdp_cmd('Emulation.setUserAgentOverride', {
        'userAgent': _real_ua,
        'platform': 'iPhone',
      })
      print("[stealth] iPhone UA 検出 → platform=iPhone を CDP で設定")
  except Exception as e:
    print(f"[stealth] platform 設定スキップ（{type(e).__name__}: {e}）")
  # ハッピーメール側の stealth（navigator.webdriver 除去など）も適用
  try:
    happymail.stealth_setup(driver)
  except Exception as e:
    print(f"[stealth/happymail] スキップ（{type(e).__name__}: {e}）")
  wait = WebDriverWait(driver, 10)
  report_dict = {}
  one_hour_report_dict = {}
  send_flug = False
  roll_cnt = 1
  start_time = datetime.now()
  active_chara_list = []
  last_post_slot = {}  # キャラごとの最終投稿スロット {name: (date, slot_idx)}
  # ハッピーメールのタイプ返し＋足跡返しの日次カウンタ {name: {"date": date, "count": int}}
  happy_daily_counter = {}
  # 6時間進捗報告を全ポート分まとめて1通で送るための集計（widget/progress_report.py）
  progress = progress_report.ProgressAggregator("pcmax", PORT, "PCMAX 6時間の進捗報告")
  # ハッピーメール版の進捗報告（PCMAX と同じ仕組み・同じ締め時刻で別メールにする）
  happy_progress = progress_report.ProgressAggregator(
    "happymail", PORT, "ハッピーメール 6時間の進捗報告",
    metrics=func.PROGRESS_METRICS_HAPPYMAIL,
  )
  happy_report_dict = {}
  happy_send_flug = False
  happy_start_time = datetime.now()

  while True:
    mail_info = func.pick_mail_info([user_mail_info, *spare_mail_infos])
    start_loop_time = time.time()
    now = datetime.now()
    try:
      handles = driver.window_handles
    except Exception as e:
      # Chrome が一時的に応答しないときは、この回の PCMAX 巡回を飛ばして待機に回る
      print(f"⚠️ タブ一覧を取得できません（この回の PCMAX 巡回は飛ばします）: {type(e).__name__}: {e}")
      handles = []
    print(f"タブ数:{len(handles)}")
    print("<<<<<<<ループスタート🏃‍♀️🏃‍♀️🏃‍♀️🏃‍♀️🏃‍♀️>>>>>>>>>>>>>>>>>>>>>>>>>")
    for idx, handle in enumerate(handles):
      # タブが途中で閉じられて handle が無効になっていたらスキップ
      try:
        driver.switch_to.window(handle)
        tab_url = driver.current_url
      except Exception as e_switch:
        print(f"⚠️ タブ {idx+1}/{len(handles)} に切り替えできません（閉じられた可能性）: {type(e_switch).__name__}: {e_switch}")
        continue
      if "pcmax" not in tab_url and "linkleweb" not in tab_url:
        continue
      # ここで例外が出るとループの外まで抜けてドライバー全体が止まるので、
      # このタブだけ飛ばして次へ進む
      try:
        login_flug = pcmax_2.catch_warning_pop("", driver)
        if login_flug and "制限" in login_flug:
          print("制限がかかっているため、スキップを行います")
          continue
        if not "/pcm/index.php" in driver.current_url:
          if "linkleweb" in driver.current_url:
            top_url = "https://linkleweb.jp/mobile/index.php"
          else:
            top_url = "https://pcmax.jp/mobile/index.php"
          if not goto(driver, wait, top_url):
            continue
          time.sleep(1.5)
      except Exception as e:
        print(f"⚠️ タブ {idx+1}/{len(handles)} の準備でエラー（このタブは飛ばします）: {type(e).__name__}: {e}")
        continue
      try:
        pcmax_2.catch_warning_pop("", driver)
        name_on_pcmax = driver.find_elements(By.CLASS_NAME, 'mydata_name')   
        if name_on_pcmax:
          name = name_on_pcmax[0].text
          # if "ひろみ" != name:
          #   continue
        login_retry_cnt = 0
        while not len(name_on_pcmax):
          # 再ログイン処理
          pcmax_2.catch_warning_pop("", driver)
          main_photo = driver.find_elements(By.CLASS_NAME, 'main_photo')
          if len(main_photo):
            login_form = driver.find_elements(By.CLASS_NAME, 'login-sub')   
            if len(login_form):
              login = login_form[0].find_elements(By.TAG_NAME, 'a')
              login[0].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')          
          else:
            print("メイン写真が見つかりません")
            print(driver.current_url)
            if "linkleweb" in driver.current_url:
              print("linklewebのログイン実装に移動")
              driver.find_elements(By.CLASS_NAME, 'login')[0].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              pcmax_2.catch_warning_pop("", driver)
              time.sleep(140)
            # スクショ
            # driver.save_screenshot("screenshot.png")
          time.sleep(8.5)
          login_button = driver.find_element(By.NAME, "login")
          login_button.click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1.5)
          login_flug = pcmax_2.catch_warning_pop("", driver)
          if login_flug and "制限" in login_flug:
            print("制限がかかっているため、スキップを行います")
            continue    
          name_on_pcmax = driver.find_elements(By.CLASS_NAME, 'mydata_name')
          re_login_cnt = 0
          
          while not len(name_on_pcmax):
            login_form = driver.find_elements(By.CLASS_NAME, 'login-sub')   
            if len(login_form):
              if login_form[0].is_displayed():
                login = login_form[0].find_elements(By.TAG_NAME, 'a')
                login[0].click()
                time.sleep(5)
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')   
            driver.refresh()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(150)
            login_button = driver.find_element(By.NAME, "login")
            login_button.click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1.5)
            pcmax_2.catch_warning_pop("", driver)
            name_on_pcmax = driver.find_elements(By.CLASS_NAME, 'mydata_name')
            re_login_cnt += 1
            if re_login_cnt > 2:
              print("再ログイン失敗")
              break   
          name_on_pcmax = driver.find_elements(By.CLASS_NAME, 'mydata_name')
          # if len(name_on_pcmax):
          #   func.send_error(name_on_pcmax[0].text, f"リンクルチェックメール、足跡がえしの処理中に再ログインしました")   
          # else:
          #   func.send_error("", f"リンクルチェックメール、足跡がえしの処理中に再ログインしました")
        name_on_pcmax = name_on_pcmax[0].text
        now = datetime.now()
        print(f"~~~~~~~~~~~{idx+1}キャラ目:{name_on_pcmax}~~~~~{now.strftime('%m-%d %H:%M:%S')}~~~~~~~~~~")  
      except Exception as e:
        print(f"~~~~~❌ ログインの操作でエラー: {e}")
        traceback.print_exc()
        # 立て直しの移動でも例外を出さない（ここで落ちるとドライバー全体が止まる）
        try:
          cur_url = driver.current_url
        except Exception:
          cur_url = ""
        if "pcmax" in cur_url:
          goto(driver, wait, "https://pcmax.jp/pcm/index.php")
        elif "linkleweb" in cur_url:
          goto(driver, wait, "https://linkleweb.jp/pcm/index.php")
        time.sleep(1.5)
        continue
      # メイン処理
      for idex, i in enumerate(pcmax_datas):
        login_id = ""   
        if name_on_pcmax == i['name']:
          if name_on_pcmax not in active_chara_list:
            active_chara_list.append(name_on_pcmax)
          if name_on_pcmax not in report_dict:
            report_dict[name_on_pcmax] = {"fst":0,"rf":0, "check_first":0, "check_second":0, "gmail_condition":0, "check_more":0, "check_date": None}
          if name_on_pcmax not in one_hour_report_dict:
            one_hour_report_dict[name_on_pcmax] = {"fst":0,"rf":0, "check_first":0, "check_second":0, "gmail_condition":0, "check_more":0, "check_date": None}
          # このポートが稼働中で、次の締めで報告を出す予定かを他のポートに知らせる
          progress.heartbeat(now, armed=send_flug)
          name = i["name"]
          login_id = i["login_id"]
          login_pass = i["password"]
          # print(f"{login_id}   {login_pass}")
          gmail_address = i["mail_address"]
          gmail_password= i["gmail_password"]
          fst_message = i["fst_mail"]
          second_message = i["second_message"]
          condition_message = i["condition_message"]
          confirmation_mail = i["confirmation_mail"]
          mail_img = i["mail_img"]
          return_foot_message = i["return_foot_message"]
          two_messages_flug = i["two_message_flug"]
          fst_flug = i["fst_flug"]
          chara_prompt = i["system_prompt"]
          post_title = i.get("post_title", "")
          post_content = i.get("post_content", "")
          if two_messages_flug:
            print(f"******{name}は2通メール送信対象キャラです******")
          # メールチェックが例外で落ちたり時間帯で実行されなかった場合でも
          # 後段の rf メール送信に渡せるよう、必ず定義しておく
          # （未定義だと UnboundLocalError で rf 送信ごと落ちる）
          unread_user = []
          # if roll_cnt % 2 == 0:
          #   send_cnt = 3
          # else:
          #   send_cnt = 2  
          # print(777)
          # print(PORT)
          # print(PORT == "9223")
          # if PORT == 9223:
          #   print("変更前:", func.get_current_ip())
          #   func.change_tor_ip()
          #   time.sleep(6)
          #   print("変更後:", func.get_current_ip())
          if 6 <= now.hour < 24:  
            try:
              top_image_flug = pcmax_2.check_top_image(name,driver)
              if top_image_flug:
                func.send_mail(
                  f"pcmax {name}のTOP画像が更新されました。\nNOIMAGE\n{now.strftime('%Y-%m-%d %H:%M:%S')}",
                  mail_info,
                  f"PCMAX トップ画像の更新 ",
                )
            except Exception as e:
              print(f"{name}❌ トップ画像のチェック  の操作でエラー: {e}")
              traceback.print_exc()
            try:
              print("✅新着メールチェック開始")
              unread_user, check_first, check_second, gmail_condition, check_more, check_date = pcmax_2.check_mail(name, driver, login_id, login_pass, gmail_address, gmail_password, fst_message, return_foot_message, mail_img, second_message, condition_message, confirmation_mail, mail_info, chara_prompt)
              print("新着メールチェック終了✅")
              report_dict[name]["check_first"] = report_dict[name]["check_first"] + check_first
              report_dict[name]["check_second"] = report_dict[name]["check_second"] + check_second
              report_dict[name]["gmail_condition"] = report_dict[name]["gmail_condition"] + gmail_condition
              report_dict[name]["check_more"] = report_dict[name]["check_more"] + check_more
              if check_date:
                report_dict[name]["check_date"] = check_date
                one_hour_report_dict[name]["check_date"] = check_date
              one_hour_report_dict[name]["check_first"] = one_hour_report_dict[name]["check_first"] + check_first
              one_hour_report_dict[name]["check_second"] = one_hour_report_dict[name]["check_second"] + check_second
              one_hour_report_dict[name]["gmail_condition"] = one_hour_report_dict[name]["gmail_condition"] + gmail_condition
              one_hour_report_dict[name]["check_more"] = one_hour_report_dict[name]["check_more"] + check_more
            except Exception as e:
              print(f"{name}❌ メールチェック  の操作でエラー: {e}")
              traceback.print_exc()  
          
          if name == "777":
            iikamo_cnt = 3
            footprint_count = 14
            returnfoot_cnt = 2
          else:
            iikamo_cnt = random.randint(0,1)
            footprint_count = random.randint(7,11)
            returnfoot_cnt = 1
          if fst_flug:
            if 6 <= now.hour < 24:  
              # roll_cntが0の時
              if roll_cnt % 2 == 0:
                send_cnt = 3
              else:
                send_cnt = 2
              try:
                print(f"✅fstメール送信開始 送信数:{send_cnt}")
                fm_cnt = pcmax_2.set_fst_mail(name, driver, fst_message, send_cnt, mail_img, iikamo_cnt, two_messages_flug, mail_info)
                print(f"✅fstメール送信終了　トータルカウント{report_dict[name]['fst'] + fm_cnt}")
                report_dict[name]["fst"] = report_dict[name]["fst"] + fm_cnt
                one_hour_report_dict[name]["fst"] = one_hour_report_dict[name]["fst"] + fm_cnt
              except Exception as e:
                print(f"{name}❌ fstメール送信  の操作でエラー: {e}")
                traceback.print_exc()  
              if roll_cnt % 6 == 0:   
                print(f"🏃‍♀️rfメール送信開始 送信数:{returnfoot_cnt}") 
                try:
                  rf_cnt = pcmax_2.return_footmessage(name, driver, return_foot_message, returnfoot_cnt, mail_img, unread_user, two_messages_flug, mail_info=mail_info, use_ai_intro=i.get("rf_ai_intro_flug", True))
                  report_dict[name]["rf"] = report_dict[name]["rf"] + rf_cnt
                  one_hour_report_dict[name]["rf"] = one_hour_report_dict[name]["rf"] + rf_cnt
                  print(f"rfメール送信終了　送信数{rf_cnt}🏃‍♀️")
                except Exception as e:
                  print(f"rfメール送信終了　送信数{rf_cnt}🏃‍♀️")
                  print(driver.current_url)
                  print(f"{name}❌ rfメール送信失敗: {type(e).__name__} → {str(e)}")
                  print(traceback.format_exc())
          else:
            if 6 <= now.hour < 23:  
              print(f"🏃‍♀️rfメール送信開始 送信上限:{returnfoot_cnt}") 
              rf_cnt = 0
              try:
                rf_cnt = pcmax_2.return_footmessage(name, driver, return_foot_message, returnfoot_cnt, mail_img, unread_user, two_messages_flug, mail_info=mail_info, use_ai_intro=i.get("rf_ai_intro_flug", True))
                report_dict[name]["rf"] = report_dict[name]["rf"] + rf_cnt
                one_hour_report_dict[name]["rf"] = one_hour_report_dict[name]["rf"] + rf_cnt
                print(f"rfメール送信終了　送信数{rf_cnt}🏃‍♀️")
              except Exception as e:
                print(f"rfメール送信終了　送信数{rf_cnt}🏃‍♀️")
                print(driver.current_url)
                print(f"{name}❌ rfメール送信失敗: {type(e).__name__} → {str(e)}")
                print(traceback.format_exc())
              try:
                # if random.random() < 0.2:
                  print(f"🐾🐾🐾🐾足跡付け開始(make_footprint) {footprint_count}件 いいかも{iikamo_cnt}件🐾🐾🐾🐾")
                  pcmax_2.make_footprint(name, driver, footprint_count, iikamo_cnt)
                  # pcmax_2.make_footprint_shinjin(name, driver, footprint_count=5, iikamo_count=iikamo_cnt)
                # else:
                #   print(f"🐾🐾🐾🐾足跡付け開始(make_footprint_imahima) {footprint_count}件 いいかも{iikamo_cnt}件🐾🐾🐾🐾")
                #   pcmax_2.make_footprint_imahima(name, driver, footprint_count, iikamo_cnt)
              except Exception as e:
                print(f"{name}❌ 足跡付け  の操作でエラー: {e}")
                traceback.print_exc()
          # 0:00〜5:59 はループ3回に1回だけ足跡付けを実行（深夜帯ガス抜き）
          if 0 <= now.hour < 6 and roll_cnt % 3 == 0:
            try:
              print(f"🌙🐾深夜帯足跡付け開始(make_footprint) roll_cnt={roll_cnt} {footprint_count}件 いいかも{iikamo_cnt}件🐾🌙")
              pcmax_2.make_footprint(name, driver, footprint_count, iikamo_cnt)
            except Exception as e:
              print(f"{name}❌ 深夜帯足跡付け の操作でエラー: {e}")
              traceback.print_exc()
          # # 掲示板投稿（6:30, 9:00, 17:00, 20:00 の各スロットで1回ずつ）
          # if not (post_title and post_content):
          #   print(f"{name} 掲示板投稿スキップ: postデータ空 title={bool(post_title)} content={bool(post_content)}")
          # else:
          #   active_slot = None
          #   for _si, (_sh, _sm) in enumerate(POST_SLOTS):
          #     _st = now.replace(hour=_sh, minute=_sm, second=0, microsecond=0)
          #     if now >= _st:
          #       active_slot = _si
          #   slot_key = (now.date(), active_slot) if active_slot is not None else None
          #   if slot_key is None:
          #     print(f"{name} 掲示板投稿スキップ: 有効スロット未到達 (now={now.strftime('%H:%M')})")
          #   elif last_post_slot.get(name) == slot_key:
          #     _sh, _sm = POST_SLOTS[active_slot]
          #     print(f"{name} 掲示板投稿スキップ: 同一スロット投稿済み slot={_sh:02d}:{_sm:02d}")
          #   else:
          #     try:
          #       _sh, _sm = POST_SLOTS[active_slot]
          #       print(f"📝掲示板投稿開始 slot={_sh:02d}:{_sm:02d}")
          #       pcmax_2.re_post(driver, wait, post_title, post_content)
          #       last_post_slot[name] = slot_key
          #       print(f"掲示板投稿完了📝")
          #     except Exception as e:
          #       print(f"{name}❌ 掲示板投稿エラー: {e}")
          #       traceback.print_exc()
          #   if "pcmax" in driver.current_url:
          #     driver.get("https://pcmax.jp/pcm/index.php")
          #   elif "linkleweb" in driver.current_url:
          #     driver.get("https://linkleweb.jp/pcm/index.php")
          #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          #   time.sleep(1.5)
          if now.hour in REPORT_HOURS:
            if send_flug:
              try:
                # 自分の分を共有フォルダに出し、全ポート分が揃ったら1通にまとめて送る
                progress.close_period(report_dict, start_time, now, mail_info)
                send_flug = False
                report_dict = reset_metrics_keep_check_date(report_dict)
                start_time = datetime.now()
              except Exception as e:
                print(f"{name}❌ 6時間の進捗報告  の操作でエラー: {e}")
                traceback.print_exc()   
                print('~~~~~~~~~')
                print(mail_info)
          else:
            send_flug = True

    # 他のポートの報告が揃っていれば、まとめた進捗報告を送る
    progress.flush(mail_info)

    # --- ハッピーメール巡回（PCMAXのタブ巡回が終わってから）---
    try:
      process_happymail_tabs(driver, wait, happy_chara_by_name, mail_info, roll_cnt, datetime.now(), happy_daily_counter, happy_report_dict)
    except Exception as e:
      print(f"❌ ハッピーメール巡回でエラー: {type(e).__name__}: {e}")
      traceback.print_exc()

    # --- ハッピーメールの進捗報告 ---
    # ハッピーメールのタブが1つも無いポートは報告に加わらない（他ポートを待たせない）
    if happy_report_dict:
      happy_now = datetime.now()
      happy_progress.heartbeat(happy_now, armed=happy_send_flug)
      if happy_now.hour in REPORT_HOURS:
        if happy_send_flug:
          try:
            happy_progress.close_period(happy_report_dict, happy_start_time, happy_now, mail_info)
            happy_send_flug = False
            happy_report_dict = reset_metrics_keep_check_date(happy_report_dict, HAPPY_METRIC_KEYS)
            happy_start_time = datetime.now()
          except Exception as e:
            print(f"❌ ハッピーメール 6時間の進捗報告 でエラー: {type(e).__name__}: {e}")
            traceback.print_exc()
      else:
        happy_send_flug = True
    happy_progress.flush(mail_info)

    # 1ループの長さを毎回 590〜610 秒でばらつかせる（ぴったり600秒周期だと機械的に見えるため）
    loop_target_sec = random.uniform(590, 610)
    elapsed_time = time.time() - start_loop_time  # 経過時間を計算する
    print(f"今回のループ時間: {loop_target_sec:.1f}秒")
    wait_cnt = 0
    while elapsed_time < loop_target_sec:
      # 最後の待ちは残り時間だけ眠る（10秒刻みだと目標を最大10秒超えてしまう）
      time.sleep(min(10, loop_target_sec - elapsed_time))
      elapsed_time = time.time() - start_loop_time  # 経過時間を計算する
      if wait_cnt % 6 == 0:
        print(f"待機中~~ {elapsed_time} ")
        # 待機中も1分おきに、揃った進捗報告がないか確認する
        progress.flush(mail_info)
        happy_progress.flush(mail_info)
      wait_cnt += 1
    print("🎉🎉🎉<<<<<<<<<<<<<ループ終了>>>>>>>>>>>>>>>>>>>>>🎉🎉🎉")
    elapsed_time = time.time() - start_loop_time  # 経過時間を計算する   
    minutes, seconds = divmod(int(elapsed_time), 60)
    print(f"🏁🏁🏁タイム: {minutes}分{seconds}秒　🏁🏁🏁") 
    
    #カウント 
    roll_cnt += 1
    # if roll_cnt % 12 == 0:
    #   now = datetime.now()
    #   if 6 <= now.hour < 23:
    #     print(f"🔄 {roll_cnt}回目のループ完了 {now.strftime('%Y-%m-%d %H:%M:%S')}")
    #     try:
    #       body = func.format_progress_mail(one_hour_report_dict, now)
    #       func.send_mail(
    #           body,
    #           mail_info,
    #           f"PCMAX 2時間の進捗報告",
    #       )
    #       send_flug = False
    #       one_hour_report_dict = reset_metrics_keep_check_date(one_hour_report_dict)
    #     except Exception as e:
    #       print(f"{name}❌ 2時間のfstmailの報告  の操作でエラー: {e}")
    #       traceback.print_exc()   
    #       print('~~~~~~~~~')
    #       print(mail_info)

if __name__ == "__main__":
  try:
    # ===== あなたのメイン処理 =====
    main_syori()

  except KeyboardInterrupt:
    print("\n🛑 手動終了 (Ctrl + C) により処理を中断しました。安全に終了します。")
    
  except Exception as e:
    print(f"\n❌ 予期せぬエラーが発生しました: {e}")
    traceback.print_exc()
       