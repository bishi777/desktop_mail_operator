"""BAN リスク・スコアリング（毎ループのターミナル出力＋デンジャーゾーン検知）。

ハッピーメールのキャラごとに、各ループで以下を計測して 0〜100+ の総合スコアを出す
（休憩もキャラごと。本人の指示 2026-12-28）:

  [足跡]   本日の足跡付け実績 / 予算        … 最大40点（主犯候補: 件数シグネチャ）
  [メール] 本日やり取りしたユーザー数 / 目安 … 最大30点
           （やり取り = こちらの送信に相手が一度でも返信したスレッド）
  [返信]   本日の足跡返し・マッチング返し・タイプ返しの件数（表示のみ・スコア外）
  [疲労]   休憩なしの連続ループ数           … 最大15点（17時間連続運転対策）
  [環境]   webdriver / __hp__fp / timezone / plugins / UA の矛盾检查

レベル:
  < 40        🟢 SAFE
  40 〜 69    🟡 CAUTION
  >= 70       🔴 DANGER → 通知メール＋そのキャラのハッピーメール操作を45〜90分すべて止める
              （メールチェックも止める。PCMAX と他のキャラは続行。呼び出し元が実施）

休憩ライン:
  > 30        😴 そのキャラのハッピーメールの返信系・足跡付けを45〜90分休む（メールチェックと
              PCMAX・他のキャラは続行・通知メールなし。呼び出し元が実施）

環境チェックはそのキャラのタブで JS を1回だけ実行する（負荷軽微）。
"""
import sys
import time
from datetime import datetime


def _safe_print(*args):
    """cp932 コンソール（リダイレクト含む）で絵文字が UnicodeEncodeError にならないようにする。"""
    try:
        print(*args)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(*(str(a).encode(enc, "replace").decode(enc, "replace") for a in args))

# --- レベル閾値 ---
DANGER_THRESHOLD = 70
CAUTION_THRESHOLD = 40
# この点数を「超えたら」ハッピーメールだけ休憩する（本人の指示 2026-12-16）
REST_THRESHOLD = 30

# --- 環境チェックの加点 ---
W_DRIVERWEBDEV_TRUE = 40   # navigator.webdriver === true（stealth が効いていない）
# __hp__fp 指紋Cookieが未生成。有効期限なし（Chrome を閉じると消える）で、Fingerprint2 を読む
# 一部のページでしか作られないため、ログインしたまま再起動した普通の人でも無いことがある。
# 15 → 5 に下げた（本人の了承 2026-12-16）
W_FP_COOKIE_MISSING = 5
W_TZ_OFFSET = 5            # タイムゾーンオフセットが JST(-540) でない
W_PLUGINS_EMPTY = 5        # plugins が空（実Chromeは5個）
W_UA_MOBILE = 10           # モバイルUA（PC版運用なのに iPhone UA は矛盾元）
W_CDC_VISIBLE = 10         # window に cdc_* が列挙で見える（stealth のトラップ未効効）

# 休憩の長さ（分）
REST_MINUTES = (45, 90)


def _bar(ratio, width=10):
    """進捗バー（█と░）。ratio は 0〜1超でも可。"""
    filled = max(0, min(width, int(round(ratio * width))))
    return "█" * filled + "░" * (width - filled)


def collect_env(driver):
    """現在のタブから環境シグネチャを1回の JS で採取する。失敗しても None 返り値で続行。"""
    try:
        env = driver.execute_script("""
          return {
            webdriver: navigator.webdriver,
            fp_cookie: document.cookie.split(';').some(c => c.trim().startsWith('__hp__fp=')),
            tz_offset: -new Date().getTimezoneOffset(),   // JST なら 540
            plugins: navigator.plugins ? navigator.plugins.length : -1,
            ua_mobile: /iPhone|iPad|iPod|Android/i.test(navigator.userAgent || ''),
            cookie_count: document.cookie.split(';').filter(c => c.trim()).length,
            cdc_visible: Object.keys(window).some(k => k.indexOf('cdc_') === 0),
          };
        """) or {}
        return env
    except Exception as e:
      print(f"[ban_risk] 環境チェック取得失敗（スコアは件数だけで計算）: {type(e).__name__}: {e}")
      return None


_ENV_NOT_GIVEN = object()


def evaluate(driver, foot_used=0, foot_budget=1, msg_used=0, msg_limit=1,
             loops_since_rest=0, reply_breakdown=None, env=_ENV_NOT_GIVEN):
    """全項目を評価して dict を返す。

    foot_used / foot_budget : 本日の足跡付け実績と予算（キャラ1人分）
    msg_used / msg_limit    : 本日やり取りしたユーザー数と目安人数（キャラ1人分）
    loops_since_rest        : 休憩なしで続いているループ数（キャラ1人分）
    reply_breakdown         : 本日の返信件数 {"matching", "type", "foot"}（表示のみ・スコアには影響しない）
    env                     : そのキャラのタブで collect_env() した結果。渡さなければ driver の
                              現在のタブで採る（None は「採れなかった」扱い）
    """
    if env is _ENV_NOT_GIVEN:
      env = collect_env(driver)

    foot_ratio = (foot_used / foot_budget) if foot_budget else 0.0
    msg_ratio = (msg_used / msg_limit) if msg_limit else 0.0

    p_foot = min(40.0, foot_ratio * 40.0)
    p_msg = min(30.0, msg_ratio * 30.0)
    p_fatigue = min(15.0, loops_since_rest * 2.5)

    env_items = []   # (ラベル, OKならTrue, 加点)
    p_env = 0.0
    if env:
      wd_ok = env.get("webdriver") is not True
      p_env += 0 if wd_ok else W_DRIVERWEBDEV_TRUE
      env_items.append(("webdriver", wd_ok, f"{env.get('webdriver')}"))

      fp_ok = bool(env.get("fp_cookie"))
      p_env += 0 if fp_ok else W_FP_COOKIE_MISSING
      env_items.append(("__hp__fp", fp_ok, "あり" if fp_ok else "なし"))

      tz_ok = env.get("tz_offset") == 540
      p_env += 0 if tz_ok else W_TZ_OFFSET
      env_items.append(("tz", tz_ok, f"{env.get('tz_offset')}"))

      pl_ok = (env.get("plugins") or 0) > 0
      p_env += 0 if pl_ok else W_PLUGINS_EMPTY
      env_items.append(("plugins", pl_ok, f"{env.get('plugins')}"))

      ua_ok = not env.get("ua_mobile")
      p_env += 0 if ua_ok else W_UA_MOBILE
      env_items.append(("UA", ua_ok, "モバイル!" if not ua_ok else "PC"))

      cdc_ok = not env.get("cdc_visible")
      p_env += 0 if cdc_ok else W_CDC_VISIBLE
      env_items.append(("cdc_", cdc_ok, "visible!" if not cdc_ok else "hidden"))

    total = round(p_foot + p_msg + p_fatigue + p_env, 1)
    if total >= DANGER_THRESHOLD:
      level = "DANGER"
    elif total >= CAUTION_THRESHOLD:
      level = "CAUTION"
    else:
      level = "SAFE"

    return {
      "total": total,
      "level": level,
      "p_foot": round(p_foot, 1), "foot_ratio": foot_ratio,
      "p_msg": round(p_msg, 1), "msg_ratio": msg_ratio,
      "p_fatigue": round(p_fatigue, 1), "loops_since_rest": loops_since_rest,
      "p_env": round(p_env, 1),
      "env": env, "env_items": env_items,
      "foot_used": foot_used, "foot_budget": foot_budget,
      "msg_used": msg_used, "msg_limit": msg_limit,
      "reply_breakdown": reply_breakdown,
      "at": datetime.now(),
    }


def print_report(score, name=None):
    """1ループ分のスコアをターミナルに出力する。name はキャラ名（見出しに出す）。"""
    s = score
    icon = {"SAFE": "🟢", "CAUTION": "🟡", "DANGER": "🔴"}[s["level"]]
    line = "─" * 62
    who = f"［{name}］" if name else ""
    _safe_print(line)
    _safe_print(f"📊 BANリスクスコア{who}  {s['at'].strftime('%H:%M:%S')}   "
          f"TOTAL: {s['total']} / 休憩>{REST_THRESHOLD} / DANGER≥{DANGER_THRESHOLD}  →  {icon} {s['level']}")
    _safe_print(f" [足跡]   {s['foot_used']}/{s['foot_budget']}件  {_bar(s['foot_ratio'])}"
          f"  {s['p_foot']:5.1f}pt (max40)")
    # [メール] = 本日やり取りしたユーザー数（こちらの送信に返信してきた相手）
    _safe_print(f" [メール] やり取り{s['msg_used']}/{s['msg_limit']}人  {_bar(s['msg_ratio'])}"
          f"  {s['p_msg']:5.1f}pt (max30)")
    rb = s.get("reply_breakdown")
    if rb:
      # 返信系の送信件数（表示のみ・スコアには入れていない）
      _safe_print(f" [返信]   足跡返し {rb.get('foot', 0)}件 | マッチング返し {rb.get('matching', 0)}件"
            f" | タイプ返し {rb.get('type', 0)}件")
    _safe_print(f" [疲労]   休憩なし{s['loops_since_rest']}ループ        "
          f"      {s['p_fatigue']:5.1f}pt (max15)")
    if s["env_items"]:
      parts = []
      for label, ok, val in s["env_items"]:
        parts.append(f"{label}={'✅' if ok else '⚠️'}{val}")
      _safe_print(f" [環境]   {' | '.join(parts)}  {s['p_env']:5.1f}pt")
    else:
      _safe_print(" [環境]   (取得失敗)")
    if s["level"] == "DANGER":
      _safe_print(" 🔴 デンジャーゾーン → 通知メール送信＋このキャラのハッピーメールを全部止めて休憩")
    elif s["total"] > REST_THRESHOLD:
      _safe_print(f" 😴 休憩ライン（{REST_THRESHOLD}点）超え → このキャラはメールチェックだけにして休憩")
    elif s["level"] == "CAUTION":
      _safe_print(" 🟡 注意ゾーン（監視継続）")
    _safe_print(line)


def rest_minutes():
    """休憩分数（45〜90分）。デンジャー休憩・休憩ライン超えの休憩の両方で使う。"""
    import random
    return random.randint(*REST_MINUTES)