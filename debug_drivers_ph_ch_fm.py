from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
import time
import json
from widget import func, pcmax_2, happymail, progress_report, ban_risk
import settings
import random
import os
from email.utils import formatdate
from email.mime.text import MIMEText
import time
import smtplib
import traceback
from selenium.webdriver.support.ui import WebDriverWait
from datetime import datetime, timedelta
import sys
import argparse
import re
from urllib.parse import urlparse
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


# --- タブ単位の stealth 再登録 ------------------------------------------
# Page.addScriptToEvaluateOnNewDocument はターゲット（タブ）ごとに登録される一方、
# chromedriver の cdc_ 注入は全ターゲットに効く（9222 で実測）。後から開かれた
# タブには我们的 JS が無いので、handle ごとに初 encounter で一度だけ登録する。
_stealth_targets = set()


def ensure_target_stealth(driver):
    """現在タブの stealth を（未登録なら）登録する。タブ切替のたびに呼ぶ。"""
    try:
        h = driver.current_window_handle
    except Exception:
        return
    if h in _stealth_targets:
        return
    try:
        happymail.stealth_setup(driver)
        _stealth_targets.add(h)
    except Exception as e:
        print(f"[stealth] タブ登録失敗（次回再試行）: {type(e).__name__}: {e}")

# --- ハッピーメール巡回の設定 ---
# トップの URL は UA に合わせて happymail.hm_url(driver, "mbmenu.php") で作る。
# PC の UA なら PC 版 (/app/html/)、iPhone 等の UA ならスマホ版 (/sp/app/html/)。
HAPPY_RETURN_CHECK_CNT = 10      # 新着メール確認のループ上限
HAPPY_TYPE_CNT = 2               # タイプ返しの1回あたり件数（1日の上限はなし。本人の指示 2026-12-18）
HAPPY_MATCHING_CNT = 2           # マッチング返しの1回あたり上限（実際は HAPPY_MF_ROLL_LIMIT で1件に絞られる）
HAPPY_RETURN_FOOT_CNT = 2        # 足跡返しの1回あたり上限（同上）
# --- マッチング返し＋足跡返しの送信ルール（キャラごと。タイプ返しは数えない。本人の指示 2026-12-21）---
#   ・送ってよいのは 6:00〜9:00 と 19:00〜22:00 の時間帯だけ。各時間帯2件まで、1日合計4件まで
#   ・1件送ったら、次の1件まで最低2時間あける（なので1回の返信系で送るのは1件まで）
# 時間帯の終わりは含まない（9:00 ちょうど以降・22:00 ちょうど以降は送らない）。
# 返信系は約20分おきなので、時間帯の最初の1時間で1件目を送れないと2件目は2時間あけられず、
# その時間帯は1件で終わる（残りを次の時間帯へ繰り越すことはしない）。
# 時間帯の外・枠を使い切った後・2時間たっていない間も、タイプ返しは今までどおり行う。
# プロセスを再起動しても「2時間あける」「1日4件」が崩れないよう、送った時刻は
# キャラ名ごとのファイル（HAPPY_MF_LOG_DIR）に残して、そこから判定する。
HAPPY_MF_WINDOWS = ((6, 9), (19, 22))  # (開始時, 終了時)。終了時は含まない
HAPPY_MF_WINDOW_LIMIT = 2              # 1つの時間帯で送ってよい件数
HAPPY_MF_DAILY_LIMIT = 4               # 1日の合計上限
HAPPY_MF_MIN_GAP_SEC = 2 * 3600        # 1件送ってから次の1件までの最低間隔
HAPPY_MF_ROLL_LIMIT = 1                # 1回の返信系で送る上限
# 毎日ぴったり 6:00 / 19:00 に1件目が出ないよう、時間帯の開始をキャラ・日・時間帯ごとに
# 0〜この分数だけ遅らせる。大きくすると2件目が時間帯に収まりにくくなるので控えめにする。
HAPPY_MF_START_JITTER_MIN = 15
HAPPY_MF_LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "happy_mf_log")
# タイプ返し・足跡返しの実行間隔。1ループ=約10分なので 2 で約20分おき。
HAPPY_REPLY_EVERY_N_ROLL = 2
# 足跡付けの1日予算（キャラごと）。従来は毎ループ9〜14件で1日最大1000件超に
# なり、LADX の行動ログで「10分ごとに11人開いて即戻る」パターンがそのまま残って
# いた（BAN 主犯の最有力）。予算÷残りループで回す。
HAPPY_FOOT_DAILY_BUDGET = 60
# BANリスクスコア [メール] の分母: 1日にやり取りしたユーザー数の目安（キャラごと）。
# やり取り = こちらの送信に相手が一度でも返信したスレッド。この人数に達すると [メール] が満点(30pt)。
# 表示・スコア用で、返信を止める上限ではない。
HAPPY_EXCHANGE_DAILY_LIMIT = 50

# --- PCMAX 足跡返しの1日上限（キャラごと。起動時の2つ目の引数。本人の指示 2026-12-27）---
#   0（省略時）: 上限なし。従来どおり（fst送信キャラは 6〜24時にループ6回に1回、
#               それ以外のキャラは 6〜23時に毎ループ）
#   N（1以上）: 1日N件まで。送るのは PCMAX_RF_WINDOWS の時間帯だけで、N を2つの時間帯に
#               半分ずつ割り当てる（24 なら 6〜12時 12件・18〜23時 12件）
#   例: python debug_drivers_ph_ch_fm.py 9223 24
# 時間帯の終わりは含まない（12:00 ちょうど以降・23:00 ちょうど以降は送らない）。
# 時間帯の外でも、メールチェック・fst送信・足跡付けは今までどおり行う。
# プロセスを再起動しても1日の件数が崩れないよう、送った時刻はキャラ名ごとの
# ファイル（PCMAX_RF_LOG_DIR）に残して、そこから判定する。
PCMAX_RF_WINDOWS = ((6, 12), (18, 23))  # (開始時, 終了時)。終了時は含まない
PCMAX_RF_LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "pcmax_rf_log")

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

def parse_cli():
    """起動引数を (ポート番号, PCMAX 足跡返しの1日上限) で返す。上限 0 は上限なし。"""
    p = argparse.ArgumentParser()
    p.add_argument("port", nargs="?", type=int, help="remote debugging port")
    p.add_argument("rf_limit", nargs="?", type=int, default=0,
                   help="PCMAX 足跡返しの1日上限（キャラごと）。0 は上限なし（既定）")
    args = p.parse_args()
    if args.rf_limit < 0:
        p.error("rf_limit は 0 以上で指定してください")
    port = args.port if args.port is not None else getattr(settings, "pcmax_ch_port", None)
    return port, args.rf_limit

def happy_daily_used(daily_counter, name, today):
  """日次カウンタ daily_counter のキャラ name の本日分の件数を返す。日付が変わっていたらリセットする。"""
  rec = daily_counter.get(name)
  if rec is None or rec["date"] != today:
    rec = {"date": today, "count": 0}
    daily_counter[name] = rec
  return rec["count"]


def happy_daily_add(daily_counter, name, today, n):
  """キャラ name の本日分の送信数に n 件を加算する。"""
  happy_daily_used(daily_counter, name, today)  # 日付リセットを先に通す
  daily_counter[name]["count"] += n


# --- 送信記録（キャラ名ごとのファイル）---
# ハッピーメールのマッチング返し＋足跡返し（HAPPY_MF_LOG_DIR）と
# PCMAX の足跡返し（PCMAX_RF_LOG_DIR）で共通に使う。
def _send_log_path(log_dir, name):
  safe = re.sub(r'[\\/:*?"<>|\s]', "_", name or "").strip("._") or "_unknown"
  return os.path.join(log_dir, f"{safe}.json")


def load_send_log(log_dir, name, label):
  """キャラ name が送った時刻（epoch秒）のリストを古い順で返す。label はログ表示用。

  判定に要るのは今日の件数と直前の送信時刻だけなので、2日より前の記録は捨てる。
  """
  try:
    with open(_send_log_path(log_dir, name), encoding="utf-8") as f:
      data = json.load(f)
  except FileNotFoundError:
    return []
  except Exception as e:
    print(f"{name}: {label}の送信記録を読めないので空として扱います: {type(e).__name__}: {e}")
    return []
  sends = data.get("sends") if isinstance(data, dict) else None
  cutoff = time.time() - 2 * 86400
  return sorted(t for t in (sends or []) if isinstance(t, (int, float)) and t >= cutoff)


def record_send_log(log_dir, name, n, label, ts=None):
  """キャラ name が n 件送ったことを記録する（n<=0 なら何もしない）。"""
  if n <= 0:
    return
  sends = load_send_log(log_dir, name, label) + [ts if ts is not None else time.time()] * n
  try:
    os.makedirs(log_dir, exist_ok=True)
    path = _send_log_path(log_dir, name)
    tmp = f"{path}.tmp"  # 途中で落ちても壊れないよう、一時ファイルに書いてから置き換える
    with open(tmp, "w", encoding="utf-8") as f:
      json.dump({"sends": sends}, f)
    os.replace(tmp, path)
  except Exception as e:
    print(f"{name}: {label}の送信記録を書けませんでした: {type(e).__name__}: {e}")


def load_mf_sends(name):
  """ハッピーメールのキャラ name がマッチング返し・足跡返しを送った時刻のリスト。"""
  return load_send_log(HAPPY_MF_LOG_DIR, name, "[happy] マッチング返し・足跡返し")


def record_mf_sends(name, n, ts=None):
  """ハッピーメールのキャラ name がマッチング返し・足跡返しを n 件送ったことを記録する。"""
  record_send_log(HAPPY_MF_LOG_DIR, name, n, "[happy] マッチング返し・足跡返し", ts)


def pcmax_rf_window_limits(daily_limit):
  """1日の上限を PCMAX_RF_WINDOWS の2つの時間帯に分ける（24 → (12, 12)、奇数は前の時間帯を1件多く）。"""
  first = (daily_limit + 1) // 2
  return (first, daily_limit - first)


def pcmax_rf_describe(daily_limit):
  """足跡返しの上限設定を表示用の文にする。"""
  if daily_limit <= 0:
    return "上限なし"
  parts = [f"{a}〜{b}時 {lim}件"
           for (a, b), lim in zip(PCMAX_RF_WINDOWS, pcmax_rf_window_limits(daily_limit))]
  return f"1日{daily_limit}件（" + "・".join(parts) + "）"


def pcmax_rf_allowance(now, sends, daily_limit, want):
  """今回の PCMAX 足跡返しで送ってよい件数と、その理由を返す。

  sends: これまでに送った時刻（epoch秒）のリスト。daily_limit: 0 なら上限なし。
  want: 上限がなければ送る件数（従来の returnfoot_cnt）。
  """
  if daily_limit <= 0:
    return want, "上限なし"
  today_times = [t for t in (datetime.fromtimestamp(s) for s in sends) if t.date() == now.date()]
  if len(today_times) >= daily_limit:
    return 0, f"本日の上限{daily_limit}件に達しています"
  for (h_start, h_end), w_limit in zip(PCMAX_RF_WINDOWS, pcmax_rf_window_limits(daily_limit)):
    start = now.replace(hour=h_start, minute=0, second=0, microsecond=0)
    end = now.replace(hour=h_end, minute=0, second=0, microsecond=0)
    if start <= now < end:
      used = sum(1 for t in today_times if start <= t < end)
      if used >= w_limit:
        return 0, f"{h_start}〜{h_end}時の上限{w_limit}件に達しています"
      n = min(want, w_limit - used, daily_limit - len(today_times))
      return n, f"{h_start}〜{h_end}時 {used}/{w_limit}件・本日 {len(today_times)}/{daily_limit}件"
  hours = "・".join(f"{a}〜{b}時" for a, b in PCMAX_RF_WINDOWS)
  return 0, f"送信時間帯（{hours}）の外です"


def run_pcmax_return_foot(name, driver, chara, return_foot_message, want, mail_img, unread_user,
                          two_messages_flug, mail_info, rf_daily_limit, now=None):
  """PCMAX の足跡返しを1日上限（rf_daily_limit。0 は上限なし）の範囲で行い、送った件数を返す。"""
  label = "[PCMAX] 足跡返し"
  limited = rf_daily_limit > 0
  sends = load_send_log(PCMAX_RF_LOG_DIR, name, label) if limited else []
  allow, reason = pcmax_rf_allowance(now or datetime.now(), sends, rf_daily_limit, want)
  if allow <= 0:
    print(f"🏃‍♀️rfメール送信なし（{reason}）")
    return 0
  print(f"🏃‍♀️rfメール送信開始 送信上限:{allow}" + (f"（{reason}）" if limited else ""))
  rf_cnt = 0
  try:
    rf_cnt = pcmax_2.return_footmessage(name, driver, return_foot_message, allow, mail_img, unread_user, two_messages_flug, mail_info=mail_info, use_ai_intro=chara.get("rf_ai_intro_flug", True))
    print(f"rfメール送信終了　送信数{rf_cnt}🏃‍♀️")
  except Exception as e:
    print(f"rfメール送信終了　送信数{rf_cnt}🏃‍♀️")
    try:
      print(driver.current_url)
    except Exception:
      pass
    print(f"{name}❌ rfメール送信失敗: {type(e).__name__} → {str(e)}")
    print(traceback.format_exc())
  if limited:
    record_send_log(PCMAX_RF_LOG_DIR, name, rf_cnt, label)
  return rf_cnt


def happy_mf_window(now):
  """now が入っている送信時間帯を (番号, 開始, 終了) で返す。時間帯の外なら None。"""
  for idx, (h_start, h_end) in enumerate(HAPPY_MF_WINDOWS):
    start = now.replace(hour=h_start, minute=0, second=0, microsecond=0)
    end = now.replace(hour=h_end, minute=0, second=0, microsecond=0)
    if start <= now < end:
      return idx, start, end
  return None


def happy_mf_open_at(name, start, idx):
  """時間帯の開始 start を、キャラ・日・時間帯ごとに決まった 0〜HAPPY_MF_START_JITTER_MIN 分だけ遅らせた時刻。

  同じ日のうちは何度呼んでも（再起動しても）同じ値になる。
  """
  rng = random.Random(f"{name}|{start.date().isoformat()}|{idx}")
  return start + timedelta(minutes=rng.uniform(0, HAPPY_MF_START_JITTER_MIN))


def happy_mf_allowance(name, now, sends):
  """今回の返信系でマッチング返し＋足跡返しを送ってよい件数（0 か 1）と、その理由を返す。

  sends: これまでに送った時刻（epoch秒）のリスト（load_mf_sends の戻り値）。
  """
  times = sorted(datetime.fromtimestamp(t) for t in sends)
  today_times = [t for t in times if t.date() == now.date()]
  if len(today_times) >= HAPPY_MF_DAILY_LIMIT:
    return 0, f"本日の上限{HAPPY_MF_DAILY_LIMIT}件に達しています"
  window = happy_mf_window(now)
  if window is None:
    hours = "・".join(f"{a}〜{b}時" for a, b in HAPPY_MF_WINDOWS)
    return 0, f"送信時間帯（{hours}）の外です"
  idx, start, end = window
  in_window = [t for t in today_times if start <= t < end]
  if len(in_window) >= HAPPY_MF_WINDOW_LIMIT:
    return 0, f"この時間帯はもう{HAPPY_MF_WINDOW_LIMIT}件送りました"
  open_at = happy_mf_open_at(name, start, idx)
  if now < open_at:
    return 0, f"この時間帯は {open_at:%H:%M} からです"
  if times:
    next_ok = times[-1] + timedelta(seconds=HAPPY_MF_MIN_GAP_SEC)
    if now < next_ok:
      return 0, f"前回（{times[-1]:%H:%M}）から2時間あけるため {next_ok:%H:%M} まで待ちます"
  n = min(HAPPY_MF_ROLL_LIMIT,
          HAPPY_MF_WINDOW_LIMIT - len(in_window),
          HAPPY_MF_DAILY_LIMIT - len(today_times))
  return n, "送信できます"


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


def split_reply_result(result):
  """return_footpoint() の戻り値を (マッチング返し, タイプ返し, 足跡返し) の件数に分ける（進捗報告用）。"""
  if isinstance(result, (list, tuple)):
    vals = [(result[i] if len(result) > i else 0) or 0 for i in range(3)]
    return tuple(v if isinstance(v, int) else 0 for v in vals)
  return (0, 0, 0)


def happy_exchange_set(exchange_users, name, today):
  """キャラ name の本日やり取りした相手の集合を返す。日付が変わっていたら空にする。"""
  rec = exchange_users.get(name)
  if rec is None or rec["date"] != today:
    rec = {"date": today, "users": set()}
    exchange_users[name] = rec
  return rec["users"]


# --- BAN リスクスコアと休憩（キャラごと。本人の指示 2026-12-28）---
# 以前はポート全体で1つのスコア（ポートの合計 ÷ ハッピーメール全キャラ数ぶんの予算）を出し、
# 休憩もポート全体だったが、スコアも休憩もキャラごとにした。
#   休憩ライン超え（> ban_risk.REST_THRESHOLD）: そのキャラだけ、メールチェック以外を休む
#   デンジャー（>= ban_risk.DANGER_THRESHOLD）  : そのキャラだけ、ハッピーメールの操作を全部止める
#                                                （通知メール1通。PCMAX と他のキャラは続行）
# 休憩中のキャラはスコアを測らず、疲労点（休憩なしの連続ループ数）も数えない。
# happy_rest: {name: {"until": datetime, "kind": "rest" | "danger"}}（プロセス内だけで保持）
def happy_rest_state(happy_rest, name, now):
  """キャラ name の休憩状態を返す: None（休憩なし）/ "rest" / "danger"。

  休憩が明けていたら記録を消し、「休憩終了」を表示して None を返す。
  """
  rec = happy_rest.get(name)
  if not rec:
    return None
  if now < rec["until"]:
    return rec["kind"]
  del happy_rest[name]
  print(f"😴[happy] {name} 休憩終了 — 再開します")
  return None


def happy_score_and_rest(driver, name, env, happy_rest, happy_loops, happy_foot_counter,
                         happy_reply_counters, happy_exchange_users, mail_info, port, now=None):
  """キャラ name の BAN リスクスコアを出して表示し、ラインを超えていたらそのキャラを休憩に入れる。

  env: そのキャラのタブで ban_risk.collect_env() した結果。
  happy_loops: {name: 休憩なしで続いている連続ループ数}。休憩に入れば 0、入らなければ +1 する。
  戻り値: スコアの dict
  """
  now = now or datetime.now()
  today = now.date()
  reply_breakdown = {k: happy_daily_used(c, name, today) for k, c in happy_reply_counters.items()}
  score = ban_risk.evaluate(
    driver,
    foot_used=happy_daily_used(happy_foot_counter, name, today),
    foot_budget=HAPPY_FOOT_DAILY_BUDGET,
    msg_used=len(happy_exchange_set(happy_exchange_users, name, today)),
    msg_limit=HAPPY_EXCHANGE_DAILY_LIMIT,
    loops_since_rest=happy_loops.get(name, 0),
    reply_breakdown=reply_breakdown,
    env=env,
  )
  ban_risk.print_report(score, name)
  if score["level"] == "DANGER":
    rest_min = ban_risk.rest_minutes()
    until = now + timedelta(minutes=rest_min)
    happy_rest[name] = {"until": until, "kind": "danger"}
    happy_loops[name] = 0
    print(f"🔴[happy] {name} デンジャー休憩: {until.strftime('%H:%M')} まで（{rest_min}分）"
          f"このキャラのハッピーメール操作を全部止めます（PCMAX と他のキャラは続行）")
    env_parts = " | ".join(f"{lbl}={'OK' if ok else val}" for lbl, ok, val in score["env_items"])
    body = (
      f"BANリスクスコアがデンジャーゾーンに達しました。\n\n"
      f"キャラ: {name}\n"
      f"ポート: {port}\n"
      f"総合スコア: {score['total']}（DANGER≥{ban_risk.DANGER_THRESHOLD}）\n"
      f"足跡: {score['foot_used']}/{score['foot_budget']}件 ({score['p_foot']}pt)\n"
      f"メール(やり取りしたユーザー): {score['msg_used']}/{score['msg_limit']}人 ({score['p_msg']}pt)\n"
      f"返信: 足跡返し {reply_breakdown['foot']}件 / マッチング返し {reply_breakdown['matching']}件"
      f" / タイプ返し {reply_breakdown['type']}件\n"
      f"疲労: 休憩なし{score['loops_since_rest']}ループ ({score['p_fatigue']}pt)\n"
      f"環境: {env_parts} ({score['p_env']}pt)\n\n"
      f"ここから {rest_min}分間、{name} のハッピーメールの操作をすべて止めます"
      f"（メールチェックも止めます。PCMAX と他のキャラは続行）。\n"
      f"（{score['at'].strftime('%Y-%m-%d %H:%M:%S')}）"
    )
    try:
      func.send_mail(body, mail_info, f"happymail BANリスク 🔴 {name} ({port})")
      print(f"[ban_risk] {name} のデンジャー通知メールを送信しました")
    except Exception as e_mail:
      print(f"[ban_risk] ⚠️ {name} のデンジャー通知メールの送信に失敗（休憩は実施）: {type(e_mail).__name__}: {e_mail}")
  elif score["total"] > ban_risk.REST_THRESHOLD:
    rest_min = ban_risk.rest_minutes()
    until = now + timedelta(minutes=rest_min)
    happy_rest[name] = {"until": until, "kind": "rest"}
    happy_loops[name] = 0
    print(f"😴[happy] {name} のスコア {score['total']} が休憩ライン {ban_risk.REST_THRESHOLD}点を超えたので、"
          f"{until.strftime('%H:%M')} まで（{rest_min}分）返信系・足跡付けを休みます"
          f"（メールチェックと PCMAX・他のキャラは続行）")
  else:
    happy_loops[name] = happy_loops.get(name, 0) + 1
  return score


def order_happy_steps(steps):
  """ハッピーメールの処理 [(名前, 関数), ...] をシャッフルする。ただし返信系は必ずメールチェックの後。

  返信系（マッチング返し・足跡返し）を先にやると、相手から届いた「はじめまして」を
  読まないうちに定型文を送ってしまう。メールチェックを先にしておけば、届いたメールは
  一覧にメールのアイコンが付き（未開封でも付く。2026-12-15 に本人が確認）、
  返信系はアイコンのある相手を飛ばす。
  足跡付けの位置は自由なので、順番は
  「メール→返信→足跡」「メール→足跡→返信」「足跡→メール→返信」の3通りになる（各1/3）。
  """
  steps = list(steps)
  random.shuffle(steps)
  labels = [label for label, _ in steps]
  if "メールチェック" in labels and "返信系" in labels:
    i_mail, i_reply = labels.index("メールチェック"), labels.index("返信系")
    if i_reply < i_mail:
      # 入れ替えるだけで、残る3通りがちょうど同じ確率になる
      steps[i_mail], steps[i_reply] = steps[i_reply], steps[i_mail]
  return steps


def process_happymail_tabs(driver, wait, happy_chara_by_name, mail_info, roll_cnt, now, happy_report=None, happy_foot_counter=None, happy_reply_counters=None, happy_exchange_users=None, happy_rest=None, happy_env_by_name=None):
  """ハッピーメールのタブを巡回して メールチェック・タイプ返し/足跡返し・タイプ付け/足跡付け を行う。

  タブごとに、まずトップでキャラ名を読み、3つの処理を毎回シャッフルした順番で行う。
  ときどき「見るだけの寄り道」（happymail.wander_browse）も順番のどこかに混ぜる。

  休憩はキャラごと（happy_rest。happy_rest_state を参照）:
    "rest"（BANリスクスコアが休憩ラインを超えた後）: メールチェック（届いたメールの確認と返信）
            だけ行い、返信系・足跡付けは休む（本人の指示 2026-12-16）。
    "danger"（デンジャーゾーンに入った後）: そのキャラは何もしない。
  happy_env_by_name: この周に休憩なしで回したキャラ → そのタブの環境チェック結果
                     （ban_risk.collect_env）。呼び出し元がこれでキャラごとのスコアを出す。

  PCMAX のタブ巡回が終わったあと、同じループ内から呼ばれる。
  タイプ返し・マッチング返し・足跡返しは happymail.return_footpoint() が内包しており、
  タイプ付け・足跡付けは happymail.mutidriver_make_footprints() が担当する。

  マッチング返し＋足跡返しの時間帯・件数・間隔の判定は、キャラ名ごとの送信記録ファイル
  （HAPPY_MF_LOG_DIR。load_mf_sends / record_mf_sends）で行う。
  happy_report: 6時間進捗報告の集計 {name: {項目: 件数, "check_date": ...}}。
                呼び出し元で保持し、締めのたびにリセットされる。
  happy_reply_counters: 返信の種類別の日次実績 {"matching"|"type"|"foot": {name: {"date", "count"}}}。
                        BANリスクスコアの [返信] 表示用（上限判定には使わない）。
  happy_exchange_users: 本日やり取りした相手 {name: {"date", "users": set}}。
                        BANリスクスコアの [メール]（やり取り人数）用。
  """
  if happy_report is None:
    happy_report = {}
  if happy_foot_counter is None:
    happy_foot_counter = {}
  if happy_reply_counters is None:
    happy_reply_counters = {"matching": {}, "type": {}, "foot": {}}
  if happy_exchange_users is None:
    happy_exchange_users = {}
  if happy_rest is None:
    happy_rest = {}
  if happy_env_by_name is None:
    happy_env_by_name = {}
  if not happy_chara_by_name:
    return
  handles = driver.window_handles
  print("<<<<<<<ハッピーメール巡回スタート💌💌💌>>>>>>>>>>>>")
  for idx, handle in enumerate(handles):
    try:
      driver.switch_to.window(handle)
      ensure_target_stealth(driver)  # タブごとに stealth（cdc_ トラップ等）を登録
    except Exception as e_switch:
      print(f"⚠️ [happy] タブ {idx+1}/{len(handles)} に切り替えできません: {type(e_switch).__name__}: {e_switch}")
      continue
    if "happymail.co.jp" not in driver.current_url:
      continue
    try:
      # PC 版は幅 1100px 固定。ウィンドウが狭いと送信ボタンや右メニューが
      # 画面外にはみ出すので、足りなければウィンドウを広げる（足りていれば何もしない）
      happymail.ensure_min_window_width(driver)
      top_url = happymail.hm_url(driver, "mbmenu.php")
      # キャラ名はトップにしか出ないので、タブごとに最初はトップを開く。
      # SP 版のトップ（/sp/app/html/mbmenu.php）に居る場合も PC 版へ移すので完全一致で見る
      current = driver.current_url.split("?", 1)[0]
      if current != top_url:
        if "/sp/" in current:
          # スマホ版のページからは PC 版へクリックで移れないので、このときだけ URL で開く
          print("[happy] スマホ版のページに居るため、PC 版のトップを開きます")
          driver.get(top_url)
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        else:
          # 左メニューの「ホーム」を押して戻る（URL を直接開く移動はしない）。
          # 前の周のモーダルが開いたままだとクリックが遮られるので先に閉じる
          happymail.close_open_modal(driver, wait)
          happymail.go_home(driver, wait)
        happymail.human_sleep(1.0, 2.5)
      ban_flug = happymail.catch_warning_screen(driver)
      if ban_flug:
        print(f"[happy] 警告画面を検知したためスキップ: {ban_flug}")
        # 毎ループ同じ警告が出るので、通知メールは最初の 1 回だけ
        notify_happy_warning_once(handle, idx + 1, len(handles), ban_flug, driver.current_url, mail_info, now)
        continue
      name_ele = driver.find_elements(By.CLASS_NAME, 'ds_user_display_name')
      if not name_ele or "mbmenu.php" not in driver.current_url:
        # トップ以外の .ds_user_display_name はページ名なので、キャラ名として使わない
        print("[happy] キャラ名の取得に失敗しました（トップを開けていません）")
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
    print(f"~~~~~~~~~~~ハッピーメール:{name}~~~~~{now.strftime('%m-%d %H:%M:%S')}~~~~~~~~~~")
    # キャラごとの休憩（BANリスクスコアで決まる）
    rest_kind = happy_rest_state(happy_rest, name, datetime.now())
    if rest_kind == "danger":
      print(f"🔴[happy] {name} デンジャー休憩中（{happy_rest[name]['until'].strftime('%H:%M')} まで）— このキャラは何もしません")
      continue
    resting = rest_kind == "rest"
    if resting:
      print(f"😴[happy] {name} 休憩中（{happy_rest[name]['until'].strftime('%H:%M')} まで）— メールチェックだけ行います")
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
    def _step_mail():
      try:
        print("💌新着メールチェック開始")
        happymail_new = happymail.multidrivers_checkmail(
          name, driver, wait, login_id, password, return_foot_message,
          fst_message, post_return_message, second_message, conditions_message,
          confirmation_mail, return_foot_img, gmail_address, gmail_password,
          HAPPY_RETURN_CHECK_CNT, False, chara_prompt,
          post_title=post_title, stats=stats,
          exchange_users=happy_exchange_set(happy_exchange_users, name, now.date()),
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
    # 約20分おき（1ループ=約10分なので HAPPY_REPLY_EVERY_N_ROLL 回に1回）に実行する。
    # マッチング返し＋足跡返しは HAPPY_MF_WINDOWS の時間帯に、各時間帯2件・1日4件まで、
    # 1件ごとに2時間あけて送る（happy_mf_allowance で判定）。
    # タイプ返しは時間帯・1日の上限なし（1回 HAPPY_TYPE_CNT 件まで）で、毎回行う。
    def _step_reply():
      today = now.date()
      if roll_cnt % HAPPY_REPLY_EVERY_N_ROLL != 0:
        print(f"[happy] 返信系スキップ (roll_cnt={roll_cnt} / {HAPPY_REPLY_EVERY_N_ROLL}回に1回)")
        return
      # now はハッピーメール巡回を始めた時刻で、後のタブほど古くなるので、時間帯と
      # 2時間の判定は今の時刻で行う
      mf_now = datetime.now()
      sends = load_mf_sends(name)
      used = sum(1 for t in sends if datetime.fromtimestamp(t).date() == mf_now.date())
      mf_this_roll, mf_reason = happy_mf_allowance(name, mf_now, sends)
      if mf_this_roll <= 0:
        print(f"[happy] {name} マッチング返し・足跡返しは今回なし（{mf_reason}）— タイプ返しだけ行います")
      try:
        print(f"🏃‍♀️[happy] 返信系開始 タイプ返し{HAPPY_TYPE_CNT}件まで / "
              f"マッチング返し＋足跡返し 今回{mf_this_roll}件まで（本日{used}/{HAPPY_MF_DAILY_LIMIT}件）")
        # send_cnt(=mf_this_roll) は return_footpoint の中で「マッチング返し＋足跡返し」の
        # 合計の打ち切りに使われる。0 ならマッチング返しも足跡返しもせずタイプ返しだけで戻る。
        # total_limit は渡さない（渡すとタイプ返しの件数が足跡返しの枠から引かれる）。
        result = happymail.return_footpoint(
          name, driver, wait, return_foot_message,
          min(HAPPY_MATCHING_CNT, mf_this_roll), HAPPY_TYPE_CNT, min(HAPPY_RETURN_FOOT_CNT, mf_this_roll),
          return_foot_img, fst_message,
          HAPPY_MF_DAILY_LIMIT, HAPPY_MF_DAILY_LIMIT,
          used, used, mf_this_roll,
          age_pattern=happymail.AGE_PATTERN_UNDER_35,
        )
        matching_n, type_n, foot_n = split_reply_result(result)
        # 送った時刻をファイルに残す（次の1件まで2時間あける判定と、時間帯・1日の件数に使う）
        record_mf_sends(name, matching_n + foot_n)
        stats["matching_return"] += matching_n
        stats["type_return"] += type_n
        stats["foot_return"] += foot_n
        happy_daily_add(happy_reply_counters["matching"], name, today, matching_n)
        happy_daily_add(happy_reply_counters["type"], name, today, type_n)
        happy_daily_add(happy_reply_counters["foot"], name, today, foot_n)
        print(f"[happy] 返信系終了 タイプ返し{type_n}件 / マッチング返し{matching_n}件 / 足跡返し{foot_n}件"
              f"（マッチング＋足跡 本日{used + matching_n + foot_n}/{HAPPY_MF_DAILY_LIMIT}件）🏃‍♀️")
      except Exception as e:
        print(f"[happy] {name}❌ 返信系でエラー: {type(e).__name__}: {e}")
        traceback.print_exc()

    # --- タイプ付け / 足跡付け ---
    # 6〜22時台だけ毎周実行する（深夜 0〜5時台はやらない。本人の指示 2026-12-15）。
    # 件数は「1日予算 ÷ 残りループ数」で配分する（毎ループ9〜14件だと
    # 1日最大1000件超になり、件数そのものが BAN 材料になっていた）。
    def _step_foot():
      today_f = now.date()
      foot_used = happy_daily_used(happy_foot_counter, name, today_f)
      # 23時までの残りループ数（1ループ≈10分 → 1時間6ループ）で概算
      loops_left_today = max(1, (23 - now.hour) * 6 + (5 if now.minute >= 30 else 0))
      budget_this_roll = max(0, HAPPY_FOOT_DAILY_BUDGET - foot_used)
      per_roll = budget_this_roll / loops_left_today
      mf_cnt = random.randint(int(per_roll), int(per_roll) + 2) if per_roll >= 1 else (1 if budget_this_roll > 0 else 0)
      mf_cnt = min(mf_cnt, budget_this_roll)
      # ときどき「この周は足跡なし」も人間らしい（15%）
      if mf_cnt > 0 and random.random() < 0.15:
        print(f"[happy] {name}: この周は足跡付けスキップ（休む判断）")
        mf_cnt = 0
      type_cnt = random.randint(0, 2) if mf_cnt > 0 else 0
      try:
        if mf_cnt > 0 or type_cnt > 0:
          print(f"🐾[happy] 足跡付け{mf_cnt}件 タイプ付け{type_cnt}件開始🐾 "
                f"(予算 {foot_used}/{HAPPY_FOOT_DAILY_BUDGET})")
          done_cnt = happymail.mutidriver_make_footprints(
            name, login_id, password, driver, wait, mf_cnt, type_cnt,
          )
          # 足跡帳で飛ばした・候補切れで途中終了した分は数えない（実際に付けた人数だけ予算から引く）
          done_cnt = done_cnt if isinstance(done_cnt, int) else mf_cnt
          happy_daily_add(happy_foot_counter, name, today_f, done_cnt)
          print(f"[happy] 足跡付け・タイプ付け終了🐾（足跡 {done_cnt}/{mf_cnt}件）")
        else:
          print(f"[happy] {name} 足跡予算消化済み（{foot_used}/{HAPPY_FOOT_DAILY_BUDGET}）— スキップ")
      except Exception as e:
        print(f"[happy] {name}❌ 足跡付け・タイプ付けでエラー: {type(e).__name__}: {e}")
        traceback.print_exc()

    # この周でやること。毎回「メール → 返信系 → 足跡付け」の同じ順番で回ると
    # 機械的なので、順番を毎回シャッフルする（各処理は左メニューから入るので、
    # どの順でも動く。トップへ戻るかどうかも各処理の中でばらつかせている）。
    steps = []
    if 6 <= now.hour < 24:
      steps.append(("メールチェック", _step_mail))
    if 6 <= now.hour < 23 and not resting:
      steps.append(("返信系", _step_reply))
      # 足跡付けは 6〜22時台だけ（深夜 0〜5時台はやらない）
      steps.append(("足跡付け", _step_foot))
    # 見るだけの寄り道: 休憩中は約50%、通常は約25%の周で、順番のどこかに1回混ぜる
    if 6 <= now.hour < 23 and random.random() < (0.5 if resting else 0.25):
      steps.append(("寄り道", lambda: happymail.wander_browse(name, driver, wait)))
    if resting:
      print(f"[happy] {name} 休憩中のため、メールチェック以外（返信系・足跡付け）はお休み")
    steps = order_happy_steps(steps)
    if steps:
      print(f"[happy] {name} この周の順番: {' → '.join(label for label, _ in steps)}")
    for step_idx, (_label, step) in enumerate(steps):
      if step_idx:
        happymail.human_sleep(0.8, 3.0)  # 次の処理へ移る前の一拍
      step()

    # BANリスクスコアの [環境] は、このキャラのタブで採る（休憩中のキャラはスコアを測らない）
    if not resting:
      happy_env_by_name[name] = ban_risk.collect_env(driver)

    happymail.human_sleep(1.5, 4.0)
  print("💌💌💌<<<<<<<ハッピーメール巡回終了>>>>>>>>💌💌💌")


def main_syori():
  PORT, rf_daily_limit = parse_cli()
  print(f"[PCMAX] 足跡返し: {pcmax_rf_describe(rf_daily_limit)}")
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
  # PC デフォルト UA 運用（--user-agent 非指定）なので、UA・Client Hints・WebGL は
  # 実物のまま通る。下の iPhone 分岐は死コード（保険として残す）。重要なのは
  # webdriver / languages の「上書き自体が痕跡」にならないこと。
  _stealth_js = r'''
    (function() {
      const ua = navigator.userAgent || "";
      const isIphone = /iPhone|iPad|iPod/i.test(ua);

      // --- UA に依存しない共通の痕跡除去 ---
      // navigator.webdriver: 実Chromeは false を返す。undefined に上書きすると
      // Fingerprint2 のハッシュに "undefined" という変な値が入りそれ自体が痕跡に
      //なるため、true のときだけ false に寄せる。
      try {
        if (navigator.webdriver === true) {
          Object.defineProperty(navigator, 'webdriver', {get: () => false});
        }
      } catch(e){}
      // window.chrome を最低限それらしく（iPhone Safari には無いので iPhone時は付けない）
      try {
        if (!isIphone && !window.chrome) { window.chrome = {runtime: {}}; }
      } catch(e){}
      // languages: 上書きしない。Accept-Language ヘッダは実設定のまま送られるので、
      // JS だけ ['ja-JP',...] にするとヘッダとの矛盾を作る（実測 ["ja","en-US","en"]）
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

      // --- chromedriver の cdc_ 変数を列挙から隠す -------------------------
      // chromedriver は全ページに window.cdc_adoQpoasnfa76pfcZLmcfl_*（8個）を注入する
      // （attach モードでも実測済み）。Object.keys / for-in スキャン検出を回避するため、
      // 非列挙のアクセサ記述子に差し替える。名詞アクセスは動くので chromedriver 本体も
      // 正常動作。バイナリパッチ（patch_chromedriver_cdc）は WDAC にブロックされるため
      // この JS 方式に一本化（2026-12-12 実測）。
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
  # ハッピーメールのマッチング返し＋足跡返しの件数・間隔はファイル（HAPPY_MF_LOG_DIR）で管理する
  # 足跡付けの日次カウンタ（キャラごと・予算制用）{name: {"date", "count"}}
  happy_foot_counter = {}
  # 返信の種類別の日次カウンタ（BANリスクスコアの内訳表示用）
  happy_reply_counters = {"matching": {}, "type": {}, "foot": {}}
  # 本日やり取りした相手（BANリスクスコアの [メール] 用）{name: {"date", "users": set}}
  happy_exchange_users = {}
  # --- BAN リスクスコアリングの状態（widget/ban_risk.py。スコアも休憩もキャラごと）---
  happy_loops = {}          # {name: 休憩なしで続いている連続ループ数}（疲労点）
  happy_rest = {}           # {name: {"until": datetime, "kind": "rest" | "danger"}}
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
    print(f"<<<<<<<ループスタート port:{PORT}🏃‍♀️🏃‍♀️🏃‍♀️🏃‍♀️🏃‍♀️>>>>>>>>>>>>>>>>>>>>>>>>>")
    # PCMAX 以外のタブは黙って飛ばすので、PCMAX のタブが1つも無かったときに
    # 原因を追えるよう、飛ばしたタブの URL（ホスト＋パス）を覚えておく
    pcmax_tab_cnt = 0
    skipped_tab_urls = []
    for idx, handle in enumerate(handles):
      # タブが途中で閉じられて handle が無効になっていたらスキップ
      try:
        driver.switch_to.window(handle)
        ensure_target_stealth(driver)  # タブごとに stealth（cdc_ トラップ等）を登録
        tab_url = driver.current_url
      except Exception as e_switch:
        print(f"⚠️ タブ {idx+1}/{len(handles)} に切り替えできません（閉じられた可能性）: {type(e_switch).__name__}: {e_switch}")
        continue
      if "pcmax" not in tab_url and "linkleweb" not in tab_url:
        _u = urlparse(tab_url)
        skipped_tab_urls.append(f"{_u.netloc}{_u.path}" if _u.netloc else tab_url[:40])
        continue
      pcmax_tab_cnt += 1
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
        print(f"~~~~~~~~~~~PCMAX:{name_on_pcmax}~~~~~{now.strftime('%m-%d %H:%M:%S')}~~~~~~~~~~")  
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
                rf_cnt = run_pcmax_return_foot(name, driver, i, return_foot_message, returnfoot_cnt, mail_img, unread_user, two_messages_flug, mail_info, rf_daily_limit)
                report_dict[name]["rf"] = report_dict[name]["rf"] + rf_cnt
                one_hour_report_dict[name]["rf"] = one_hour_report_dict[name]["rf"] + rf_cnt
          else:
            if 6 <= now.hour < 23:
              rf_cnt = run_pcmax_return_foot(name, driver, i, return_foot_message, returnfoot_cnt, mail_img, unread_user, two_messages_flug, mail_info, rf_daily_limit)
              report_dict[name]["rf"] = report_dict[name]["rf"] + rf_cnt
              one_hour_report_dict[name]["rf"] = one_hour_report_dict[name]["rf"] + rf_cnt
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

    if handles and pcmax_tab_cnt == 0:
      print(f"⚠️ PCMAX のタブが見つかりません（PCMAX 巡回なし）。タブの URL: {', '.join(skipped_tab_urls)}")

    # 他のポートの報告が揃っていれば、まとめた進捗報告を送る
    progress.flush(mail_info)

    # --- ハッピーメール巡回（PCMAXのタブ巡回が終わってから）---
    # 休憩はキャラごと（happy_rest）。休憩中のキャラはメールチェックだけ、デンジャー休憩中の
    # キャラは何もしない。PCMAX は上でいつも通り回っている。
    happy_env_by_name = {}  # この周に休憩なしで回したキャラ → そのタブの環境チェック結果
    try:
      process_happymail_tabs(driver, wait, happy_chara_by_name, mail_info, roll_cnt, datetime.now(), happy_report_dict, happy_foot_counter, happy_reply_counters, happy_exchange_users, happy_rest=happy_rest, happy_env_by_name=happy_env_by_name)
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

    # --- BAN リスクスコアリング（キャラごと。毎ループのターミナル出力）＋休憩の判定 ---
    # この周に休憩なしで回したキャラだけ測る。休憩中のキャラは測らない（休憩明けから測り直す）。
    # 休憩ライン・デンジャーを超えたキャラだけが休憩に入る（happy_score_and_rest）。
    for _name_r, _env_r in happy_env_by_name.items():
      try:
        happy_score_and_rest(driver, _name_r, _env_r, happy_rest, happy_loops, happy_foot_counter,
                             happy_reply_counters, happy_exchange_users, mail_info, PORT)
      except Exception as e:
        print(f"[ban_risk] {_name_r} のスコアリング失敗（続行）: {type(e).__name__}: {e}")
    if happy_rest:
      _now_r = datetime.now()
      _resting = [f"{n}（{'全停止' if r['kind'] == 'danger' else '休憩'} {r['until'].strftime('%H:%M')}まで）"
                  for n, r in happy_rest.items() if _now_r < r["until"]]
      if _resting:
        print(f"😴[happy] 休憩中のキャラ: {', '.join(_resting)}")

    # 1ループの長さを毎回 570〜630 秒でばらつかせる（ぴったり600秒周期だと機械的に見えるため）
    loop_target_sec = random.uniform(570, 630)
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
       