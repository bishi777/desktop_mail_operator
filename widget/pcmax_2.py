from selenium.webdriver.support.ui import WebDriverWait
import random
import traceback
import time
from selenium.webdriver.common.by import By
import os
from selenium.webdriver.support.select import Select
import random
from selenium.webdriver.support import expected_conditions as EC
import traceback
import sys
sys.path.append(os.path.join(os.path.dirname(__file__), '..'))
from widget import func
import re
import json
import unicodedata
from selenium.common.exceptions import TimeoutException
import sqlite3
from datetime import datetime, timedelta
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import WebDriverException
import urllib3
import threading
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_ERROR
import shutil
from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
import re
from widget.human_input import human_click, human_type, human_sleep


def catch_warning_pop(name, driver):
  warning = None
  wait = WebDriverWait(driver, 10)
  try:
    if driver.find_elements(By.CLASS_NAME, 'log_dialog'): 
      driver.find_element(By.CLASS_NAME, 'log_cancel').click()
  except Exception:
    driver.refresh()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
  try:
    kiyaku_btns = driver.find_elements(By.CLASS_NAME, 'kiyaku-btn')
    if kiyaku_btns:
      print("kiyaku_btns")
      print(kiyaku_btns[0].text)
      human_click(driver, kiyaku_btns[0])
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      if len(driver.find_elements(By.CLASS_NAME, 'kiyaku-btn')):
        driver.find_elements(By.CLASS_NAME, 'kiyaku-btn')[0].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
      warning = f"{name} 規約に同意しました"
  except Exception:
    pass
  try:
    suspend_title = driver.find_elements(By.CLASS_NAME, 'suspend-title')
    if suspend_title:
      if "相手"in suspend_title[0].text:
        warning = None
      elif "利用"in suspend_title[0].text:
        warning = f"{name} pcmax利用制限がかかっている可能性があります"
    setting_title = driver.find_elements(By.CLASS_NAME, 'setting-title')
    if setting_title:
      if "番号"in setting_title[0].text:
        warning = f"{name} pcmax利用制限がかかっている可能性があります"
  except Exception:
    pass
  try:
    if driver.find_elements(By.ID, 'dialog1'):      
      this_month = driver.find_elements(By.ID, 'this_month')
      if len(this_month):
        time.sleep(1)
        human_click(driver, this_month[0])
        driver.find_element(By.ID, 'this_month').click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2)     
        try:
          # close1 = driver.find_element(By.ID, 'close1')
          # driver.execute_script('arguments[0].click();', close1)
          # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          # time.sleep(1)
          driver.find_element(By.ID, 'send3').click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(2)        
        except NoSuchElementException:
          pass
      btn_off = driver.find_elements(By.ID, 'btn_off')
      if len(btn_off):
        btn_off[0].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)      
  except Exception:
    pass
  try:
    if driver.find_elements(By.ID, 'ng_dialog'):
      try:
        check1 = driver.find_element(By.ID, 'check1')
        if not check1.is_selected():
          check1.click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(2)      
      except NoSuchElementException:
        pass
      ng_dialog_btns = driver.find_elements(By.CLASS_NAME, 'ng_dialog_btn')
      if ng_dialog_btns:
        ng_dialog_btns[0].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2)      
  except Exception:
    pass
  
  try:
    tuto_pop = driver.find_elements(By.CLASS_NAME, 'tuto_screen')
    if tuto_pop:
      time.sleep(1)
      driver.find_elements(By.CLASS_NAME, 'tuto_dialog')[0].find_elements(By.TAG_NAME, 'span')[0].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
    if tuto_pop:
      time.sleep(1)
      driver.refresh()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
  except Exception:
    pass
  try:
    mail_screen = driver.find_elements(By.ID, 'mail_screen')
    if mail_screen:
      time.sleep(1)
      driver.refresh()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
  except Exception:
    pass
  try:
    lin_dialog = driver.find_elements(By.CLASS_NAME, 'lin_dialog')
    if lin_dialog:
      time.sleep(1)
      lin_close = driver.find_elements(By.CLASS_NAME, 'lin_close')
      if lin_close:
        lin_close[0].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2)
  except Exception:
    pass

  try:
    apn_dialog = driver.find_elements(By.CLASS_NAME, 'apn_dialog')
    if apn_dialog:
      time.sleep(1)
      apn_close = apn_dialog[0].find_elements(By.CLASS_NAME, 'apn_btn')
      if apn_close:
        apn_close[0].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2)
  except Exception:
    pass

  return warning
  
def get_header_menu(driver, menu):
  wait = WebDriverWait(driver, 10)  
  try:
    if menu == "メッセージ":
      header = driver.find_element(By.ID, "header_box_under")
    else:
      header = driver.find_element(By.ID, "header_box")
    links = header.find_elements(By.TAG_NAME, "a")
    for link in links:
      if menu in link.text:
        if menu == "メッセージ":
          try:
            new_message_badge = link.find_elements(By.CLASS_NAME, "header_pcm_badge")
            if not new_message_badge:
              # print("新着メールチェック完了")
              return False
          except NoSuchElementException:
            pass
        # print(f"✅ {menu} メニューをクリックします")
        link.click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        return True
  except NoSuchElementException:
    pass
  return False

def imahima_on(driver,wait):
  get_header_menu(driver, "マイメニュー")
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  if "pcmax" in driver.current_url:
    imahima_icon = driver.find_element(By.ID, "ted")
    if 'ted-on' in imahima_icon.get_attribute("class").split():
      print("✅ いまヒマアイコンがオンになっています")
    else:
      print("❌ いまヒマアイコンがオフになっています")
      imahima_icon.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
      print("❌ いまヒマアイコンおんにしました")
  elif "linkleweb" in driver.current_url:
    imahima_icon = driver.find_element(By.ID, "my_today_free")
    if 'free_off' in imahima_icon.get_attribute("style"):
      print("❌ いまヒマアイコンがオフになっています")
      imahima_icon.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
      print("❌ いまヒマアイコンおんにしました")
  driver.back()
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')

def profile_search(driver, search_edit, skip_body_type=False):
  get_header_menu(driver, "プロフ検索")
  area_id_dict = {
    "静岡県": 27,
    "栃木県": 20,
    # "群馬県": 21,
    "神奈川県": 23,
    "千葉県": 25,
    "埼玉県": 24,
  }
  wait = WebDriverWait(driver, 10)
  if not "/mobile/profile_reference.php" in driver.current_url:
    if "/mobile/profile_rest_reference.php" in driver.current_url:
      print(f"❌ プロフ検索制限メニューのURLです")
      try:
        chara_name_for_mail = ""
        name_ele = driver.find_elements(By.CLASS_NAME, "mydata_name")
        if name_ele:
          chara_name_for_mail = name_ele[0].text
        body = (
          f"PCMAX プロフ検索制限メニューに到達しました\n"
          f"キャラ: {chara_name_for_mail or '(取得失敗)'}\n"
          f"URL: {driver.current_url}\n"
          f"時刻: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        )
        func.send_error(chara_name_for_mail, body)
      except Exception as e:
        print(f"プロフ検索制限通知メール送信失敗: {e}")
        traceback.print_exc()
      return False
    else:
      time.sleep(2)
      get_header_menu(driver, "プロフ検索")
      time.sleep(2)
      if not "/mobile/profile_reference.php" in driver.current_url:
        print("❌ プロフ検索メニューのURLではありません")
        print(driver.current_url)
        wait = WebDriverWait(driver, 10)
        if "pcmax" in driver.current_url:
          driver.get("https://pcmax.jp/pcm/index.php")
        elif "linkleweb" in driver.current_url:
          driver.get("https://linkleweb.jp/pcm/member.php")
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        name_on_pcmax = driver.find_elements(By.CLASS_NAME, 'mydata_name')
        print(f"✅ {name_on_pcmax[0].text}プロフ検索メニューのURLかチェック") 
        if not "pcmax.jp/mobile/profile_reference.php" in driver.current_url:
          return
  
  # チェックが入っている項目をリセット
  try:
    area_check_elements = driver.find_element(By.CLASS_NAME, "bbs_table-radio").find_elements(By.TAG_NAME, "input")
    for el in area_check_elements:
      if el.is_selected():
        el.click()
        time.sleep(0.5)
  except NoSuchElementException:
    pass
  try:
    tokyo_checkbox = driver.find_element(By.ID, "22")
    if not tokyo_checkbox.is_selected():
      tokyo_checkbox.click()
      time.sleep(1)
  except NoSuchElementException:
    pass
  r = random.randint(0, 99)
  # 地域設定（ランダムで１つ選択）
  if search_edit["area_flug"] == 1:
    if r < 50:
      area, area_id = random.choice(list(area_id_dict.items()))
      try:
        checkbox = driver.find_element(By.ID, str(area_id))
        if not checkbox.is_selected():
            checkbox.click()
            time.sleep(1)
      except NoSuchElementException:
        pass
  # 地域設定（ランダムで２つ選択）
  if search_edit["area_flug"] == 2:
    random_areas = dict(random.sample(list(area_id_dict.items()), 2))
    for area, area_id in random_areas.items():
      try:
        checkbox = driver.find_element(By.ID, str(area_id))
        if not checkbox.is_selected():
          checkbox.click()
          time.sleep(1)
      except NoSuchElementException:
        pass
  # 年齢設定
  try:
    time.sleep(2)
    oldest_age_select_box = driver.find_element(By.ID, "makerItem")
  except NoSuchElementException:
    oldest_age_select_box = driver.find_element(By.ID, "to_age")
  youngest_age_select_box = driver.find_element(By.NAME, "from_age")
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", youngest_age_select_box)
  old_value = random.choice(search_edit["o_age"])
  if old_value == 60:
    old_age = "60歳以上"
  else:
    old_age = f"{old_value}歳"
  young_value = random.choice(search_edit["y_age"])
  young_age = f"{young_value}歳"
  # print(f"{young_age} 〜 {old_age} で検索します")
  youngest_age_select_box.send_keys(young_age)
  time.sleep(0.5)
  oldest_age_select_box.send_keys(old_age)
  time.sleep(0.5)
  # 検索対象
  # チェックが入っている項目をリセット
  try:
    check_elements = driver.find_elements(By.CLASS_NAME, "bbs_table_td-in2")[2].find_elements(By.TAG_NAME, "input")
    for el in check_elements:
      if el.is_selected():
        el.click()
        time.sleep(0.5)
  except NoSuchElementException:
    pass
  labels = driver.find_elements(By.CLASS_NAME, "bbs_table_td-in2")[2].find_elements(By.TAG_NAME, "label")
  for label in labels:
    if label.text.replace(" ", "") in search_edit["search_target"]:
      checkbox = label.find_element(By.TAG_NAME, "input")
      if not checkbox.is_selected():
        checkbox.click()
      time.sleep(0.5)
  # 検索する項目
  # try:
  #   purpose_id13 = driver.find_element(By.ID, "purpose_id13")
  # except NoSuchElementException:
  #   print("セックスフレンドのチェックボックスが見つかりません")
  # if purpose_id13.is_selected():
  #   purpose_id13.click()
  # time.sleep(0.5)

  # 検索から外す項目
  exclusion_ids = [
    ("",      "except9"),   # 合コン・オフ会
    ("10120", "except12"),  # 不倫・浮気
    ("",      "except14"),  # エロトーク・TELH
    ("10150", "except15"),  # SMパートナー
    ("10160", "except16"),  # アブノーマル
    ("10190", "except19"),  # 同性愛
    ("10200", "except20"),  # 写真・ビデオ撮影
  ]
  # 「除外しない」ことを保証する項目: 前回 ON のまま残っていたら OFF に矯正
  unexclude_ids = [
    ("10130", "except13"),  # セックスフレンド
  ]
  for primary_id, fallback_id in exclusion_ids:
    try:
      checkbox = driver.find_element(By.ID, primary_id)
    except NoSuchElementException:
      checkbox = driver.find_element(By.ID, fallback_id)
    if not checkbox.is_selected():
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", checkbox)
      time.sleep(0.5)
      # native click が効かないため JS click を使用
      human_click(driver, checkbox)
    time.sleep(0.5)
  # unexclude: 既に ON だったら OFF にする（前回設定の残骸対策）
  for primary_id, fallback_id in unexclude_ids:
    try:
      checkbox = driver.find_element(By.ID, primary_id)
    except NoSuchElementException:
      try:
        checkbox = driver.find_element(By.ID, fallback_id)
      except NoSuchElementException:
        continue
    if checkbox.is_selected():
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", checkbox)
      time.sleep(0.3)
      human_click(driver, checkbox)
      print(f"  unexclude: {primary_id or fallback_id} を OFF に矯正")
      time.sleep(0.3)
  # 身長設定
  # 下限を 140cm以下（実質指定なし）に固定
  try:
    height_from = driver.find_element(By.ID, "commondityItem1")
    cur = Select(height_from).first_selected_option.text.strip()
    if cur != "140cm以下":
      Select(height_from).select_by_visible_text("140cm以下")
      print(f"身長下限を {cur} → 140cm以下 に修正")
  except NoSuchElementException:
    print("身長下限要素 (commondityItem1) が見つかりません")
  time.sleep(0.3)
  m_height_value = None
  try:
    time.sleep(2)
    max_height_select_box = driver.find_element(By.ID, "makerItem1")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", max_height_select_box)
    m_height_value = random.choice(search_edit["m_height"])
    if m_height_value == 180:
      max_height = "180cm以上"
    else:
      max_height = f"{m_height_value}cm"
    max_height_select_box.send_keys(max_height)
  except NoSuchElementException:
    print("身長設定できません")
  time.sleep(0.5)
  # 体型
  body_type_labels = driver.find_elements(By.CLASS_NAME, "bbs_table_td-in2")[6].find_elements(By.TAG_NAME, "label")
  if skip_body_type:
    # チェック対象指定なし: 既にチェック済みのものがあれば外す
    # （native click はこの checkbox では効かないため JS click を使う）
    for label in body_type_labels:
      checkbox = label.find_element(By.TAG_NAME, "input")
      if checkbox.is_selected():
        human_click(driver, checkbox)
        time.sleep(0.3)
  else:
    for label in body_type_labels:
      if label.text.replace(" ", "") in search_edit["search_body_type"]:
        checkbox = label.find_element(By.TAG_NAME, "input")
        if not checkbox.is_selected():
          checkbox.click()
        time.sleep(0.5)
  # 年収
  annual_income_select_box = driver.find_element(By.ID, "sa1")
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", annual_income_select_box)
  annual_income_value = random.choice(search_edit["annual_income"])
  annual_income_select_box.send_keys(annual_income_value)
  time.sleep(0.5)

  print(f"検索条件: o_age={old_value} / m_height={m_height_value} / annual_income={annual_income_value}")

  # 検索順を 最新ログイン順 → 登録順 → 最新ログイン順 と切替えてリフレッシュを強制
  # （デフォルト最新ログイン順のままだと並び替えが反映されない事があるため）
  try:
    sort_select = driver.find_element(By.ID, "so1")
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", sort_select)
    Select(sort_select).select_by_value("3")  # 最新ログイン順
    time.sleep(random.uniform(1.0, 2.0))
    sort_select = driver.find_element(By.ID, "so1")
    Select(sort_select).select_by_value("2")  # 登録順
    time.sleep(random.uniform(1.0, 2.0))
    sort_select = driver.find_element(By.ID, "so1")
    Select(sort_select).select_by_value("3")  # 最新ログイン順に戻す（最終状態）
    time.sleep(0.5)
  except NoSuchElementException:
    print("検索順の設定ができません")

  # 検索ボタンを押す
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(0.5)
  driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(0.5)
  try:
    search_button = driver.find_element(By.ID, "image_button")
  except NoSuchElementException:
    search_button = driver.find_element(By.ID, "search1")
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", search_button)
  time.sleep(0.5)
  search_button.click()
  return True
def set_fst_mail(name, driver, fst_message, send_cnt, mail_img, iikamo_cnt, two_messages_flug, mail_info):
  wait = WebDriverWait(driver, 10)
  catch_warning_pop(name, driver)
  random_wait = random.uniform(3, 5)
  ng_words = ["業者", "通報"]
  search_edit = {
    "y_age": [18],
    "o_age": [28,29,30],
    "m_height": [165,170,175],
    "area_flug": 1,
    "search_target": ["プロフィール写真あり", "送信歴無し"],
    "exclude_words": ["不倫・浮気", "エロトーク・TELH", "SMパートナー", "写真・動画撮影", "同性愛", "アブノーマル"],
    "search_body_type": [ "スリム", "やや細め", "普通", "ふくよか", "太め" ],
    "annual_income":["200万円未満", "200万円以上〜400万円未満", ]
  }
  if not profile_search(driver, search_edit):
    return 0
  sent_cnt = 0
  iikamo_cnted = 0
  user_row_cnt = 0
  no_pr_area_cnt = 0
  # two_message_users = ["もんちー", "あつき"]
  two_message_users = []
  fm_user_list_scroll_cnt = 0
  try:
    while (sent_cnt < send_cnt) or (iikamo_cnted < iikamo_cnt):
      catch_warning_pop(name, driver)
      elements = driver.find_elements(By.CLASS_NAME, 'list')
      # ユーザーリスト結果表示その１
      if elements:
        print(f"プロフ制限あり")
        break
      # ユーザーリスト結果表示その２
      else:
        # print("# ユーザーリスト結果表示その２")
        elements = driver.find_elements(By.CLASS_NAME, 'profile_card')
        # user_name = driver.find_elements(By.CLASS_NAME, 'name')
        reload_cnt = 0
        while not len(elements):
          driver.refresh()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(3)
          elements = driver.find_elements(By.CLASS_NAME, 'name')
          reload_cnt += 1
          if reload_cnt == 2:
            return sent_cnt
        # https://pcmax.jp/mobile/profile_list.php?condition=690345149ea3c
        user_profile_list_url = driver.current_url
        while user_row_cnt >= len(elements):
          print("下までスクロールする")
          print(user_row_cnt)
          print(len(elements))
          driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(3)
          elements = driver.find_elements(By.CLASS_NAME, 'name')
          fm_user_list_scroll_cnt += 1
          if fm_user_list_scroll_cnt > 3:
            return sent_cnt
        driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", elements[user_row_cnt])
        exchange = elements[user_row_cnt].find_elements(By.CLASS_NAME, value="exchange")
        user_name_ele = elements[user_row_cnt].find_elements(By.CLASS_NAME, value="name")
        if len(user_name_ele):
          user_name = user_name_ele[0].text
        else:
          user_name = None
        while len(exchange):
          # print(f"やり取り有り　{user_name}")
          user_row_cnt += 1 
          if user_row_cnt >= len(elements):
            driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(2)
            elements = driver.find_elements(By.CLASS_NAME, 'profile_card')
          driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", elements[user_row_cnt])
          exchange = elements[user_row_cnt].find_elements(By.CLASS_NAME, value="exchange")    
          user_name_ele = elements[user_row_cnt].find_elements(By.CLASS_NAME, value="name")
          if len(user_name_ele):
            user_name = user_name_ele[0].text
          else:
            user_name = None
        if "linkleweb" in driver.current_url:
          user_info = elements[user_row_cnt].find_elements(By.CLASS_NAME, value="user_info")[0].text
        elif "pcmax" in driver.current_url:
          user_info = user_name
        user_area = elements[user_row_cnt].find_elements(By.CLASS_NAME, value="conf")[0].text.replace("登録地域", "")
        elements[user_row_cnt].find_element(By.CLASS_NAME, value="profile_link_btn").click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        catch_warning_pop(name, driver)
        # print(f"~~~~~ユーザー名:{user_info}  確認中...~~~~~~")
        if user_name is None:
          print(">>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>ユーザー名取得できずスキップします<<<<<<<<<<<<<<<<<<<<<<<<<<<<")
          func.send_mail(f"{name} ユーザー名取得できずスキップします")
          return sent_cnt
        try:
          pr_area = driver.find_element(By.CLASS_NAME, 'pr_area')
        except NoSuchElementException:
          print('正常に開けません スキップします')
          print(driver.current_url)
          print(f"user_row_cnt {user_row_cnt}  len(elements) {len(elements)}")
          driver.back()
          user_row_cnt += 1
          no_pr_area_cnt += 1
          if no_pr_area_cnt > 4:
            break
          continue
        ng_flag = False
        for ng_word in ng_words:
          if ng_word in pr_area.text:
            print(f'{user_name} 自己紹介文にNGワードが含まれていました')
            try:
              driver.find_element(By.CLASS_NAME, 'btn.discline').click()
              driver.find_element(By.ID, 'image_button2').click()
              time.sleep(2)
            except NoSuchElementException:
              pass
            user_row_cnt += 1
            profile_search(driver, search_edit)
            ng_flag = True
            break
        if ng_flag:
          continue
        time.sleep(1)
        iikamo_text = ""
        if not (sent_cnt < send_cnt):
          # type1 いいかも
          # type4 いいかもありがとう
          # type5 いいかもありがとう済み
          arleady_iikamo = driver.find_elements(By.CLASS_NAME, 'type5')
          iikamo = driver.find_elements(By.CLASS_NAME, 'type1')
          iikamo_arigatou = driver.find_elements(By.CLASS_NAME, 'type4')
          
          if len(arleady_iikamo):
            iikamo_text = f"いいかも済み"
            # print(f"いいかも済み  ユーザー名:{user_info} {user_area} ")
            user_row_cnt += 1
            driver.back()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(0.7)
            continue
          elif len(iikamo):
            iikamo[0].click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(0.7)
            iikamo_cnted += 1
            user_row_cnt += 1
            iikamo_text = f"いいかも"
            # print(f"いいかも  ユーザー名:{user_info} {user_area} {iikamo_cnted}件  ")
          elif len(iikamo_arigatou):
            iikamo_arigatou[0].click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(0.7)
            iikamo_cnted += 1
            user_row_cnt += 1
            iikamo_text = f"いいかもありがとう"
            # print(f"いいかもありがとう  ユーザー名:{user_info} {user_area} {iikamo_cnted}件  ")
          driver.back()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          driver.back()
        else:
          # 「送信歴有」がプロフ詳細に出ていれば既送信のためスキップ
          try:
            page_body_text = driver.find_element(By.TAG_NAME, "body").text
          except Exception:
            page_body_text = ""
          if "送信歴有" in page_body_text:
            print(f"{user_name} 送信歴有 → スキップ")
            time.sleep(random_wait)
            profile_search(driver, search_edit)
            user_row_cnt += 1
            continue
          # メモ「もふ」書き込みは一時的に無効化
          # driver.find_element(By.CLASS_NAME, 'memo_open').click()
          # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          # time.sleep(1)
          # driver.find_element(By.ID, 'memotxt').send_keys("もふ")
          # driver.find_element(By.ID, 'memo_send').click()
          # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          # time.sleep(1)
          prof_ditail_user_name = driver.find_element(By.CLASS_NAME, value="li_content")
          if user_name not in prof_ditail_user_name.text:
            print(">>>>>>>>>>>>>>>>>>>>>>>>>>>>>>>ユーザー名不一致のためスキップします<<<<<<<<<<<<<<<<<<<<<<<<<<<<")
            print(f"期待:{user_name}  取得:{prof_ditail_user_name.text}")
            func.send_mail(f"{name} ユーザー名不一致のためスキップします\n期待:{user_name}\n取得:{prof_ditail_user_name.text}")
            driver.back()
            user_row_cnt += 1
            continue
          text_area = driver.find_element(By.ID, value="mail_com")
          human_type(driver, text_area, fst_message.format(name=user_name))
          time.sleep(1)
          # まじ送信
          mile_point_text = driver.find_elements(By.CLASS_NAME, value="side_point_pcm_data")
          if len(mile_point_text):
            pattern = r'\d+'
            match = re.findall(pattern, mile_point_text[0].text)
            if int(match[0]) > 20:
              maji_soushin = True
            else:
              maji_soushin = False
          else:
            maji_soushin = False
          # マジ送信メンテナンス中フォールバック
          if maji_soushin and _is_maji_maintenance(driver):
            print(f"  [{name}] マジ送信メンテナンス中 → 通常送信に切替 (check_mail 初回)")
            maji_soushin = False
          time.sleep(random_wait)
          # mail_imgがあれば送付
          if mail_img:
            my_photo_element = driver.find_element(By.ID, "my_photo")
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
            select = Select(my_photo_element)
            for option in select.options:
              if mail_img in option.text:
                select.select_by_visible_text(option.text)
                time.sleep(0.4)
                break
            # driver.find_element(By.NAME, "preview").click()
            # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(0.3)
          now = datetime.now().strftime('%H:%M:%S')
          if maji_soushin:
            maji =  driver.find_element(By.ID, value="majiBtn")
            maji.click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            link_OK = driver.find_element(By.ID, value="link_OK")
            link_OK.click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')   
          else:
            driver.find_element(By.ID, 'send3').click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          if len(driver.find_elements(By.ID, value="mailform_box")):
            if "連続防止" in driver.find_elements(By.ID, value="mailform_box")[0].text:
              print("連続防止　待機中...")
              time.sleep(6)
              if maji_soushin:
                maji =  driver.find_element(By.ID, value="majiBtn")
                maji.click()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(1)
                link_OK = driver.find_element(By.ID, value="link_OK")
                link_OK.click()
              else:
                driver.find_element(By.ID, 'send3').click()
                wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
                time.sleep(1)
          catch_warning_pop(name, driver)
          if two_messages_flug:
            two_message_users.append(user_name)
          back2 = driver.find_element(By.ID, value="back2")
          human_click(driver, back2)
          sent_cnt += 1
          print(f"マジ送信{maji_soushin} {iikamo_text} ユーザー名:{user_info} {user_area} {sent_cnt}件送信  {now}")
          user_row_cnt += 1  
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(random_wait)
        driver.get(user_profile_list_url)
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
    if two_messages_flug:
      header = driver.find_element(By.ID, "header_box_under")
      links = header.find_elements(By.TAG_NAME, "a")
      for link in links:
        if "メッセージ" in link.text:
          link.click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          break
      inner = driver.find_elements(By.CLASS_NAME, "inner")
      a_btns = inner[0].find_elements(By.TAG_NAME, "a")
      for a_btn in a_btns:
        if "送信" in a_btn.text:
          a_btn.click() 
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          break
      for two_message_user in two_message_users:
        mail_details = driver.find_elements(By.CLASS_NAME, "mail_area")
        for mail_detail in mail_details:
          user_info = mail_detail.find_element(By.CLASS_NAME, "user_info")
          # print(f"~~~~~two_message_user:{two_message_user}~~~~~~")
          # print(f"user_info.text:{user_info.text}~~~~~~")
          # print(two_message_user in user_info.text)
          if two_message_user in user_info.text:
            # driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", user_info)
            mail_detail.find_element(By.TAG_NAME, "a").click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            # print(f"two_message_user 1stメールを送信します")
            # print(f"~~~~~ユーザー名:{two_message_user}  確認中...~~~~~~")
            # print(fst_message.format(name=two_message_user))
            user_name = two_message_user
            if user_name is None:
              print(f"<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<ユーザーネームが取得できていません {user_name}>>>>>>>>>>>>>>>>>>>>>>>")
              func.send_error(name, f"ユーザーネームが取得できていません {user_name}\n",                            )
              return user_name, check_first, check_second, check_more, gmail_condition, check_date
            if "name" in fst_message.format(name=user_name):
              print(f"ユーザー名が正しく反映されていません\n{user_name}\{fst_message.format(name=user_name)}")
              func.send_error(name, f"ユーザー名が正しく反映されていません\n{user_name}\{fst_message.format(name=user_name)}")          
              return user_name, check_first, check_second, check_more, gmail_condition, check_date
            text_area = driver.find_element(By.ID, value="mdc")
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
            human_type(driver, text_area, fst_message.format(name=user_name))
            time.sleep(1)
            text_area_value = text_area.get_attribute("value")
            t_a_v_cnt = 0
            while not text_area_value:
              t_a_v_cnt += 1
              time.sleep(2)
              text_area_value = text_area.get_attribute("value")
              if t_a_v_cnt == 5:
                print("テキストエリアにfst_message入力できません")
                break
            if mail_img:
              my_photo_element = driver.find_element(By.ID, "my_photo")
              driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
              select = Select(my_photo_element)
              for option in select.options:
                if mail_img in option.text:
                  select.select_by_visible_text(option.text)
                  time.sleep(0.7)
                  break
            driver.find_element(By.ID, "send_n").click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            mailform_box = driver.find_elements(By.ID, value="mailform_box")
            if len(mailform_box):
              if "連続防止" in mailform_box[0].text:
                print("連続防止　待機中...")
                time.sleep(7)
                text_area = driver.find_element(By.ID, value="mdc")
                human_type(driver, text_area, fst_message.format(name=user_name))
                time.sleep(1)
                if mail_img:
                  my_photo_element = driver.find_element(By.ID, "my_photo")
                  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
                  select = Select(my_photo_element)
                  for option in select.options:
                    if mail_img in option.text:
                      select.select_by_visible_text(option.text)
                      time.sleep(0.7)
                      break
                driver.find_element(By.ID, "send_n").click()
                time.sleep(1)
            if driver.find_elements(By.CLASS_NAME, "banned-word"):
              time.sleep(6)
              driver.find_element(By.ID, "send_n").click()
            print(f"{user_name}にtwo_m用の1stメールを送信しました")
            catch_warning_pop(name, driver)
            if "pcmax" in driver.current_url: 
              driver.get("https://pcmax.jp/mobile/mail_recive_send_list.php")
            elif "linkleweb" in driver.current_url:
              driver.get("https://linkleweb.jp/mobile/mail_recive_send_list.php")
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            mail_details = driver.find_elements(By.CLASS_NAME, "mail_area")  
            break       
  except: 
    print("fst送信のエラー")
    traceback.print_exc()
  finally:
    return sent_cnt
  
def check_top_image(name,driver):
  wait = WebDriverWait(driver, 10)
  if "pcmax" in driver.current_url:
    driver.get("https://pcmax.jp/pcm/member.php")
  elif "linkleweb" in driver.current_url:
    driver.get("https://linkleweb.jp/pcm/member.php")
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1)
  catch_warning_pop(name, driver)
  profile_photo = driver.find_elements(By.CLASS_NAME, 'profile_photo')
  if len(profile_photo):
    top_image_back_ground = profile_photo[0].value_of_css_property("background-image")
    if "no-image" in top_image_back_ground:
      return True
  return False

# Anthropic クレジット切れ検出時の通知メールを 1 プロセス 1 回に抑制するフラグ
_anthropic_credit_low_notified = False

_EMOJI_AND_NOISE = re.compile(
  "["
  "\U0001F300-\U0001FAFF"   # 絵文字メインブロック (😊🌸🐰 など)
  "\U00002600-\U000027BF"   # 記号 (♡ ♪ ☺ ♀ ♂ ✨ など)
  "\U0001F900-\U0001F9FF"   # 補助絵文字 (🙇 🙏 等)
  "\U0001F3FB-\U0001F3FF"   # 肌色修飾子 (👍🏻 など)
  "‍"                  # ZWJ (絵文字結合)
  "︎️"            # 異体字セレクタ VS15/VS16
  "]+",
  flags=re.UNICODE,
)


def _strip_emoji(text):
  """絵文字・記号・ZWJ・異体字セレクタ・肌色修飾子を全除去（文字列比較の揺らぎ吸収用）。"""
  if not text:
    return ""
  return _EMOJI_AND_NOISE.sub("", text)


# Cyrillic / Greek の Latin 同形文字を ASCII にまるめる対応表
# (PCMAX が送信時に Cyrillic М→Latin M 等に変換するため)
_LOOKALIKE_TO_ASCII = str.maketrans({
  # --- Cyrillic uppercase → Latin ---
  "А": "A", "В": "B", "С": "C", "Е": "E", "Н": "H",
  "І": "I", "Ј": "J", "К": "K", "М": "M", "О": "O",
  "Р": "P", "Ѕ": "S", "Т": "T", "У": "Y", "Х": "X",
  # --- Cyrillic lowercase → Latin ---
  "а": "a", "е": "e", "о": "o", "р": "p", "с": "c",
  "у": "y", "х": "x", "ј": "j",
  # --- Greek uppercase → Latin ---
  "Α": "A", "Β": "B", "Ε": "E", "Ζ": "Z", "Η": "H",
  "Ι": "I", "Κ": "K", "Μ": "M", "Ν": "N", "Ο": "O",
  "Ρ": "P", "Τ": "T", "Υ": "Y", "Χ": "X",
  # --- Greek lowercase → Latin ---
  "α": "a", "β": "b", "ε": "e", "ι": "i", "κ": "k",
  "μ": "m", "ν": "v", "ο": "o", "ρ": "p", "τ": "t",
  "υ": "u", "χ": "x", "ω": "w",
})


def _normalize_lookalike(text):
  """Cyrillic/Greek の Latin 同形文字を Latin にまるめる。"""
  if not text:
    return ""
  return text.translate(_LOOKALIKE_TO_ASCII)


def _normalize_for_match(text):
  """文字列比較のための統合正規化: NFKC + 改行/空白除去 + 絵文字剥離 + 同形文字統一。"""
  return _normalize_lookalike(_strip_emoji(func.normalize_text(text)))


def _is_transient_api_error(err):
  """Anthropic API の一時エラー (529 overloaded / 429 rate limit / 5xx / 接続断) か判定。
  一時エラーは時間を置けば直るので通知メール対象外にする。"""
  try:
    import anthropic
    if isinstance(err, (anthropic.APIConnectionError, anthropic.RateLimitError)):
      return True
    if isinstance(err, anthropic.APIStatusError):
      return err.status_code >= 500 or err.status_code == 429
  except Exception:
    pass
  # 型判定できない場合はメッセージで判定
  err_text = str(err).lower()
  return any(kw in err_text for kw in ["overloaded", "rate limit", "529", "connection error", "timed out", "timeout"])


# --- 日本語で難読化されたメールアドレスの復元 -----------------------------
# 「じーめーる あっとまーく abc どっと こむ」のような表記を機械的に戻す。
# AI(Claude) に投げていた変換ルールをそのまま実装したもの。
# 置換は長い表記から順に当てる（「あっとまーく」より先に「あっと」が
# 当たると壊れるため、辞書の順序に意味がある）。
_EMAIL_OBFUSCATION_RULES = [
  # @ 系
  ("あっとまーく", "@"), ("アットマーク", "@"), ("あっとマーク", "@"),
  ("アットまーく", "@"), ("＠", "@"), ("あっと", "@"), ("アット", "@"),
  # . 系
  # ※「。」は変換しない。句点がローカル部に混入して
  #   「。test@example.com」→「.test@example.com」のように壊れるため。
  ("どっと", "."), ("ドット", "."), ("．", "."),
  # ドメイン名
  ("じーめーる", "gmail"), ("ジーメール", "gmail"), ("ｇメール", "gmail"),
  ("Gメール", "gmail"), ("gメール", "gmail"),
  ("ヤフー", "yahoo"), ("やほー", "yahoo"), ("やふー", "yahoo"),
  ("ドコモ", "docomo"), ("どこも", "docomo"),
  ("あいくらうど", "icloud"), ("アイクラウド", "icloud"),
  ("あうとるっく", "outlook"), ("アウトルック", "outlook"),
  ("えーゆー", "au"), ("ソフトバンク", "softbank"),
  ("ヤフージャパン", "yahoo.co.jp"),
  # TLD
  ("こむ", "com"), ("コム", "com"),
  ("ねっと", "net"), ("ネット", "net"),
  ("じぇーぴー", "jp"), ("ジェーピー", "jp"),
  ("しーおー", "co"), ("シーオー", "co"),
  ("おあるじー", "org"), ("オアルジー", "org"),
]

# 全角英数字 → 半角
_ZEN2HAN = str.maketrans(
  "ａｂｃｄｅｆｇｈｉｊｋｌｍｎｏｐｑｒｓｔｕｖｗｘｙｚ"
  "ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ"
  "０１２３４５６７８９－＿",
  "abcdefghijklmnopqrstuvwxyz"
  "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
  "0123456789-_",
)

_EMAIL_RE = re.compile(r'[a-zA-Z0-9_.+\-]+@[a-zA-Z0-9\-]+\.[a-zA-Z0-9\-.]{1,}')

# 日本のアドレスで「.jp」の手前に来る第2レベル（yahoo.co.jp / docomo.ne.jp など）。
# アドレスがここで終わっているのは「yahoo.co.ｊｐ」の全角部分や「じぇーぴー」、
# 改行の手前までしか拾えていないため。そのまま送ると別のドメイン宛てになり、
# Gmail にも弾かれる（2026-11-26 に「topmax-1103@yahoo.co.」で送信失敗）。
_JP_SECOND_LEVEL = {"co", "ne", "or", "ac", "ad", "go", "ed", "gr", "lg"}


def is_complete_email(addr):
  """送ってよい形のアドレスか（ドメインが途中で切れていないか）を判定する。

  ローカル部（@ の前）は見ない。docomo などの古いアドレスは「..」や「.@」を
  含むことがあり、そこで弾くと正しいアドレスまで送れなくなるため。
  """
  if not addr or addr.count("@") != 1:
    return False
  local, domain = addr.split("@")
  labels = domain.split(".")
  if not local or len(labels) < 2 or any(not lb for lb in labels):
    return False
  tld = labels[-1].lower()
  if not re.fullmatch(r"[a-z]{2,}", tld):
    return False
  return tld not in _JP_SECOND_LEVEL


def split_email_candidates(candidates):
  """抜き出した候補を (送ってよいアドレス, 途中で切れているもの) に分ける。

  文末の「。」代わりの「.」は落としてから判定する（abc@gmail.com. → abc@gmail.com）。
  """
  valid, incomplete = [], []
  for c in candidates:
    e = c.rstrip(".-")
    if is_complete_email(e):
      if e not in valid:
        valid.append(e)
    elif c not in incomplete:
      incomplete.append(c)
  return valid, incomplete
# 「@」の前後が改行・空白で分断されているケースを繋ぐ用
_EMAIL_LOOSE_RE = re.compile(
  r'([a-zA-Z0-9_.+\-]+)\s*@\s*([a-zA-Z0-9\-]+(?:\s*\.\s*[a-zA-Z0-9\-]+)+)')


def extract_emails_rule_based(text):
  """日本語難読化を含むテキストからメールアドレスを抽出する（API 不要）。

  AI に投げていた変換ルールを機械的に実装したもの。
  戻り値: 重複を除いたメールアドレスのリスト（見つからなければ空）
  """
  if not text or not text.strip():
    return []
  s = text.translate(_ZEN2HAN)
  for jp, en in _EMAIL_OBFUSCATION_RULES:
    s = s.replace(jp, en)

  found = []
  # 1) まず素直に拾う
  found.extend(_EMAIL_RE.findall(s))
  # 2) 空白・改行で分断されたものを繋いで拾う
  for local, domain in _EMAIL_LOOSE_RE.findall(s):
    domain_compact = re.sub(r'\s+', '', domain)
    cand = local + "@" + domain_compact
    if _EMAIL_RE.fullmatch(cand):
      found.append(cand)
  # 3) 「@」や「.」の周囲だけでなく、全空白を詰めた版でも拾う
  #    （「abc @ gmail . com」のように全体が分断されている場合）
  compact = re.sub(r'\s+', '', s)
  found.extend(_EMAIL_RE.findall(compact))

  out = []
  for e in found:
    e = e.strip('.-_+')         # 前後に残った区切り記号を落とす
    if len(e) > 254 or "@" not in e:
      continue
    # 途中で切れた候補（yahoo.co など）は先に捨てる。残すと下の絞り込みで
    # 正しい yahoo.co.jp の方が「yahoo.co の続き」とみなされて消える。
    if not is_complete_email(e):
      continue
    if e not in out:
      out.append(e)
  # 空白を詰めた版が「正しい候補 + 余計な続き」になることがあるので
  # (例: hanako@docomo.net と hanako@docomo.netjp)、
  # 他の候補を先頭に含むだけの長い候補は捨てる
  return [e for e in out if not any(o != e and e.startswith(o) for o in out)]

def check_mail(name, driver, login_id, login_pass, gmail_address, gmail_password,
               fst_message, return_foot_message, mail_img, second_message, condition_message, confirmation_mail,
               mail_info, chara_prompt):
  mailserver_address = mail_info[1]
  mailserver_password = mail_info[2]
  receiving_address = mail_info[0]
  check_date = None
  catch_warning_pop(name, driver)
  wait = WebDriverWait(driver, 10)
  new_message_flag = get_header_menu(driver, "メッセージ")
  if not new_message_flag:
    # header_box_under = driver.find_element(By.ID, "header_box_under")
    # header_box_under.find_element(By.TAG_NAME, "a").click()
    # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    return [],0,0,0,0, None
  check_first = 0
  check_second = 0
  check_more = 0
  gmail_condition = 0
  user_name = None
  # ページ構成が想定と違う(警告画面・読み込み途中など)と inner が無く、
  # [0] で IndexError になって呼び出し元まで落ちていたので存在を確認する
  inner_els = driver.find_elements(By.CLASS_NAME, "inner")
  if not inner_els:
    print(f"{name} メールチェック: inner 要素が見つかりません（URL: {driver.current_url}）")
    return [], check_first, check_second, check_more, gmail_condition, None
  innner1_a_tags = inner_els[0].find_elements(By.TAG_NAME, "a")
  if "linkleweb" in driver.current_url:
    for a_tag in innner1_a_tags:
      if "未読" in a_tag.text:
        # print("✅ 未読リストをクリックしますlinkleweb")
        a_tag.click()
        break
  elif "pcmax" in driver.current_url:
    # print("✅ 未読リストをクリックしますpcmax")
    not_yet = driver.find_element(By.CLASS_NAME, "not_yet").find_element(By.TAG_NAME, "a")
    not_yet.click()
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1)
  while True:
    catch_warning_pop(name, driver)
    user_div_list = driver.find_elements(By.CSS_SELECTOR, ".mail_area.clearfix")
    # print(len(user_div_list))
    if not user_div_list:
      break
    # ４分経過しているか
    arrival_date = user_div_list[-1].find_elements(By.CLASS_NAME, value="time")
    date_numbers = re.findall(r'\d+', arrival_date[0].text)
    # datetime型を作成
    current_year = datetime.now().year
    arrival_datetime = datetime(current_year, int(date_numbers[0]), int(date_numbers[1]), int(date_numbers[2]), int(date_numbers[3]),)
    check_date = arrival_datetime
    now = datetime.today()
    elapsed_time = now - arrival_datetime
    user_name = user_div_list[-1].find_element(By.CLASS_NAME, value="user_info").text

    print(f"メール到着からの経過時間{elapsed_time}")
    # if True:
    if elapsed_time >= timedelta(minutes=4):
      print("4分以上経過しています。")
      # 年齢チェック
      # match = re.search(r'(\d+)歳', user_name)
      # if match:
      #   age = int(match.group(1))
      #   print(age)
      #   if age < 18 or age > 40:
      #     chat_ai_flug = True
      #   else:
      #     chat_ai_flug = False
      chat_ai_flug = False
      print(f"{user_name}さんに返信します")
      user_div_list[-1].find_element(By.TAG_NAME, "a").click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      if "/mobile/mail_recive_list.php" in driver.current_url:
        print("受信箱URLです")
        user_div_list = driver.find_elements(By.CSS_SELECTOR, ".mail_area.clearfix")
        print(len(user_div_list))
        user_div_list[-1].find_element(By.TAG_NAME, "a").click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
      if "pcmax" in driver.current_url:
        try:
          # やり取りを全てみるボタンをクリック
          btn2 = driver.find_element(By.CLASS_NAME, "btn2")
          btn2.click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(0.5)
        except NoSuchElementException:
          img_path = None
          img_path = f"{name}_btn2_none.png"
          driver.save_screenshot(img_path)
          title = "btn2が見つかりません"
          text = f"{driver.current_url}"   
          # メール送信
          if mail_info:
            func.send_mail(text, mail_info, title, img_path)
          print("btn2が見つかりません")
          return [user_name], check_first, check_second, check_more, gmail_condition, check_date
      try:
        # user_name = driver.find_element(By.CLASS_NAME, "user_name").text
        user_name = driver.find_element(By.CLASS_NAME, "title").find_element(By.TAG_NAME, "a").text
      except Exception as e:
        print(f"{name}: 新着チェック　　ユーザー名取得できません\n {e}")
        func.send_error(f"{name} ユーザー名取得できません\n{traceback.format_exc()}")
        return [user_name], check_first, check_second, check_more, gmail_condition, check_date
      sent_by_me = driver.find_elements(By.CSS_SELECTOR, ".fukidasi.right.right_balloon")
      # 「いいかも!ありがとう」自動メッセージはカウントから除外（実質的な fst/rf 送信ではないため）
      # NFKC 後は全角 ！ → 半角 ! になるため半角形で判定
      auto_thanks_cnt = sum(
        1 for m in sent_by_me
        if "いいかも!ありがとう" in func.normalize_text(m.text)
      )
      effective_sent_len = len(sent_by_me) - auto_thanks_cnt
      received_elems = driver.find_elements(By.CSS_SELECTOR, ".message-body.fukidasi.left.left_balloon")
      email_list = None
      email_pattern = r'[a-zA-Z0-9_.+\-]+@[a-zA-Z0-9\-]+\.[a-zA-Z0-9\-.]+'
      # 受信メッセージを全て結合してから抽出する（email_list は履歴含めて拾う）
      # ただし received_mail は「最新メッセージのみ」に絞る（icloud 判定等が過去履歴に反応して再発火するのを防ぐ）
      all_received_text = ""
      last_message_text = ""
      for received_elem in received_elems:
        txt = received_elem.text
        if txt:
          all_received_text += txt + "\n"
          last_message_text = txt
      received_mail = last_message_text  # 後方互換 (キーワードチェックは最新メッセージのみ)
      # 全角の英数字・記号を半角にしてから拾う（「yahoo.co.ｊｐ」が「yahoo.co.」で切れないように）
      normalized_text = unicodedata.normalize("NFKC", all_received_text)
      normalized_text = normalized_text.replace("あっとまーく", "@").replace("アットマーク", "@")
      # 途中で切れたアドレス（yahoo.co. など）は送らない。重複も除く（順序維持）
      email_list, incomplete_emails = split_email_candidates(re.findall(email_pattern, normalized_text))
      # regex で取れなかった場合はルールベースで再挑戦（結合済みの全文に対して）
      # 途中で切れた候補しか無かった場合も、改行で分かれた「co.\njp」や
      # 「じぇーぴー」をここで繋げられることがある
      # 「じーめーる あっとまーく …」のような日本語難読化を機械的に戻す。
      # 以前は Claude API に投げていたが、変換が全て機械的な置換で済むため
      # API 不要にした（クレジット切れで抽出できなくなる問題も解消）。
      if not email_list and all_received_text.strip():
        rule_emails = extract_emails_rule_based(all_received_text)
        if rule_emails:
          print(f"  [{name}] regex miss → ルールベースでメアド抽出成功: {rule_emails}")
          email_list = rule_emails
      if email_list:
        incomplete_emails = []
      # 過去に icloud 返信フォールバック (「ブロックされちゃって」) を送信済みか（再送防止）
      already_sent_icloud_response = any(
        "ブロックされちゃって" in (m.text or "")
        for m in sent_by_me
      )
      # 過去に confirmation_mail (メアド送信の確認メッセージ) を送信済みか。
      # email_list は履歴全文から抽出するため、相手が返信するたびに同じメアドが
      # 再検出される。相手メモのマーカーだけに頼ると、メモ登録が失敗したときに
      # アドレス内1stメールを何度も送ってしまうので、サイト上の送信履歴でも判定する。
      already_sent_confirmation = False
      if confirmation_mail:
        _conf_key = func.normalize_text(confirmation_mail)[:20]
        if _conf_key:
          already_sent_confirmation = any(
            _conf_key in func.normalize_text(m.text or "")
            for m in sent_by_me
          )
      # print(f"~sent_by_me~ {len(sent_by_me)}")
      # DEBUG
      # if True:
      time.sleep(1)
      catch_warning_pop(name, driver)
      if incomplete_emails:
        # アドレスが途中までしか読めなかった。送らずに人に知らせる。
        # 2通目の送信・確認メッセージ・見ちゃいや登録もしない
        # （確認メッセージは「送りました」と伝える文なので、送っていないのに出すと嘘になる。
        #   見ちゃいやにすると人が対応するときに相手を探しにくい）。
        print(f"{name} {user_name} メアドが途中で切れているため送信しません: {incomplete_emails}")
        if mail_info:
          try:
            func.send_mail(
              f"{name}pcmax,{login_id}:{login_pass}\n{user_name}\n"
              f"【メールアドレスが途中までしか読み取れないため、アドレス内1stメールは送っていません】\n"
              f"読み取れた部分: {', '.join(incomplete_emails)}\n\n"
              f"相手のメッセージ:\n{received_mail}",
              mail_info,
              f"PCMAX メアド不完全 {name}",
            )
          except Exception as e:
            print(f"{name} メアド不完全の通知メール送信に失敗: {type(e).__name__}: {e}")
      elif email_list:
        # 見ちゃいや
        if "linkleweb" in driver.current_url:
          add_btns = driver.find_elements(By.CLASS_NAME, "add_btn")
          for add_btn in add_btns:
            if "見ちゃいや" in add_btn.text:
              add_btn.click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
              image_button2 = driver.find_elements(By.ID, "image_button2")
              if len(image_button2):
                image_button2[0].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
              driver.back()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
              driver.back()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
              break
        elif "pcmax" in driver.current_url:
          # やり取り全表示画面には #icon_menu が無いので、一度メール詳細画面に戻る
          driver.back()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          nolook_a = driver.find_elements(By.CSS_SELECTOR, "#icon_menu a[href*='nolook_add.php']")
          if nolook_a:
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", nolook_a[0])
            nolook_a[0].click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            image_button2 = driver.find_elements(By.ID, "image_button2")
            if len(image_button2):
              image_button2[0].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1)
            print(f"{user_name}を見ちゃいや登録")
            driver.back()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            driver.back()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
        # print(f"メールアドレスが見つかりました: {email_list}")
        # 相手メモを確認（「メアド送信あり」マーカーがあれば condition_message 送信済み）
        partner_memo = _read_partner_memo(driver)
        if "icloud" in received_mail:
          if already_sent_icloud_response:
            # 既に icloud 返信は送信済み → 再送スキップ
            print(f"{name} {user_name} icloud 返信は既に送信済み、再送スキップ")
          else:
            # print("icloudが含まれています")
            icloud_text = "メール送ったんですけど、ブロックされちゃって届かないのでこちらのアドレスにお名前添えて送ってもらえますか？\n" + gmail_address
            try:
              text_area = driver.find_element(By.ID, value="mdc")
              driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
              human_type(driver, text_area, icloud_text)
              time.sleep(4)
              driver.find_element(By.ID, "send_n").click()
              if driver.find_elements(By.CLASS_NAME, "banned-word"):
                time.sleep(6)
                driver.find_element(By.ID, "send_n").click()
              check_more += 1
              print(f"{user_name}にicloud.com返信メールを送信しました")
            except Exception:
              print(f"{name} {user_name} icloud.com返信メールの送信に失敗しました")
              error = traceback.format_exc()
              traceback.print_exc()
              print(f"user_name:{user_name}  user_address:{email_list}  gmail_address:{gmail_address}  gmail_password:{gmail_password}")
              print(icloud_text)
              func.send_error(name, f"icloud.com返信メールの送信に失敗しました\nuser_name:{user_name}\nuser_address:{email_list}\ngmail_address:{gmail_address}\ngmail_password:{gmail_password}\n\n{error}",
                                    )
        elif already_sent_icloud_response:
          # 過去に icloud 返信を送っている＝進行中の icloud 交換 → 条件メール再送信をスキップ
          print(f"{name} {user_name} icloud 交換中のため condition_message 再送スキップ")
        elif MAIL_SENT_MEMO_MARKER in partner_memo:
          # 相手メモに「メアド送信あり」マーカー → 過去に condition_message 送信済みなので再送しない
          print(f"{name} {user_name} メモ「{MAIL_SENT_MEMO_MARKER}」検出 → condition_message 再送スキップ")
        elif already_sent_confirmation:
          # 確認メッセージを既に送っている＝アドレス内1stメールは送信済み。
          # (メモ登録が失敗していてもここで止まる)
          print(f"{name} {user_name} 確認メッセージ送信済み → condition_message 再送スキップ")
        else:
          sent_condition = False
          for user_address in email_list:
            user_address = func.normalize_text(user_address)
            site = "リンクル(PCMAX)"
            try:
              send_text =condition_message.format(name=user_name)
              func.send_conditional(user_name, user_address, gmail_address, gmail_password, send_text, site)
              print(f"{user_name}にアドレス内1stメールを送信しました")
              gmail_condition += 1
              sent_condition = True
            except Exception:
              print(f"{name} アドレス内1stメールの送信に失敗しました")
              error = traceback.format_exc()
              traceback.print_exc()
              print(f"user_address:{user_address}  gmail_address:{gmail_address} gmail_password:{gmail_password}")
              print(condition_message.format(name=user_name))
              func.send_error(name, f"アドレス内1stメールの送信に失敗しました\n{user_address}\n {gmail_address}\n {gmail_password}\n\n{error}",
                                    )
          # 送信成功したら相手メモに「メアド送信あり」を書き込み（再送防止マーカー）
          if sent_condition:
            partner_uid = _get_partner_uid(driver)
            if partner_uid:
              new_memo = f"{partner_memo}　{MAIL_SENT_MEMO_MARKER}" if partner_memo else MAIL_SENT_MEMO_MARKER
              if _register_partner_memo(driver, partner_uid, new_memo):
                print(f"{name} {user_name} メモに「{MAIL_SENT_MEMO_MARKER}」を登録しました")
            else:
              print(f"{name} {user_name} user_id 取得不可のためメモ登録スキップ")
          if confirmation_mail:
            try:
              text_area = driver.find_element(By.ID, value="mdc")
              driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
              human_type(driver, text_area, confirmation_mail)
              text_area_value = text_area.get_attribute("value")
              t_a_v_cnt = 0
              # print(text_area_value)
              while not text_area_value:
                t_a_v_cnt += 1
                time.sleep(2)
                text_area_value = text_area.get_attribute("value")
                if t_a_v_cnt == 5:
                  print("テキストエリアにconfirmation_mail入力できません")
                  break
              time.sleep(3)
              driver.find_element(By.ID, "send_n").click()
              time.sleep(7)
              if driver.find_elements(By.CLASS_NAME, "banned-word"):
                time.sleep(6)
                driver.find_element(By.ID, "send_n").click()
              driver.back()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1.5) 
            except Exception:
              pass
          catch_warning_pop(name, driver)
          # みちゃいや
          if "pcmax" in driver.current_url:
            driver.back()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(0.5) 
            icon_menu = driver.find_elements(By.ID, "icon_menu")
            if not len(icon_menu):
              print("icon_menuが見つかりません")
              # screenshot_path = f"{name}_icon_menu_none.png"
              # driver.save_screenshot(screenshot_path)
              # title = "icon_menuが見つかりません"
              # text = f"{driver.current_url}"   
              # # メール送信  
              # if mail_info:
              #   func.send_mail(text, mail_info, title, screenshot_path)
            else:
              driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", icon_menu[0])
              icon_menu[0].find_elements(By.TAG_NAME, "a")[-1].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(0.5) 
              image_button2 = driver.find_elements(By.ID, "image_button2")
              if len(image_button2):
                image_button2[0].click()
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(0.5) 
              wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
              time.sleep(1.5) 
            catch_warning_pop(name, driver)
      elif chat_ai_flug:
        if False:
        # if chara_prompt:
          history = []
          male_history = []
          # right_balloon キャラ
          # left_baloon ユーザー
          message__blocks = driver.find_elements(By.CLASS_NAME, value="bggray")
          for message__block in message__blocks:
            femail_flug = message__block.find_elements(By.CLASS_NAME, value="right_balloon") 
            if len(femail_flug):
              history.append({"role": "model", "text": femail_flug[0].text})
            mail_flug = message__block.find_elements(By.CLASS_NAME, value="left_balloon") 
            if len(mail_flug):
              history.append({"role": "user", "text": mail_flug[0].text})
              male_history.append(mail_flug[0].text)
          if not male_history:
            user_input = None
          else:
            user_input = male_history[-1]
          print("AIチャット返信処理を開始します")
          ai_response, all_history = func.chat_ai(name, chara_prompt, history, fst_message, user_input) 
          if ai_response is None:
            print("Gemini制限中のため返信しません")
            return
          text_area = driver.find_element(By.ID, value="mdc")
          driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
          human_type(driver, text_area, ai_response)
          time.sleep(1)
          text_area_value = text_area.get_attribute("value")
          t_a_v_cnt = 0
          while not text_area_value:
            t_a_v_cnt += 1
            time.sleep(2)
            text_area_value = text_area.get_attribute("value")
            if t_a_v_cnt == 5:
              print("テキストエリアに入力できません")
              break
          driver.find_element(By.ID, "send_n").click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          mailform_box = driver.find_elements(By.ID, value="mailform_box")
          if len(mailform_box):
            if "連続防止" in mailform_box[0].text:
              print("連続防止　待機中...")
              time.sleep(7)
              text_area = driver.find_element(By.ID, value="mdc")
              human_type(driver, text_area, fst_message.format(name=user_name))
              time.sleep(1)
              if mail_img:
                my_photo_element = driver.find_element(By.ID, "my_photo")
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
                select = Select(my_photo_element)
                for option in select.options:
                  if mail_img in option.text:
                    select.select_by_visible_text(option.text)
                    time.sleep(0.7)
                    break
              driver.find_element(By.ID, "send_n").click()
              time.sleep(1)
          if driver.find_elements(By.CLASS_NAME, "banned-word"):
            time.sleep(6)
            driver.find_element(By.ID, "send_n").click()
          check_first += 1
          print(f"{user_name}にチャットAIを送信しました")
          catch_warning_pop(name, driver)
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
          # 2通目以降のやり取りは通知メールを送らない（件数が多く不要なため）。
          # レポート用の check_more だけ数える。
          print(f"やり取り中（通知メールは送信しません）: {user_name}")
          check_more += 1
          try:
            driver.find_element(By.CSS_SELECTOR, ".icon.no_look").find_element(By.XPATH, "..").click()
            time.sleep(1)
            driver.find_element(By.ID, "image_button2").click()
          except Exception:
            pass
      elif effective_sent_len == 0:
        try:
          if "送信はできません" in driver.find_element(By.CLASS_NAME, "bluebtn_no").text:
            print("ユーザーが退会している可能性があります")
        except Exception:
          pass
        # print('1stメールをユーザー名:{user_name}に送信します')
        # print(fst_message.format(name=user_name))
        if user_name is None:
          print(f"<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<ユーザーネームが取得できていません {user_name}>>>>>>>>>>>>>>>>>>>>>>>")
          func.send_error(name, f"ユーザーネームが取得できていません {user_name}\n",                            )
          return [user_name], check_first, check_second, check_more, gmail_condition, check_date
        if "name" in fst_message.format(name=user_name):
          print(f"ユーザー名が正しく反映されていません\n{user_name}\{fst_message.format(name=user_name)}")
          func.send_error(name, f"ユーザー名が正しく反映されていません\n{user_name}\{fst_message.format(name=user_name)}")          
          return [user_name], check_first, check_second, check_more, gmail_condition, check_date
        
        # print(len(sent_by_me))
        # メモ「もふ」書き込みは一時的に無効化
        # driver.find_element(By.CLASS_NAME, 'memo_open').click()
        # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        # time.sleep(1)
        # driver.find_element(By.ID, 'memotxt').send_keys("もふ")
        # time.sleep(0.5)
        # driver.find_element(By.ID, 'memo_send').click()
        # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        # time.sleep(1)
        text_area = driver.find_element(By.ID, value="mdc")
        driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
        
        human_type(driver, text_area, fst_message.format(name=user_name))
        time.sleep(1)
        text_area_value = text_area.get_attribute("value")
        t_a_v_cnt = 0
        while not text_area_value:
          t_a_v_cnt += 1
          time.sleep(2)
          text_area_value = text_area.get_attribute("value")
          if t_a_v_cnt == 5:
            print("テキストエリアにfst_message入力できません")
            break
        if mail_img:
          my_photo_element = driver.find_element(By.ID, "my_photo")
          driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
          select = Select(my_photo_element)
          for option in select.options:
            if mail_img in option.text:
              select.select_by_visible_text(option.text)
              time.sleep(0.7)
              break
        driver.find_element(By.ID, "send_n").click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        mailform_box = driver.find_elements(By.ID, value="mailform_box")
        if len(mailform_box):
          if "連続防止" in mailform_box[0].text:
            print("連続防止　待機中...")
            time.sleep(7)
            text_area = driver.find_element(By.ID, value="mdc")
            human_type(driver, text_area, fst_message.format(name=user_name))
            time.sleep(1)
            if mail_img:
              my_photo_element = driver.find_element(By.ID, "my_photo")
              driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
              select = Select(my_photo_element)
              for option in select.options:
                if mail_img in option.text:
                  select.select_by_visible_text(option.text)
                  time.sleep(0.7)
                  break
            driver.find_element(By.ID, "send_n").click()
            time.sleep(1)
        if driver.find_elements(By.CLASS_NAME, "banned-word"):
          time.sleep(6)
          driver.find_element(By.ID, "send_n").click()
        check_first += 1
        print(f"{user_name}に1stメールを送信しました")
        catch_warning_pop(name, driver)
      elif effective_sent_len == 1:
        try:
          if "送信はできません" in driver.find_element(By.CLASS_NAME, "bluebtn_no").text:
            print("ユーザーが退会している可能性があります")
        except Exception:
          pass
        # effective=1 → 既に fst/rf 1通送信済み → second_message を送る
        text_area = driver.find_element(By.ID, value="mdc")
        driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
        time.sleep(1)
        human_type(driver, text_area, second_message)
        t_a_v_cnt = 0
        text_area_value = text_area.get_attribute("value")
        while not text_area_value:
          t_a_v_cnt += 1
          time.sleep(2)
          text_area_value = text_area.get_attribute("value")
          if t_a_v_cnt == 5:
            print("テキストエリアにsecond_message入力できません")
            break
        driver.find_element(By.ID, "send_n").click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        if driver.find_elements(By.CLASS_NAME, "banned-word"):
          time.sleep(6)
          driver.find_element(By.ID, "send_n").click()
        catch_warning_pop(name, driver)
        mailform_box = driver.find_elements(By.ID, value="mailform_box")
        if len(mailform_box):
          if "連続防止" in mailform_box[0].text:
            print("連続防止　待機中...")
            time.sleep(7)
            text_area = driver.find_element(By.ID, value="mdc")
            human_type(driver, text_area, second_message)
            time.sleep(1)
            driver.find_element(By.ID, "send_n").click()
            time.sleep(1)
        print(f"{user_name}に2ndメールを送信しました")
        check_second += 1
      elif effective_sent_len >= 2:
        # 直近に送ったメッセージが fst / 足跡返し (rf) だった場合は second_message を送る
        # 絵文字/顔文字/同形文字 (Cyrillic М ↔ Latin M 等) の差を吸収して比較
        last_sent_text = _normalize_for_match(sent_by_me[-1].text) if sent_by_me else ""
        fst_last = _normalize_for_match(fst_message.format(name=user_name)) in last_sent_text
        rf_last = _normalize_for_match(return_foot_message.format(name=user_name)) in last_sent_text
        if fst_last or rf_last:
          kind = "fst" if fst_last else "rf"
          print(f"effective_sent_len>=2 だが 直近送信は {kind} → second_message を送信")
          try:
            text_area = driver.find_element(By.ID, value="mdc")
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
            time.sleep(1)
            human_type(driver, text_area, second_message)
            t_a_v_cnt = 0
            text_area_value = text_area.get_attribute("value")
            while not text_area_value:
              t_a_v_cnt += 1
              time.sleep(2)
              text_area_value = text_area.get_attribute("value")
              if t_a_v_cnt == 5:
                print("テキストエリアにsecond_message入力できません")
                break
            driver.find_element(By.ID, "send_n").click()
            wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            if driver.find_elements(By.CLASS_NAME, "banned-word"):
              time.sleep(6)
              driver.find_element(By.ID, "send_n").click()
            catch_warning_pop(name, driver)
            mailform_box = driver.find_elements(By.ID, value="mailform_box")
            if len(mailform_box):
              if "連続防止" in mailform_box[0].text:
                print("連続防止　待機中...")
                time.sleep(7)
                text_area = driver.find_element(By.ID, value="mdc")
                human_type(driver, text_area, second_message)
                time.sleep(1)
                driver.find_element(By.ID, "send_n").click()
                time.sleep(1)
            print(f"{user_name}に2ndメールを送信しました")
            check_second += 1
          except Exception:
            print(f"{name} second_message 送信失敗")
            traceback.print_exc()
        else:
          # 既に 2 通以上 + 直近が fst/rf 以外。
          # 2通目以降のやり取りは通知メールを送らない（件数が多く不要なため）。
          # レポート用の check_more だけ数える。
          print(f"やり取り中（通知メールは送信しません）: {user_name}")
          check_more += 1
          try:
            driver.find_element(By.CSS_SELECTOR, ".icon.no_look").find_element(By.XPATH, "..").click()
            time.sleep(1)
            driver.find_element(By.ID, "image_button2").click()
          except Exception:
            pass
      if "pcmax" in driver.current_url:
        driver.get("https://pcmax.jp/mobile/mail_recive_list.php?receipt_status=0")
      elif "linkleweb" in driver.current_url:
        driver.get("https://linkleweb.jp/mobile/mail_recive_list.php?receipt_status=0")
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(0.5) 
    else:
      print("４分経過していません")
      return [user_name], check_first, check_second, check_more, gmail_condition, check_date
      break
  if "pcmax" in driver.current_url:
    driver.get("https://pcmax.jp/pcm/index.php")
  elif "linkleweb" in driver.current_url:
    driver.get("https://linkleweb.jp/pcm/member.php")
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(0.5) 
  return [user_name], check_first, check_second, check_more, gmail_condition, check_date

def iikamo_list_return_message(name, driver, fst_message, send_cnt, mail_img, unread_user):
  catch_warning_pop(name, driver)
  wait = WebDriverWait(driver, 10)
  iikamo_list_link = driver.find_element(By.ID, 'mydata_pcm').find_elements(By.TAG_NAME, "a")[5]
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", iikamo_list_link)
  time.sleep(0.5)
  iikamo_list_link.click()
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(0.5)
  list_content = driver.find_element(By.CLASS_NAME, 'list-content')
  iikamo_users = list_content.find_elements(By.CLASS_NAME, 'list_box')
  #  i = 0の要素は除外
  for i in range(1, len(iikamo_users)):
    if not iikamo_users[i].is_displayed():
      continue
    print(iikamo_users[i].text)
    iikamo_users[i].find_element(By.CLASS_NAME, 'type4').click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1.5)
    if "good_recieve_list" in driver.current_url:
      # print("いいかもリストのページにいます")
      driver.find_elements(By.CLASS_NAME, 'tab')[2].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(0.5)
      match_users = driver.find_elements(By.CLASS_NAME, 'list_box')
      if len(match_users):
        print("いいかも返しを押しました")
        match_users[0].click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
      else:
        return 0
    
    # 「送信歴有」が出ていれば既送信のためスキップ
    try:
      page_body_text = driver.find_element(By.TAG_NAME, "body").text
    except Exception:
      page_body_text = ""
    if "送信歴有" in page_body_text:
      return 0
    # メモ「もふ」書き込みは一時的に無効化
    # driver.find_element(By.CLASS_NAME, 'memo_open').click()
    # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # time.sleep(1)
    # driver.find_element(By.ID, 'memotxt').send_keys("もふ")
    # driver.find_element(By.ID, 'memo_send').click()
    # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # time.sleep(1)
    text_area = driver.find_element(By.ID, value="mail_com")
    human_type(driver, text_area, fst_message)
    time.sleep(1)
    # まじ送信
    mile_point_text = driver.find_element(By.CLASS_NAME, value="side_point_pcm_data").text
    pattern = r'\d+'
    match = re.findall(pattern, mile_point_text)
    if int(match[0]) > 20:
      maji_soushin = True
    else:
      maji_soushin = False
    # マジ送信メンテナンス中フォールバック
    if maji_soushin and _is_maji_maintenance(driver):
      print(f"  [{name}] マジ送信メンテナンス中 → 通常送信に切替 (fst_message)")
      maji_soushin = False
    time.sleep(4)
    if mail_img:
      my_photo_element = driver.find_element(By.ID, "my_photo")
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
      select = Select(my_photo_element)
      for option in select.options:
        if mail_img in option.text:
          select.select_by_visible_text(option.text)
          time.sleep(0.4)
          break
      # driver.find_element(By.NAME, "preview").click()
      # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(0.3)  
    now = datetime.now().strftime('%m-%d %H:%M:%S')
    print(f"いいかも　まじ送信{maji_soushin}  {now}")
    if maji_soushin:
      print("いいかも返しまじ送信")
      maji =  driver.find_element(By.ID, value="majiBtn")
      maji.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      link_OK = driver.find_element(By.ID, value="link_OK")
      link_OK.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')   
    else:
      print("いいかも返しメッセージ送信")
      driver.find_element(By.ID, 'send3').click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(0.7)
    if len(driver.find_elements(By.ID, value="mailform_box")):
      if "連続防止" in driver.find_elements(By.ID, value="mailform_box")[0].text:
        print("連続防止　待機中...")
        time.sleep(6)
        if maji_soushin:
          maji =  driver.find_element(By.ID, value="majiBtn")
          maji.click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          link_OK = driver.find_element(By.ID, value="link_OK")
          link_OK.click()
        else:
          driver.find_element(By.ID, 'send3').click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
      
    print(f"{name} マッチングがえし マジ送信{maji_soushin}   {1}件送信  {now}")
    return 1
    
      

def _extract_pcmax_profile(driver):
  """pcmax の profile_detail ページから自己PR / ニックネーム / 求める出会い・利用目的 /
  基本情報(年齢・職業・活動エリア) を抽出。失敗フィールドは None。"""
  try:
    text = driver.execute_script("return document.body.innerText || '';")
  except Exception:
    return {}

  profile = {
    '自己PR': None, 'ニックネーム': None,
    '利用目的': None, '求める出会い': None,
    '年齢': None, '職業': None, '活動エリア': None,
  }

  # 自己PR: 「自己PR」の次の非空行を 1〜数行取得（プロフィール / 最新の書き込み / ピックアップ の手前まで）
  m = re.search(
    r'自己PR\s*\n+(.+?)(?:\n\s*(?:プロフィール|最新の書き込み|ピックアップ)|\Z)',
    text, re.S,
  )
  if m:
    profile['自己PR'] = m.group(1).strip()

  # 各フィールド: pcmax は「ラベル行」の次の行に値が来るレイアウト
  # 例:
  #   ニックネーム
  #   hamachi
  # 利用目的のような複数行値も1行目だけ拾う
  for label in ['ニックネーム', '年齢', '職業', '活動エリア', '利用目的', '求める出会い']:
    pat = re.compile(rf'^{re.escape(label)}\s*\n+([^\n]+)', re.M)
    found = pat.search(text)
    if found:
      val = found.group(1).strip()
      # 末尾ノイズ（送信歴有 等）を削る
      val = re.sub(r'\s*送信歴.*$', '', val).strip()
      if val:
        profile[label] = val
  return profile


def _generate_short_intro(name, profile, user_name, max_retry=2):
  """Claude API でプロフを参照した 1〜3 行の短い挨拶メッセージを生成。
  成功で文字列、失敗で None（func.send_error 通知済み）。"""
  import anthropic
  import settings as _settings
  api_key = getattr(_settings, 'anthropic_api_key', None) or os.environ.get('ANTHROPIC_API_KEY', '')
  if not api_key:
    func.send_error(name, "rf intro generation skip: ANTHROPIC_API_KEY 未設定")
    return None

  # 6 カテゴリのうち値ありをランダムに最大2件選ぶ
  categories = {
    '自己PR': profile.get('自己PR'),
    'ニックネーム': profile.get('ニックネーム'),
    '求める出会い': profile.get('求める出会い'),
    '利用目的': profile.get('利用目的'),
    '年齢': profile.get('年齢'),
    '職業': profile.get('職業'),
  }
  available = [(k, v) for k, v in categories.items() if v]
  if not available:
    return None
  random.shuffle(available)
  selected = available[:2]
  profile_text = "\n".join(f"{k}: {v}" for k, v in selected)

  prompt = f"""あなたは女性キャラクターになりきってマッチングアプリで足跡を返す短い挨拶メッセージを書くアシスタントです。

以下の相手プロフィール情報を踏まえて、1〜3行の短い挨拶メッセージを書いてください。

【相手のプロフィール（抜粋）】
{profile_text}

【ルール】
- 1〜3行の短いメッセージのみ
- 相手のプロフから感じた印象や関心を一言入れる（{user_name} さん）
- カジュアルで親しみやすい口調、絵文字や顔文字を 1〜2 個程度
- 「足跡から来ました」「気になってメールしちゃいました」のような軽い挨拶を入れて OK
- 自己紹介や質問は不要（このあとに本文の足跡返しメッセージを別途送信する）
- 出力はメッセージ本文のみ。前置き・解説・コロン・「以下のように」「書き換えました」のような文言は絶対に含めないこと
- NG例: 「以下のように書きました：」「ご要望に沿って...」
- 出力の先頭1文字目から、そのまま送信できる挨拶で始めること"""

  # 拒否時に使う緩和プロンプト
  relaxed_prompt = f"""あなたは女性キャラクターになりきってマッチングアプリで足跡を返す短い挨拶メッセージを書くアシスタントです。
相手プロフィールに直接的・性的すぎる表現が含まれる場合は、雰囲気だけ汲み取ってソフトに表現してください。

【相手のプロフィール（抜粋）】
{profile_text}

【ルール】
- 1〜3行の短いメッセージのみ
- 相手のプロフから感じた印象を一言入れる（{user_name} さん）
- カジュアルな口調、絵文字や顔文字を 1〜2 個程度
- 出力はメッセージ本文のみ。前置きや解説は一切含めない
- 出力の先頭から、そのまま送信できる挨拶で始める"""

  refusal_markers = [
    # 日本語
    "申し訳ありませんが", "申し訳ございません",
    "お応えできません", "お答えできません",
    "協力できません", "お手伝いできません", "対応できません",
    "作成支援", "詐欺的", "操作的", "誘導",
    # 英語
    "I cannot", "I can't", "I won't",
    "I'm unable", "I am unable",
    "I'm not able", "I am not able",
    "I appreciate your request", "I appreciate, but",
    "I can't assist", "I cannot assist", "I won't assist",
    "I can't help", "I cannot help",
    "Sorry, I", "I'm sorry, but", "I apologize",
    "designed to facilitate", "deceptive interactions",
    "sexual solicitation",
  ]

  def _is_refusal(text):
    head = text[:200]
    # マーカー検出
    if any(m in head for m in refusal_markers):
      return True
    # 日本語サイト宛のメッセージで本文が英文（ひらがな/カタカナ/漢字なし）なら拒否扱い
    if not re.search(r'[぀-ゟ゠-ヿ一-鿿]', text[:300]):
      return True
    return False

  # AI が本文の前に置く可能性のあるメタ説明文のマーカー
  preamble_markers = [
    "以下のように", "次のように", "のように書き換え", "書き換えました",
    "プロフィールが少ない", "プロフィールから", "ご要望", "ご希望",
    "アレンジ", "修正版", "提案", "案として",
    "となります", "になります",
  ]

  def _strip_ai_preamble(text):
    """AI が本文前に付ける説明文を剥がす。
    先頭〜最初の段落区切り(\\n\\n) までに preamble マーカーがあり、
    かつ段落の末尾が「：」「:」「。」のような区切り記号で終わるなら、その段落ごと削除。"""
    if not text:
      return text
    # 段落分割
    paragraphs = re.split(r'\n\s*\n', text, maxsplit=1)
    if len(paragraphs) < 2:
      # 段落区切りがない場合は単一行の最初の「：」までを判定
      m = re.match(r'^(.{1,120}?[：:])\s*\n+', text)
      if m and any(p in m.group(1) for p in preamble_markers):
        stripped = text[m.end():].lstrip()
        print(f"  [AI preamble 剥離(行): {m.group(1)[:60]!r}]")
        return stripped
      return text
    first = paragraphs[0]
    rest = paragraphs[1].lstrip()
    # 先頭段落に preamble マーカーがあれば剥がす
    if any(p in first for p in preamble_markers):
      print(f"  [AI preamble 剥離(段落): {first[:80]!r}]")
      return rest
    return text

  def _ask(p):
    r = client.messages.create(
      model='claude-sonnet-4-6',
      max_tokens=1024,
      messages=[{'role': 'user', 'content': p}],
    )
    return r.content[0].text.strip()

  # max_retries=4: 529 overloaded / 429 / 5xx を SDK が指数バックオフで自動再試行
  client = anthropic.Anthropic(api_key=api_key, max_retries=4)
  last_err = None
  for attempt in range(max_retry):
    try:
      reply = _ask(prompt)
      if _is_refusal(reply):
        # 1回だけ緩和プロンプトで再試行
        print(f"⚠️ [{name}] rf personalization: AI 拒否 → 緩和プロンプトで再試行")
        try:
          relaxed_reply = _ask(relaxed_prompt)
        except Exception as e2:
          print(f"⚠️ [{name}] 緩和プロンプト失敗: {e2} → ベース定型にフォールバック")
          return None
        if _is_refusal(relaxed_reply):
          print(f"⚠️ [{name}] 緩和プロンプトでも拒否 → ベース定型にフォールバック")
          return None
        return _strip_ai_preamble(relaxed_reply)
      return _strip_ai_preamble(reply)
    except Exception as e:
      last_err = e
      print(f"⚠️ rf intro generation 失敗 (試行 {attempt+1}/{max_retry}): {e}")
      time.sleep(2)

  # Anthropic クレジット切れを検出した場合は専用通知（プロセス内で1回のみ）
  global _anthropic_credit_low_notified
  err_text = str(last_err) if last_err else ""
  is_credit_low = any(kw in err_text.lower() for kw in [
    "credit balance is too low",
    "credit balance",
    "purchase credits",
    "billing",
    "insufficient_quota",
  ])
  if is_credit_low and not _anthropic_credit_low_notified:
    try:
      func.send_error(
        name,
        "🚨 Anthropic API クレジット切れ\n\n"
        "rf intro 生成のための Claude API 呼び出しがクレジット残高不足で失敗しました。\n"
        "https://console.anthropic.com/settings/billing で残高をチャージしてください。\n"
        "（残高補充までは AI パーソナライズなしでベース定型のみが送信されます）\n\n"
        f"検出エラー: {err_text}\n"
        f"時刻: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
      )
      _anthropic_credit_low_notified = True
      print(f"🚨 [{name}] Anthropic クレジット切れ通知メール送信（このプロセスでは以降抑制）")
    except Exception as e_mail:
      print(f"⚠️ [{name}] クレジット切れ通知メール送信失敗: {e_mail}")
  elif last_err is not None and _is_transient_api_error(last_err):
    # 529 overloaded / 429 / 5xx / 接続断はリトライ済みでも通知しない（ベース定型で続行）
    print(f"⚠️ [{name}] rf intro 一時エラーのため通知メールなし → ベース定型にフォールバック")
  else:
    # 通知メール送信が失敗しても rf フローを止めないようにガード
    try:
      func.send_error(name, f"rf intro generation failed after {max_retry} attempts: {last_err}")
    except Exception as e_mail:
      print(f"⚠️ [{name}] rf intro 失敗通知メール送信に失敗: {e_mail}")
  return None


# condition_message (メアド宛メール) 送信済みマーカー。相手メモに書き込んで再送を防ぐ
MAIL_SENT_MEMO_MARKER = "メアド送信あり"


def _read_partner_memo(driver):
  """メール詳細ページの .memo_edit から相手メモを読む。無い/空/未登録なら空文字。"""
  try:
    els = driver.find_elements(By.CLASS_NAME, "memo_edit")
    if els:
      txt = (els[0].text or "").strip()
      if txt and "メモはありません" not in txt:
        return txt
  except Exception:
    pass
  return ""


def _get_partner_uid(driver):
  """相手の user_id を取得。memo_open の data-muid → 現在URL → .title リンクの順で探す。"""
  try:
    memo_open = driver.find_elements(By.CLASS_NAME, "memo_open")
    if memo_open:
      muid = memo_open[0].get_attribute("data-muid") or ""
      if muid.isdigit():
        return muid
    m = re.search(r'user_id=(\d+)', driver.current_url)
    if m:
      return m.group(1)
    title = driver.find_elements(By.CLASS_NAME, "title")
    if title:
      a_tags = title[0].find_elements(By.TAG_NAME, "a")
      if a_tags:
        m = re.search(r'user_id=(\d+)', a_tags[0].get_attribute("href") or "")
        if m:
          return m.group(1)
  except Exception:
    pass
  return None


def _register_partner_memo(driver, uid, memo_text):
  """memo_reg.php API で相手メモを登録（上書き・ページ遷移なし）。成功で True。"""
  import urllib.parse
  try:
    base = "https://pcmax.jp" if "pcmax" in driver.current_url else "https://linkleweb.jp"
    # メモは全角200文字まで。改行は全角スペースへ、shift_jis 非対応文字(絵文字等)は捨てる
    one_line = re.sub(r'[\r\n]+', '　', memo_text).strip()[:200]
    encoded = urllib.parse.quote(one_line, encoding='shift_jis', errors='ignore')
    url = f"{base}/mobile/memo_reg.php?memo_user_id={uid}&memo={encoded}&regist=1"
    # $.get は非同期なので、投げっぱなしだと「送ったが保存されていない」状態でも
    # 成功扱いになる（メモが再送防止マーカーなので、これを取りこぼすと二重送信になる）。
    # fetch の完了を待ってステータスを確認する。jQuery が無いページでも動く。
    try:
      driver.set_script_timeout(15)
    except Exception:
      pass
    result = driver.execute_async_script(
      """
      const url = arguments[0];
      const done = arguments[arguments.length - 1];
      fetch(url, {credentials: 'include'})
        .then(r => done(r.ok ? 'ok' : 'status:' + r.status))
        .catch(e => done('error:' + e));
      """,
      url,
    )
    if result != "ok":
      print(f"メモ登録に失敗しました: {result}")
      return False
    time.sleep(0.5)
    return True
  except Exception as e:
    print(f"メモ登録エラー: {e}")
    return False


def _is_maji_maintenance(driver):
  """majiBtn (マジ送信) がメンテナンス中かどうかを判定。value に「メンテナンス」が含まれていれば True。"""
  try:
    if "pcmax" not in driver.current_url:
      return False
    btn = driver.find_elements(By.ID, "majiBtn")
    if not btn:
      return False
    val = btn[0].get_attribute("value") or ""
    return "メンテナンス" in val
  except Exception:
    return False


def _click_iikamo(driver, wait):
  """プロフ詳細ページで いいかもありがとう / いいかも をクリック。クリックしたら label を返し、対象なしなら空文字を返す。"""
  try:
    iikamo_arigatou = driver.find_elements(By.CLASS_NAME, 'type4')
    if iikamo_arigatou:
      iikamo_arigatou[0].click()
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(0.7)
      return "いいかもありがとう"
    iikamo = driver.find_elements(By.CLASS_NAME, 'type1')
    if iikamo:
      WebDriverWait(driver, 10).until(EC.element_to_be_clickable((By.CLASS_NAME, 'type1')))
      iikamo[0].click()
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(0.7)
      return "いいかも"
  except Exception as e:
    print(f"  _click_iikamo エラー: {e}")
  return ""


# 足跡返しで「利用制限中」を検出したキャラ。通知メールを 1 プロセス 1 キャラ 1 回に抑える
_rf_restricted_notified = set()


def return_footmessage(name, driver, return_foot_message, send_limit_cnt, mail_img, unread_user, two_messages_flug, mail_info=None, use_ai_intro=True):
  """足跡返し送信。
  use_ai_intro=True (デフォルト): 1通目に Claude で生成した短い AI 挨拶、2通目にベース定型を送信
  use_ai_intro=False: AI 挨拶をスキップ、1通目からベース定型のみ送信
  """
  two_message_users = []
  wait = WebDriverWait(driver, 10)
  if "pcmax" in driver.current_url:
    driver.get("https://pcmax.jp/pcm/member.php")
  elif "linkleweb" in driver.current_url:
    driver.get("https://linkleweb.jp/pcm/member.php")
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1)
  catch_warning_pop(name, driver)
  ashiato_list_link_ = driver.find_element(By.ID, 'mydata_pcm').find_elements(By.TAG_NAME, "a")
  ashiato_list_link = None
  for link in ashiato_list_link_:
    if "あしあと" in link.text:
      ashiato_list_link = link
      break
  if ashiato_list_link is None:
    print(f"[{name}] あしあとリンクが見つかりません")
    return rf_cnt
  # native click が効かないことがあるため href から直接遷移
  ashiato_href = ashiato_list_link.get_attribute("href")
  if ashiato_href:
    driver.get(ashiato_href)
  else:
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", ashiato_list_link)
    time.sleep(0.5)
    human_click(driver, ashiato_list_link)
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1)
  rf_cnt = 0
  user_row_cnt = 0
  now_hour = datetime.now().hour
  # 午前6時〜8時の間は7、それ以外は2
  if 6 <= now_hour < 8:
    bottom_scroll_cnt = 6
  else:
    bottom_scroll_cnt = 2
  bottom_roll_cnt = 0

  while rf_cnt < send_limit_cnt:
    foot_user_list = driver.find_elements(By.CLASS_NAME, 'list_box')
    while user_row_cnt >= len(foot_user_list):
      driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(3)
      bottom_roll_cnt += 1
      foot_user_list = driver.find_elements(By.CLASS_NAME, 'list_box')
      if bottom_roll_cnt == bottom_scroll_cnt:
        return rf_cnt
    foot_user_list = driver.find_elements(By.CLASS_NAME, 'list_box')
    user_list_url = driver.current_url
    # 女性はスキップ
    woman = foot_user_list[user_row_cnt].find_elements(By.CLASS_NAME, 'woman')
    if len(woman):
      user_row_cnt += 1
      continue

    # いいかも済みはスキップ
    if foot_user_list[user_row_cnt].find_elements(By.CLASS_NAME, 'type5'):
      user_row_cnt += 1
      continue
    # マッチングもスキップ
    if foot_user_list[user_row_cnt].find_elements(By.CLASS_NAME, 'type6'):
      user_row_cnt += 1
      continue

    # 年齢確認
    user_age = foot_user_list[user_row_cnt].find_element(By.CLASS_NAME, 'user-age').text
    match = re.search(r'(\d+)歳', user_age)
    if name == "ひろみ":
      print(f"特殊設定　{name}  年齢確認 {user_age}")
    elif match:
      age = int(match.group(1))
      if 18 <= age <= 69:
        print(f"年齢確認OK{age}")
      else:
        user_row_cnt += 1
        continue
    user_name = foot_user_list[user_row_cnt].find_element(By.TAG_NAME,"a").get_attribute('data-va5')
    if unread_user and user_name in unread_user:
      print(f"{user_name} は未読リストにいるのでスキップします")
      user_row_cnt += 1
      continue
    while user_row_cnt >= len(foot_user_list):
      driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(3)
      bottom_scroll_cnt += 1
      foot_user_list = driver.find_elements(By.CLASS_NAME, 'list_box')
      if bottom_scroll_cnt == 3:
        return rf_cnt
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", foot_user_list[user_row_cnt])
    time.sleep(0.7)
    user_name = foot_user_list[user_row_cnt].find_element(By.TAG_NAME,"a").get_attribute('data-va5')
    if foot_user_list[user_row_cnt].is_displayed() is False:
      # print("クリックできません")
      user_row_cnt += 1
      continue
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", foot_user_list[user_row_cnt])
    time.sleep(0.7)
    foot_user_list[user_row_cnt].click()
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1.5)
    catch_warning_pop(name, driver)
    WebDriverWait(driver, 10).until(
        EC.presence_of_element_located((By.ID, "overview"))
    )
    # 送信検証用にプロフ詳細 URL を保存
    profile_detail_url = driver.current_url
    ditail_page_user_name = driver.find_element(By.ID, 'overview').find_element(By.TAG_NAME, 'p').text
    # AI 書き換え用に詳細ページからプロフを取得（memo クリック後だと別ページに遷移する可能性があるため）
    rf_profile = _extract_pcmax_profile(driver)
    if user_name.replace(" ", "").replace("　", "") not in ditail_page_user_name.replace(" ", "").replace("　", ""):
      print(f"ユーザー名が一致しません user_name:{user_name}  ditail_page_user_name:{ditail_page_user_name}")
      func.send_error(name, f"ユーザー名が一致しません user_name:{user_name}  ditail_page_user_name:{ditail_page_user_name}\n",                            )
      driver.back()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      user_row_cnt += 1
      continue
    if two_messages_flug:
      two_message_users.append(ditail_page_user_name)
    # いいかも/いいねクリックは送信成功確認後に行うようにしたため、ここでは実行しない
    iikamo_text = ""

    # 「送信歴有」がプロフ詳細に出ていれば既送信のためいいかも → スキップ
    try:
      catch_warning_pop(name, driver)
      page_body_text = driver.find_element(By.TAG_NAME, "body").text
      if "送信歴有" in page_body_text:
        print(f"{user_name} 送信歴有 検出")
        iikamo_text_skip = _click_iikamo(driver, wait)
        if iikamo_text_skip:
          print(f"  [{name}] {ditail_page_user_name} → {iikamo_text_skip} 完了")
        print(f"{user_name} 送信歴有 → スキップ")
        driver.back()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(2)
        user_row_cnt += 1
        continue
    except NoSuchElementException as e:
      img_path = f"{name}_error.png"
      print(ditail_page_user_name)
      print("~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~")
      print(traceback.format_exc())
      
      driver.save_screenshot(img_path)
      func.send_error(
          chara=name,
          error_message=f"{ditail_page_user_name}\n{driver.current_url}\n{str(e)}",
          attachment_paths=img_path  # 複数なら ["a.png","b.log"] のようにリストで
      )
      pass
    # メモ「もふ」書き込みは一時的に無効化（memo_open / 入力 / memo_send をまとめてコメントアウト）
    # # memo_open ボタン: 空チェック + Stale 1回リトライ
    # memo_clicked = False
    # for _attempt in range(2):
    #   memo_ele = driver.find_elements(By.CSS_SELECTOR, '.side_btn.memo_open')
    #   if not memo_ele:
    #     break
    #   try:
    #     memo_ele[0].click()
    #     memo_clicked = True
    #     break
    #   except StaleElementReferenceException:
    #     time.sleep(0.5)
    #     continue
    # if not memo_clicked:
    #   print(f"{ditail_page_user_name} memo_open ボタン取得不可、スキップ")
    #   driver.back()
    #   wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    #   time.sleep(2)
    #   user_row_cnt += 1
    #   continue
    # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # time.sleep(1)
    # driver.find_element(By.ID, 'memotxt').send_keys("もふ")
    # driver.find_element(By.ID, 'memo_send').click()
    # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    # time.sleep(1)
    text_area = []
    if "pcmax" in driver.current_url:
      text_area = driver.find_elements(By.ID, value="mail_com")
    elif "linkleweb" in driver.current_url:
      text_area = driver.find_elements(By.ID, value="comme")
    # プロフィール詳細に飛ばされる等、メッセージ入力欄が無いページに来ることがある。
    # [0] で IndexError になって足跡返しごと落ちていたので、次の相手へ進める。
    if not text_area:
      # アカウント自体が利用制限中だと、どの相手のプロフでも入力欄の代わりに
      # 「ご利用を制限しております」と出る。全員開いても送れず足跡だけ増えるので、この周回は打ち切る。
      try:
        restricted = "ご利用を制限しております" in driver.find_element(By.TAG_NAME, "body").text
      except Exception:
        restricted = False
      if restricted:
        print(f"{name} アカウントが利用制限中のため足跡返しを中止します 相手:{ditail_page_user_name}（URL: {driver.current_url}）")
        if name not in _rf_restricted_notified:
          _rf_restricted_notified.add(name)
          img_path = f"{name}_rf_restricted.png"
          try:
            driver.save_screenshot(img_path)
            func.send_error(
              chara=name,
              error_message=f"{name} PCMAXアカウントが利用制限中のため足跡返しを送れません\n{driver.current_url}\n",
              attachment_paths=img_path,
            )
          except Exception as e_notify:
            print(f"  [{name}] 利用制限の通知に失敗: {e_notify}")
        return rf_cnt
      print(f"{name} メッセージ入力欄が無いためスキップします 相手:{ditail_page_user_name}（URL: {driver.current_url}）")
      # 入力欄が無い理由（受信制限・利用制限など）を後で確認できるよう画面を残す。上書き保存なので溜まらない
      try:
        driver.save_screenshot(f"{name}_rf_no_mail_form.png")
      except Exception:
        pass
      # 足跡一覧に戻らないと、次の周回でプロフ詳細ページ上の list_box を探してしまい
      # 一覧の続きを処理できない。他のスキップと同じく一覧へ戻してから次の相手へ。
      driver.back()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
      user_row_cnt += 1
      continue
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area[0])
    time.sleep(0.5)
    # === 1通目: Claude で生成した 1〜3 行の短い AI 挨拶（use_ai_intro=True のときのみ）===
    if use_ai_intro:
      short_intro = _generate_short_intro(name, rf_profile, ditail_page_user_name)
      if short_intro:
        print(f"  [{name}] 1通目 AI 挨拶生成: {short_intro[:80]!r}")
        human_type(driver, text_area[0], short_intro)
        time.sleep(0.5)
        try:
          driver.find_element(By.ID, 'send3').click()
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(2)
          # 1通目送信後、無条件で 6〜8秒待機
          wait_sec = random.uniform(6, 8)
          print(f"  [{name}] 1通目送信完了 → {wait_sec:.1f}秒待機")
          time.sleep(wait_sec)
          # 連続防止チェック
          mailform_box_intro = driver.find_elements(By.ID, value="mailform_box")
          if mailform_box_intro and "連続防止" in mailform_box_intro[0].text:
            print(f"  [{name}] 1通目連続防止検出 → 6秒待機して再クリック")
            time.sleep(6)
            try:
              driver.find_element(By.ID, 'send3').click()
              wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
              time.sleep(2)
            except Exception:
              pass
          # ベース送信用に profile_detail に戻る
          driver.get(profile_detail_url)
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(2)
          catch_warning_pop(name, driver)
        except Exception as e_intro:
          print(f"  [{name}] 1通目送信エラー: {e_intro} → 本送信のみ続行")
      else:
        print(f"  [{name}] AI 挨拶生成失敗 → ベース送信のみ実行")
    else:
      print(f"  [{name}] use_ai_intro=False → AI 挨拶スキップ、ベース定型のみ送信")

    # いいかも/いいね クリック（AI 有無に関わらず常に実行）
    iikamo_text = _click_iikamo(driver, wait)
    if iikamo_text:
      print(f"  [{name}] {ditail_page_user_name} → {iikamo_text} 完了")
    catch_warning_pop(name, driver)
    text_area = []
    if "pcmax" in driver.current_url:
      text_area = driver.find_elements(By.ID, value="mail_com")
    elif "linkleweb" in driver.current_url:
      text_area = driver.find_elements(By.ID, value="comme")
    # 1通目送信後にページが変わって入力欄が消えることがある。
    # ここで落とさず次の相手へ進める。
    if not text_area:
      print(f"{name} 入力欄が消えたため本文送信をスキップします 相手:{ditail_page_user_name}（URL: {driver.current_url}）")
      # 1通目送信やプロフ再読込で履歴が進んでいるので back() では一覧に戻れない。保存しておいた一覧 URL へ直接戻る
      driver.get(user_list_url)
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(2)
      user_row_cnt += 1
      continue
    driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area[0])
    time.sleep(0.5)

    # === ベース定型 足跡返し本文を送信 (use_ai_intro=True なら 2通目、False なら 1通目) ===
    final_msg = return_foot_message.format(name=ditail_page_user_name)
    human_type(driver, text_area[0], final_msg)
    time.sleep(0.5)
    # まじ送信
    if "pcmax" in driver.current_url:
      mile_point_text = driver.find_element(By.CLASS_NAME, value="side_point_pcm_data").text
    elif "linkleweb" in driver.current_url:
      mile_point_text = driver.find_element(By.CLASS_NAME, value="side_mile_pcm_data").text
    pattern = r'\d+'
    match = re.findall(pattern, mile_point_text)
    if int(match[0]) > 20:
      maji_soushin = True
    else:
      maji_soushin = False
    # マジ送信メンテナンス中フォールバック
    if maji_soushin and _is_maji_maintenance(driver):
      print(f"  [{name}] マジ送信メンテナンス中 → 通常送信に切替 (return_foot)")
      maji_soushin = False
    time.sleep(4)
    if mail_img:
      my_photo_element = driver.find_element(By.ID, "my_photo")
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
      select = Select(my_photo_element)
      for option in select.options:
        if mail_img in option.text:
          select.select_by_visible_text(option.text)
          time.sleep(0.4)
          break
      # driver.find_element(By.NAME, "preview").click()
      # wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(0.3)  
    now = datetime.now().strftime('%d %H:%M:%S')
    if maji_soushin:
      if "pcmax" in driver.current_url:
        maji =  driver.find_element(By.ID, value="majiBtn")
      elif "linkleweb" in driver.current_url:
        maji =  driver.find_element(By.CLASS_NAME, value="maji_btn_send")
      maji.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      if "pcmax" in driver.current_url:
        link_OK_locator = (By.ID, "link_OK")
      elif "linkleweb" in driver.current_url:
        link_OK_locator = (By.CSS_SELECTOR, ".majibt.yes")
      # モーダルが表示 & クリック可能になるまで待つ → ダメなら JS クリックで確定
      try:
        link_OK = WebDriverWait(driver, 10).until(EC.element_to_be_clickable(link_OK_locator))
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", link_OK)
        time.sleep(0.3)
        link_OK.click()
      except Exception as e_native:
        try:
          link_OK = driver.find_element(*link_OK_locator)
          driver.execute_script("arguments[0].scrollIntoView({block:'center'});", link_OK)
          time.sleep(0.3)
          human_click(driver, link_OK)
          print(f"  [{name}] link_OK は JS クリックで送信確定（native click 失敗: {type(e_native).__name__}）")
        except Exception as e_js:
          print(f"  [{name}] link_OK クリック失敗（native/JS どちらも駄目）: {e_js}")
          raise
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    else:
      driver.find_element(By.ID, 'send3').click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1.2)
    if len(driver.find_elements(By.ID, value="mailform_box")):
      if "連続防止" in driver.find_elements(By.ID, value="mailform_box")[0].text:
        print("連続防止　待機中...")
        time.sleep(6)
        if maji_soushin:
          maji =  driver.find_element(By.ID, value="majiBtn")
          maji.click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          link_OK = driver.find_element(By.ID, value="link_OK")
          link_OK.click()
        else:
          driver.find_element(By.ID, 'send3').click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
    elif "pcmax" in driver.current_url:
      if len(driver.find_elements(By.CLASS_NAME, value='comp_title')):
        # print(driver.find_element(By.CLASS_NAME, value='comp_title').text)
        if "送信完了" in driver.find_element(By.CLASS_NAME, value='comp_title').text:
          rf_cnt += 1
          print(f"{rf_cnt}件送信　ユーザー名:{ditail_page_user_name} {iikamo_text} マジ送信{maji_soushin}  {now}")
          user_row_cnt += 1
          unread_user.append(user_name)
          catch_warning_pop(name, driver)

          # === 送信検証 / よろしくお願いします再送信 / いいかも / 通知メール は一旦無効化 ===
          # if False:
          #   # 送信検証: プロフ詳細に戻って「送信歴」が表示されているか確認、
          #   # ある → いいかも/いいねをクリック
          #   # ない → よろしくお願いします〜（バリエーション）で再送信 → もう一度検証
          #   #        確認できれば いいかも、できなければ通知メール
          #   try:
          #     driver.get(profile_detail_url)
          #     wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          #     time.sleep(2)
          #     driver.refresh()
          #     wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          #     time.sleep(3)
          #     catch_warning_pop(name, driver)
          #     body_text = driver.find_element(By.TAG_NAME, "body").text
          #     if "送信歴" in body_text:
          #       print(f"  [{name}] {ditail_page_user_name} 送信歴 確認 OK")
          #       iikamo_text = _click_iikamo(driver, wait)
          #       if iikamo_text:
          #         print(f"  [{name}] {ditail_page_user_name} → {iikamo_text} 完了")
          #     else:
          #       retry_msg = random.choice([
          #         "よろしくお願いします♡", "よろしくお願いします😊",
          #         "よろしくお願いします♪", "よろしくお願いします(*^^*)",
          #         "よろしくお願いします🙇‍♀️", "よろしくお願いします☺️",
          #         "よろしくお願いします〜♡", "よろしくお願いします٩(^‿^)۶",
          #         "よろしくお願いします(*´ω`*)", "よろしくお願いします✨",
          #       ])
          #       print(f"  [{name}] {ditail_page_user_name} 送信歴未検出 → {retry_msg} で再送信")
          #       ta_id = "mail_com" if "pcmax" in driver.current_url else "comme"
          #       ta_retry = driver.find_elements(By.ID, value=ta_id)
          #       retry_sent = False
          #       if ta_retry:
          #         driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", ta_retry[0])
          #         time.sleep(0.5)
          #         driver.execute_script("arguments[0].value = arguments[1];", ta_retry[0], retry_msg)
          #         time.sleep(0.5)
          #         try:
          #           driver.find_element(By.ID, 'send3').click()
          #           wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          #           time.sleep(2)
          #           mailform_box_retry = driver.find_elements(By.ID, value="mailform_box")
          #           if mailform_box_retry and "連続防止" in mailform_box_retry[0].text:
          #             print(f"  [{name}] 再送信中に連続防止検出 → 6秒待機して再試行")
          #             time.sleep(6)
          #             try:
          #               ta_retry2 = driver.find_elements(By.ID, value=ta_id)
          #               if ta_retry2:
          #                 driver.execute_script("arguments[0].value = arguments[1];", ta_retry2[0], retry_msg)
          #                 time.sleep(0.5)
          #               driver.find_element(By.ID, 'send3').click()
          #               wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          #               time.sleep(2)
          #             except Exception as e_retry2:
          #               print(f"  [{name}] 連続防止後の再クリック失敗: {e_retry2}")
          #           print(f"  [{name}] {ditail_page_user_name} 再送信完了")
          #           retry_sent = True
          #         except Exception as e_retry:
          #           print(f"  [{name}] 再送信 send3 クリック失敗: {e_retry}")
          #       else:
          #         print(f"  [{name}] 再送信用 text_area ({ta_id}) が見つかりません")
          #       try:
          #         driver.get(profile_detail_url)
          #         wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          #         time.sleep(2)
          #         driver.refresh()
          #         wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          #         time.sleep(3)
          #         catch_warning_pop(name, driver)
          #         body_text2 = driver.find_element(By.TAG_NAME, "body").text
          #         if "送信歴" in body_text2:
          #           print(f"  [{name}] {ditail_page_user_name} 再送信後 送信歴 確認 OK")
          #           iikamo_text = _click_iikamo(driver, wait)
          #           if iikamo_text:
          #             print(f"  [{name}] {ditail_page_user_name} → {iikamo_text} 完了")
          #         else:
          #           print(f"  [{name}] {ditail_page_user_name} 再送信後も送信歴未検出 → 通知メール送信")
          #           if mail_info:
          #             try:
          #               user_age_for_mail = (rf_profile or {}).get("年齢") or "不明"
          #               notify_body = f"{name}pcmax 送信失敗\nユーザー: {ditail_page_user_name}\n年齢: {user_age_for_mail}\nプロフ詳細: {profile_detail_url}\n再送信実行: {retry_sent}\n試行時刻: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
          #               func.send_mail(notify_body, mail_info, f"pcmax送信失敗{name}")
          #               print(f"  [{name}] 通知メール送信完了")
          #             except Exception as e_mail:
          #               print(f"  [{name}] 通知メール送信失敗: {e_mail}")
          #               traceback.print_exc()
          #           else:
          #             print(f"  [{name}] mail_info 未指定のため通知メールはスキップ")
          #       except Exception as e_verify2:
          #         print(f"  [{name}] 再送信後の検証エラー: {e_verify2}")
          #   except Exception as e_verify:
          #     print(f"  [{name}] 送信検証エラー: {e_verify}")

          # あしあと一覧へ復帰
          if user_list_url:
            driver.get(user_list_url)
          else:
            try:
              back2 = driver.find_element(By.ID, value="back2")
              human_click(driver, back2)
            except NoSuchElementException:
              pass
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(3)
    elif "linkleweb" in driver.current_url:
      time.sleep(1)
      rf_cnt += 1   
      print(f"{rf_cnt}件送信 ユーザー名:{ditail_page_user_name} {iikamo_text} マジ送信{maji_soushin}  {now}")
      user_row_cnt += 1
      unread_user.append(user_name)
      driver.get(user_list_url)
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(3)
    else:
      img_path = f"{name}_returnfoot_error.png"
      print(ditail_page_user_name)
      print("~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~")
      print(traceback.format_exc())
      
      driver.save_screenshot(img_path)
      func.send_error(
          chara=name,
          error_message=f"{ditail_page_user_name}\n送信が完了しませんでした",
          attachment_paths=img_path  # 複数なら ["a.png","b.log"] のようにリストで
      )
  if two_messages_flug:
    header = driver.find_element(By.ID, "header_box_under")
    links = header.find_elements(By.TAG_NAME, "a")
    for link in links:
      if "メッセージ" in link.text:
        link.click()
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        break
    inner = driver.find_elements(By.CLASS_NAME, "inner")
    a_btns = inner[0].find_elements(By.TAG_NAME, "a")
    for a_btn in a_btns:
      if "送信" in a_btn.text:
        a_btn.click() 
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        break
    for two_message_user in two_message_users:
      mail_details = driver.find_elements(By.CLASS_NAME, "mail_area")
      for mail_detail in mail_details:
        user_info = mail_detail.find_element(By.CLASS_NAME, "user_info")
        # print(f"~~~~~two_message_user:{two_message_user}~~~~~~")
        # print(f"user_info.text:{user_info.text}~~~~~~")
        # print(two_message_user in user_info.text)
        if two_message_user in user_info.text:
          # driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", user_info)
          mail_detail.find_element(By.TAG_NAME, "a").click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          # print(f"two_message_user 1stメールを送信します")
          # print(f"~~~~~ユーザー名:{two_message_user}  確認中...~~~~~~")
          # print(fst_message.format(name=two_message_user))
          user_name = two_message_user
          if user_name is None:
            print(f"<<<<<<<<<<<<<<<<<<<<<<<<<<<<<<ユーザーネームが取得できていません {user_name}>>>>>>>>>>>>>>>>>>>>>>>")
            func.send_error(name, f"ユーザーネームが取得できていません {user_name}\n",                            )
            return rf_cnt
          if "name" in return_foot_message.format(name=user_name):
            print(f"ユーザー名が正しく反映されていません\n{user_name}\{return_foot_message.format(name=user_name)}")
            func.send_error(name, f"ユーザー名が正しく反映されていません\n{user_name}\{return_foot_message.format(name=user_name)}")          
            return rf_cnt
          text_area = driver.find_element(By.ID, value="mdc")
          driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", text_area)
          human_type(driver, text_area, return_foot_message.format(name=user_name))
          time.sleep(1)
          text_area_value = text_area.get_attribute("value")
          t_a_v_cnt = 0
          while not text_area_value:
            t_a_v_cnt += 1
            time.sleep(2)
            text_area_value = text_area.get_attribute("value")
            if t_a_v_cnt == 5:
              print("テキストエリアにfst_message入力できません")
              break
          if mail_img:
            my_photo_element = driver.find_element(By.ID, "my_photo")
            driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
            select = Select(my_photo_element)
            for option in select.options:
              if mail_img in option.text:
                select.select_by_visible_text(option.text)
                time.sleep(0.7)
                break
          driver.find_element(By.ID, "send_n").click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          mailform_box = driver.find_elements(By.ID, value="mailform_box")
          if len(mailform_box):
            if "連続防止" in mailform_box[0].text:
              print("連続防止　待機中...")
              time.sleep(7)
              text_area = driver.find_element(By.ID, value="mdc")
              human_type(driver, text_area, return_foot_message.format(name=user_name))
              time.sleep(1)
              if mail_img:
                my_photo_element = driver.find_element(By.ID, "my_photo")
                driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", my_photo_element)
                select = Select(my_photo_element)
                for option in select.options:
                  if mail_img in option.text:
                    select.select_by_visible_text(option.text)
                    time.sleep(0.7)
                    break
              driver.find_element(By.ID, "send_n").click()
              time.sleep(1)
          if driver.find_elements(By.CLASS_NAME, "banned-word"):
            time.sleep(6)
            driver.find_element(By.ID, "send_n").click()
          print(f"{user_name}にtwo_m用の1stメールを送信しました")
          catch_warning_pop(name, driver)
          if "pcmax" in driver.current_url: 
            driver.get("https://pcmax.jp/mobile/mail_recive_send_list.php")
          elif "linkleweb" in driver.current_url:
            driver.get("https://linkleweb.jp/mobile/mail_recive_send_list.php")
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          mail_details = driver.find_elements(By.CLASS_NAME, "mail_area")  
          break         
  return rf_cnt

def _post_new_with_area(driver, wait, post_title, post_content, pref_name, city_name):
  """新規投稿として指定地域に掲示板を投稿する（審査中でコピーリンクがない場合のフォールバック）"""
  get_header_menu(driver, "掲示板投稿")
  if "/mobile/bbs_write.php" not in driver.current_url:
    driver.get("https://pcmax.jp/mobile/bbs_write.php")
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
  # 掲示板を書くリンクをクリック
  links = driver.find_elements(By.TAG_NAME, "a")
  for link in links:
    if "掲示板でお相手を募集する" in link.text:
      link.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      break
  driver.find_element(By.ID, "2").click()
  # 都道府県を変更
  pref_select = driver.find_element(By.ID, "prech")
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", pref_select)
  time.sleep(0.5)
  Select(pref_select).select_by_visible_text(pref_name)
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1)
  detail_area = driver.find_element(By.ID, "citych")
  Select(detail_area).select_by_visible_text(city_name)
  time.sleep(0.5)
  max_reception_count = driver.find_element(By.NAME, "max_reception_count")
  Select(max_reception_count).select_by_visible_text("5通")
  driver.find_element(By.ID, "bty_4").click()
  driver.find_element(By.ID, "bty_16").click()
  driver.find_element(By.ID, "bty_5").click()
  driver.find_element(By.ID, "bty_6").click()
  driver.find_element(By.ID, "bty_7").click()
  driver.find_element(By.ID, "bty_8").click()
  bbs_title = driver.find_element(By.NAME, "bbs_title")
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", detail_area)
  time.sleep(0.5)
  human_type(driver, bbs_title, post_title)
  time.sleep(0.5)
  human_type(driver, driver.find_element(By.ID, "bbs_comment1"), post_content)
  driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", driver.find_element(By.ID, "wri"))
  time.sleep(1)
  driver.find_element(By.ID, "wri").click()
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  time.sleep(1)
  print(f"掲示板新規投稿完了（{pref_name} {city_name}）")
  return True

def _post_copy_with_area(driver, wait, pref_name, city_name):
  """「過去の書込のコピー・削除」ページから「地域を変えてコピー」で指定地域に投稿する"""
  line_bottoms = driver.find_elements(By.CLASS_NAME, "line_bottom")
  for line_bottom in line_bottoms:
    if "地域を変えてコピー" in line_bottom.text:
      line_bottom.click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      # 都道府県を変更
      pref_select = driver.find_element(By.ID, "prech")
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", pref_select)
      time.sleep(0.5)
      Select(pref_select).select_by_visible_text(pref_name)
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      # 市区町村を選択
      detail_area = driver.find_element(By.ID, "citych")
      Select(detail_area).select_by_visible_text(city_name)
      time.sleep(0.5)
      max_reception_count = driver.find_element(By.NAME, "max_reception_count")
      Select(max_reception_count).select_by_visible_text("5通")
      time.sleep(1)
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", driver.find_element(By.ID, "wri"))
      time.sleep(10)
      driver.find_element(By.ID, "wri").click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      print(f"掲示板投稿完了（{pref_name} {city_name}）")
      return True
  print("「地域を変えてコピー」リンクが見つかりません")
  return False

def _post_multi_nearby(driver, wait, post_title, post_content, prefs, count):
  """nearby_prefs から count 件サンプリングして地域違いで投稿する（コピー失敗時は新規投稿）"""
  chosen = random.sample(prefs, count)
  for chosen_pref in chosen:
    if _go_to_post_list(driver, wait):
      if not _post_copy_with_area(driver, wait, chosen_pref, "全域"):
        _post_new_with_area(driver, wait, post_title, post_content, chosen_pref, "全域")
    else:
      _post_new_with_area(driver, wait, post_title, post_content, chosen_pref, "全域")

def _go_to_post_list(driver, wait):
  """過去の書込のコピー・削除ページへ遷移する"""
  if not get_header_menu(driver, "掲示板投稿"):
    driver.get("https://pcmax.jp/mobile/bbs_write.php")
    wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
  text_right = driver.find_elements(By.CLASS_NAME, "text_right")
  if text_right:
    copy_links = text_right[0].find_elements(By.TAG_NAME, "a")
    if copy_links:
      copy_links[0].click()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
      return True
  print("過去の書込リンクが見つかりません")
  return False

def _delete_all_posts(driver, wait):
  """掲示板一覧画面で既存投稿を全削除する。事前に _go_to_post_list で一覧画面に遷移済みであること。"""
  count = 0
  while True:
    line_bottoms = driver.find_elements(By.CLASS_NAME, "line_bottom")
    delete_url = None
    for lb in line_bottoms:
      for a in lb.find_elements(By.TAG_NAME, "a"):
        href = a.get_attribute("href") or ""
        m = re.search(r'dispMenu\((\d+),(\d+),(\d+)\)', href)
        if m:
          sfid_match = re.search(r'sfid=([a-f0-9]+)', driver.current_url)
          sfid = sfid_match.group(1) if sfid_match else ""
          delete_url = f"https://pcmax.jp/mobile/bbs_write.php?delete=1&pref_no={m.group(1)}&bbs_category={m.group(2)}&bbs_id={m.group(3)}&page=1&sfid={sfid}"
          break
      if delete_url:
        break
    if not delete_url:
      break
    driver.get(delete_url)
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
    count += 1
    if not _go_to_post_list(driver, wait):
      break
  return count

def re_post(driver, wait, post_title, post_content):
  post_area_tokyo = ["千代田区",  "文京区",
                   "品川区", "目黒区", "大田区", "世田谷区", "渋谷区",
                   "杉並区", "豊島区",  "荒川区", "板橋区", "練馬区",
                    "武蔵野市",  "西東京市", "三鷹市", "調布市", "小金井市", "小平市",
                    "立川市", "八王子市",  "府中市",
                   ]
  nearby_prefs = ["神奈川県", "埼玉県", "千葉県"]
  if not _go_to_post_list(driver, wait):
    print("re_post: 掲示板一覧へ遷移失敗")
    return
  list_photo = driver.find_elements(By.CLASS_NAME, "list_photo")
  print(f"re_post: 既存投稿数 = {len(list_photo)}")

  if len(list_photo) >= 1:
    posted_date_elems = driver.find_elements(By.CLASS_NAME, "font_size")
    if posted_date_elems:
      try:
        date_numbers = re.findall(r'\d+', posted_date_elems[0].text)
        current_year = datetime.now().year
        last_post = datetime(current_year, int(date_numbers[0]), int(date_numbers[1]), int(date_numbers[2]), int(date_numbers[3]))
        elapsed = datetime.today() - last_post
        print(f"前回の投稿からの経過時間: {elapsed}")
        if elapsed < timedelta(hours=2):
          print("前回投稿から2時間未満のため再投稿しません")
          return
      except (ValueError, IndexError) as e:
        print(f"⚠️ 投稿日時パース失敗、続行: {e}")
    deleted = _delete_all_posts(driver, wait)
    print(f"既存投稿{deleted}件を削除しました")

  chosen_city = random.choice(post_area_tokyo)
  print(f"新規投稿します（東京都 {chosen_city}）")
  _post_new_with_area(driver, wait, post_title, post_content, "東京都", chosen_city)
  print("東京投稿完了 → 近隣県に2件追加投稿します（合計3件）")
  _post_multi_nearby(driver, wait, post_title, post_content, nearby_prefs, 2)

def make_footprint(name, driver, footprint_count, iikamo_count):
  import urllib.parse
  current_step = 0
  wait = WebDriverWait(driver, 10)
  search_edit = {
    "y_age": [18],
    "o_age": [29,34,30, 60],
    "m_height": [170,175],
    "area_flug": 2,
    "search_target": ["送信歴無し"],
    "exclude_words": ["不倫・浮気", "エロトーク・TELH", "SMパートナー", "写真・動画撮影", "同性愛", "アブノーマル"],
    "search_body_type": ["スリム", "やや細め", "普通", "ふくよか", "太め" ],
    "annual_income":["200万円未満", "200万円以上〜400万円未満", "指定なし"]
  }
  if name == "ひろみ":
    search_edit["o_age"] = [34, 60]
    print(f"特殊設定　{name}　年齢{search_edit['y_age']}~{search_edit['o_age']}")
  catch_warning_pop(name, driver)
  if not profile_search(driver, search_edit, skip_body_type=True):
    return
  wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  # # 地域セレクト: 東京都50%、栃木/静岡/群馬/埼玉/千葉/神奈川 各約8%
  # _area_pool    = ["東京都", "栃木県", "静岡県", "群馬県", "埼玉県", "千葉県", "神奈川県"]
  # _area_weights = [28, 12, 12, 12, 12, 12, 12]
  # chosen_area = random.choices(_area_pool, weights=_area_weights)[0]
  # try:
  #   from urllib.parse import urljoin
  #   base_url = driver.current_url
  #   area_url = driver.execute_script("""
  #     var sel = document.querySelectorAll('select')[0];
  #     if (!sel) return null;
  #     for (var i = 0; i < sel.options.length; i++) {
  #       if (sel.options[i].text.trim() === arguments[0]) {
  #         return sel.options[i].value;
  #       }
  #     }
  #     // デバッグ用: 全オプションを表示
  #     var opts = [];
  #     for (var j = 0; j < sel.options.length; j++) { opts.push(sel.options[j].text.trim()); }
  #     return '__OPTIONS__:' + opts.join(',');
  #   """, chosen_area)
  #   if area_url and not str(area_url).startswith('__OPTIONS__:'):
  #     driver.get(urljoin(base_url, area_url))
  #     wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  #     time.sleep(1)
  #     # 地域選択できたか確認
  #     selected_area = driver.execute_script("""
  #       var sel = document.querySelectorAll('select')[0];
  #       if (!sel) return null;
  #       return sel.options[sel.selectedIndex].text.trim();
  #     """)
  #     if selected_area != chosen_area:
  #       print(f"{name} 地域選択NG（期待:{chosen_area} 実際:{selected_area}）→ 再試行")
  #       area_url2 = driver.execute_script("""
  #         var sel = document.querySelectorAll('select')[0];
  #         if (!sel) return null;
  #         for (var i = 0; i < sel.options.length; i++) {
  #           if (sel.options[i].text.trim() === arguments[0]) {
  #             return sel.options[i].value;
  #           }
  #         }
  #         return null;
  #       """, chosen_area)
  #       if area_url2:
  #         driver.get(urljoin(base_url, area_url2))
  #         wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
  #         time.sleep(1)
  #         selected_area = driver.execute_script("""
  #           var sel = document.querySelectorAll('select')[0];
  #           if (!sel) return null;
  #           return sel.options[sel.selectedIndex].text.trim();
  #         """)
  #         print(f"{name} 再試行後の地域: {selected_area}")
  #       else:
  #         print(f"{name} 再試行用URLが取得できませんでした")
  #     if selected_area != chosen_area:
  #       print(f"{name} ⚠️ 地域選択最終NG（期待:{chosen_area} 実際:{selected_area}）→ そのまま続行")
  #     else:
  #       print(f"{name} ✅ 検索地域: {selected_area}")
  #   elif area_url and str(area_url).startswith('__OPTIONS__:'):
  #     opts = area_url.replace('__OPTIONS__:', '')
  #     print(f"{name} ⚠️ 地域オプションに '{chosen_area}' が見つかりません。利用可能: {opts}")
  #   else:
  #     print(f"{name} ⚠️ セレクト要素が見つかりません（指定無しで続行）")
  # except Exception as e:
  #   print(f"{name} 地域セレクトエラー: {e}")
  #   traceback.print_exc()
  user_list = driver.find_elements(By.CLASS_NAME, 'profile_card')
  user_list_url = driver.current_url
  ft_cnt = 0
  # やり取りあるか確認
  while ft_cnt < footprint_count:
    if current_step < len(user_list):
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", user_list[current_step])
      time.sleep(0.8)
      exchange = user_list[current_step].find_elements(By.CLASS_NAME, value="exchange")
      user_name = user_list[current_step].find_elements(By.CLASS_NAME, value="name")[0].text
      if len(exchange):
        print(f"やり取り有り　{user_name}")
        current_step += 1
        continue   
      if "linkleweb" in driver.current_url:
        user_info = user_list[current_step].find_elements(By.CLASS_NAME, value="user_info")[0].text
      elif "pcmax" in driver.current_url:
        user_info = user_name
      user_age =  user_list[current_step].find_elements(By.CLASS_NAME, value="age")[0].text
      user_area = user_list[current_step].find_elements(By.CLASS_NAME, value="conf")[0].text.replace("登録地域", "")
      age_num_m = re.search(r'(\d+)', user_age)
      # if age_num_m and int(age_num_m.group(1)) > 34:
      #   print(f"年齢スキップ {user_name} {user_age}")
      #   current_step += 1
      #   continue
      user_list[current_step].find_element(By.CLASS_NAME, "profile_link_btn").click()   
      catch_warning_pop(name, driver)
      iikamo_text = ""
      if iikamo_count > 0:
        # type1 いいかも
        # type4 いいかもありがとう
        # type5 いいかもありがとう済み
        arleady_iikamo = driver.find_elements(By.CLASS_NAME, 'type5')
        iikamo = driver.find_elements(By.CLASS_NAME, 'type1')
        iikamo_arigatou = driver.find_elements(By.CLASS_NAME, 'type4')  
        if len(arleady_iikamo):
          iikamo_text = f"いいかも済み"
          # print(f"いいかも済み  ユーザー名:{user_name} {user_area} ")
        elif len(iikamo):
          iikamo[0].click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          iikamo_count -= 1
          iikamo_text = f"いいかも"
          # print(f"いいかも  ユーザー名:{user_info} {user_area} ")
        elif len(iikamo_arigatou):
          iikamo_arigatou[0].click()
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          iikamo_count -= 1
          iikamo_text = "いいかもありがとう"
          # print(f"いいかもありがとう  ユーザー名:{user_info} {user_area}")
      # メモ登録（地域セレクト） ※地域セレクト無効化中のためスキップ
      # try:
      #   uid_m = re.search(r'user_id=(\d+)', driver.current_url)
      #   if uid_m:
      #     area_short = re.sub(r'[都道府県]$', '', chosen_area)
      #     encoded_memo = urllib.parse.quote(f"地域セレクト{area_short}", encoding='shift_jis')
      #     driver.execute_script(
      #       f"$.get('https://pcmax.jp/mobile/memo_reg.php?memo_user_id={uid_m.group(1)}&memo={encoded_memo}&regist=1');"
      #     )
      #     time.sleep(0.3)
      # except Exception as e:
      #   print(f"{name} メモ登録エラー: {e}")
      footprint_now = datetime.now().strftime('%m/%d %H:%M:%S')
      current_step += 1  
      ft_cnt += 1
      print(f"{ft_cnt}件 {iikamo_text} {user_info}{user_age} {user_area} {footprint_now}")  
      # プロフィール滞在（1件ごとに引き直す。以前は関数冒頭で1回だけ引き、
      # 全件同じ間隔になって機械的に見えていた）。3段階:
      #   30% 興味なし → すぐ離れる（流して次へ。手動でも普通にある）
      #   55% 通常     → 短く滞在
      #   15% 興味あり → 少しスクロールして長めに読む
      r_dwell = random.random()
      if r_dwell < 0.30:
        time.sleep(random.uniform(0.8, 2.5))
      elif r_dwell < 0.85:
        time.sleep(random.uniform(2.5, 6.0))
      else:
        try:
          from widget.happymail import human_scroll
          human_scroll(driver, random.randint(1, 2))
        except Exception:
          pass
        time.sleep(random.uniform(4.0, 9.0))
    else:
      print("足跡付けのユーザーがいません")
      print(current_step)
      print(len(user_list))
      driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(4)
      user_list = driver.find_elements(By.CLASS_NAME, 'profile_card')
      print("スクロールした")
      print(current_step)
      print(len(user_list))
      if current_step >= len(user_list):
        driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
        wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
        time.sleep(4)
        print("もう一回スクロールした")
        print(current_step)
        print(len(user_list))
        if current_step > len(user_list):
          print("スクロールしてもユーザーがいなかった")
          print(driver.current_url)
          profile_search(driver, search_edit)
          wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
          user_list_url = driver.current_url
          current_step = 0
        else:
          user_list[current_step].find_element(By.CLASS_NAME, "profile_link_btn").click()   
          footprint_now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
          print(f"2スクロールしてから足跡付け {current_step}件 {footprint_now}")    
          time.sleep(0.6)
      else:
        continue
    reload_cnt = 0
    while not user_list_url in driver.current_url:
      # driver.get(user_list_url)
      driver.back()
      wait.until(lambda driver: driver.execute_script('return document.readyState') == 'complete')
      time.sleep(random.uniform(0.5, 1.3))
      user_list = driver.find_elements(By.CLASS_NAME, 'profile_card')
      reload_cnt += 1
      if reload_cnt > 4:
        print(f"{name} 足跡付けのユーザー一覧に戻れません({reload_cnt}回)")
        break

def make_footprint_shinjin(name, driver, footprint_count=5, iikamo_count=0):
  """新人プロフィール検索から足跡をつける。東京→他地域を2回繰り返す"""
  wait = WebDriverWait(driver, 10)
  _area_pool = ["栃木県", "静岡県", "群馬県", "埼玉県", "千葉県", "神奈川県"]
  areas = ["東京都"] + random.sample(_area_pool, 2)
  catch_warning_pop(name, driver)

  for area in areas:
    # TOPページに移動して新人プロフィール検索をクリック
    if "pcmax" in driver.current_url:
      driver.get("https://pcmax.jp/pcm/index.php")
    elif "linkleweb" in driver.current_url:
      driver.get("https://linkleweb.jp/pcm/member.php")
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
    # 新人プロフィール検索リンクをクリック
    links = driver.find_elements(By.TAG_NAME, "a")
    clicked = False
    for link in links:
      if "新人プロフィール検索" in link.text:
        link.click()
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        clicked = True
        break
    if not clicked:
      print(f"{name} 新人プロフィール検索リンクが見つかりません")
      return

    # 地域を変更（selectの最初の要素で地域URLを選択）
    if area != "東京都":
      try:
        area_select = driver.find_elements(By.TAG_NAME, "select")[0]
        options = area_select.find_elements(By.TAG_NAME, "option")
        for opt in options:
          if opt.text.strip() == area:
            area_url = opt.get_attribute("value")
            from urllib.parse import urljoin
            driver.get(urljoin(driver.current_url, area_url))
            wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
            time.sleep(1)
            break
      except Exception as e:
        print(f"{name} 地域変更エラー({area}): {e}")
        continue

    print(f"{name} 新人足跡付け開始: {area}")
    user_list_url = driver.current_url
    user_list = driver.find_elements(By.CLASS_NAME, "profile_card")
    ft_cnt = 0
    current_step = 0
    area_iikamo_count = iikamo_count  # 地域ごとにリセット
    random_wait = random.uniform(0.1, 3.4)

    while ft_cnt < footprint_count:
      if current_step >= len(user_list):
        driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        time.sleep(3)
        user_list = driver.find_elements(By.CLASS_NAME, "profile_card")
        if current_step >= len(user_list):
          print(f"{name} {area} これ以上ユーザーがいません({ft_cnt}件)")
          break

      card = user_list[current_step]
      driver.execute_script("arguments[0].scrollIntoView({block: 'center', inline: 'center'});", card)
      time.sleep(0.4)

      # やり取りありスキップ
      exchange = card.find_elements(By.CLASS_NAME, "exchange")
      if exchange:
        current_step += 1
        continue

      # 年齢チェック
      try:
        user_name = card.find_elements(By.CLASS_NAME, "name")[0].text
        user_age = card.find_elements(By.CLASS_NAME, "age")[0].text
        age_m = re.search(r'(\d+)', user_age)
        if age_m and int(age_m.group(1)) > 34:
          current_step += 1
          continue
      except Exception:
        current_step += 1
        continue

      # プロフィールを見る
      try:
        card.find_element(By.CLASS_NAME, "profile_link_btn").click()
        catch_warning_pop(name, driver)
      except Exception:
        current_step += 1
        continue

      # いいかも処理
      iikamo_text = ""
      if area_iikamo_count > 0:
        arleady_iikamo = driver.find_elements(By.CLASS_NAME, 'type5')
        iikamo = driver.find_elements(By.CLASS_NAME, 'type1')
        iikamo_arigatou = driver.find_elements(By.CLASS_NAME, 'type4')
        if len(arleady_iikamo):
          iikamo_text = "いいかも済み"
        elif len(iikamo):
          iikamo[0].click()
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          area_iikamo_count -= 1
          iikamo_text = "いいかも"
        elif len(iikamo_arigatou):
          iikamo_arigatou[0].click()
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          area_iikamo_count -= 1
          iikamo_text = "いいかもありがとう"

      footprint_now = datetime.now().strftime('%m/%d %H:%M:%S')
      ft_cnt += 1
      current_step += 1
      user_area = ""
      try:
        user_area = card.find_elements(By.CLASS_NAME, "conf")[0].text.replace("登録地域", "")
      except Exception:
        pass
      print(f"  {ft_cnt}件 {iikamo_text} {user_name}{user_age} {user_area} {footprint_now}")
      # 滞在は1件ごとに引き直す（冒頭の random_wait は使い回しで機械的だった）
      time.sleep(random.uniform(0.1, 3.4))

      # 検索結果ページに戻る
      if user_list_url not in driver.current_url:
        driver.get(user_list_url)
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        user_list = driver.find_elements(By.CLASS_NAME, "profile_card")

    print(f"{name} 新人足跡付け完了: {area} {ft_cnt}件")


def make_footprint_keyword(name, driver, footprint_count=5, iikamo_count=0):
  """プロフィール検索フォームで キーワード + 都道府県(東京+近隣からランダム3県=計4県)
  + 年齢(18〜34) + 送信歴無し を設定し、「この条件で検索する」で検索。
  結果に順に足跡付け（+いいかも）する。※サイト側の仕様で都道府県は最大4つ。"""
  wait = WebDriverWait(driver, 10)
  KEYWORDS = ["童貞", "未経験", "女性慣れ"]
  # 近隣県の pref[] value: 神奈川23, 埼玉24, 千葉25, 茨城19, 栃木20, 群馬21
  _NEARBY_PAIRS = [("23", "神奈川県"), ("24", "埼玉県"), ("25", "千葉県"),
                   ("19", "茨城県"), ("20", "栃木県"), ("21", "群馬県")]
  nearby_pick = random.sample(_NEARBY_PAIRS, 3)
  TARGET_PREF_VALUES = {"22"} | {v for v, _ in nearby_pick}
  TARGET_AREAS = {"東京都"} | {n for _, n in nearby_pick}
  AGE_MIN, AGE_MAX = 18, 34
  random_wait = random.uniform(3.4, 6.4)
  keyword = random.choice(KEYWORDS)
  print(f"{name} 対象地域: {sorted(TARGET_AREAS)} キーワード: {keyword}")

  catch_warning_pop(name, driver)

  # プロフィール検索フォームへ直接遷移
  if "linkleweb" in driver.current_url:
    driver.get("https://linkleweb.jp/mobile/profile_reference.php")
  else:
    driver.get("https://pcmax.jp/mobile/profile_reference.php")
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1)

  # 都道府県チェック（東京+近隣6県のみ）
  for cb in driver.find_elements(By.CSS_SELECTOR, "input[name='pref[]']"):
    v = cb.get_attribute("value")
    want = v in TARGET_PREF_VALUES
    if cb.is_selected() != want:
      human_click(driver, cb)

  # 送信歴無しをチェック
  nt = driver.find_elements(By.CSS_SELECTOR, "input[name='no_transmit']")
  if nt and not nt[0].is_selected():
    human_click(driver, nt[0])

  # 年齢範囲
  try:
    Select(driver.find_element(By.NAME, "from_age")).select_by_visible_text(f"{AGE_MIN}歳")
    Select(driver.find_element(By.NAME, "to_age")).select_by_visible_text(f"{AGE_MAX}歳")
  except Exception as e:
    print(f"{name} 年齢設定エラー: {e}")

  # キーワードを phrase 入力欄に入力
  try:
    phrase = driver.find_element(By.CSS_SELECTOR, "input[name='phrase']")
    phrase.clear()
    phrase.send_keys(keyword)
  except Exception as e:
    print(f"{name} キーワード入力エラー: {e}")

  # 「この条件 で 検索 する」ボタンをクリック
  clicked = False
  for btn in driver.find_elements(By.TAG_NAME, "button"):
    if "条件" in btn.text and "検索" in btn.text:
      driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
      time.sleep(0.4)
      btn.click()
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1.5)
      clicked = True
      break
  if not clicked:
    print(f"{name} ❌ 「この条件で検索する」ボタンが見つかりません")
    return

  user_list_url = driver.current_url
  user_list = driver.find_elements(By.CLASS_NAME, 'profile_card')
  if not user_list:
    print(f"{name} 検索結果が0件")
    return

  ft_cnt = 0
  current_step = 0

  while ft_cnt < footprint_count:
    if current_step >= len(user_list):
      driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(3)
      user_list = driver.find_elements(By.CLASS_NAME, 'profile_card')
      if current_step >= len(user_list):
        print(f"{name} 検索結果終端: 付け数={ft_cnt}")
        return
      continue

    card = user_list[current_step]
    try:
      driver.execute_script("arguments[0].scrollIntoView({block:'center'});", card)
      time.sleep(0.4)

      if card.find_elements(By.CLASS_NAME, "exchange"):
        nm_els = card.find_elements(By.CLASS_NAME, "name")
        print(f"やり取り有り {nm_els[0].text if nm_els else ''}")
        current_step += 1
        continue

      name_els = card.find_elements(By.CLASS_NAME, "name")
      age_els = card.find_elements(By.CLASS_NAME, "age")
      conf_els = card.find_elements(By.CLASS_NAME, "conf")
      if not (name_els and age_els and conf_els):
        current_step += 1
        continue
      user_name = name_els[0].text
      user_age_text = age_els[0].text
      user_area_text = conf_els[0].text.replace("登録地域", "").strip()

      age_m = re.search(r'(\d+)', user_age_text)
      if age_m:
        age_n = int(age_m.group(1))
        if age_n < AGE_MIN or age_n > AGE_MAX:
          print(f"年齢スキップ {user_name} {user_age_text}")
          current_step += 1
          continue

      matched_area = next((a for a in TARGET_AREAS if a in user_area_text), None)
      if matched_area is None:
        print(f"地域スキップ {user_name} {user_area_text}")
        current_step += 1
        continue

      card.find_element(By.CLASS_NAME, "profile_link_btn").click()
      catch_warning_pop(name, driver)

      iikamo_text = ""
      if iikamo_count > 0:
        arleady_iikamo = driver.find_elements(By.CLASS_NAME, 'type5')
        iikamo = driver.find_elements(By.CLASS_NAME, 'type1')
        iikamo_arigatou = driver.find_elements(By.CLASS_NAME, 'type4')
        if arleady_iikamo:
          iikamo_text = "いいかも済み"
        elif iikamo:
          iikamo[0].click()
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          iikamo_count -= 1
          iikamo_text = "いいかも"
        elif iikamo_arigatou:
          iikamo_arigatou[0].click()
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          iikamo_count -= 1
          iikamo_text = "いいかもありがとう"

      now_str = datetime.now().strftime('%m/%d %H:%M:%S')
      current_step += 1
      ft_cnt += 1
      print(f"{ft_cnt}件 {iikamo_text} {user_name}{user_age_text} {user_area_text} {now_str}")
      # 滞在は1件ごとに引き直す（冒頭の random_wait は使い回しで機械的だった）
      time.sleep(random.uniform(3.4, 6.4))

      if user_list_url not in driver.current_url:
        driver.get(user_list_url)
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
      user_list = driver.find_elements(By.CLASS_NAME, 'profile_card')
    except Exception as e:
      print(f"{name} カード処理エラー: {e}")
      current_step += 1
      continue


def make_footprint_imahima(name, driver, footprint_count, iikamo_count=0):
  """いまヒマリストページで34歳以下のユーザーに足跡をつける"""
  import urllib.parse
  wait = WebDriverWait(driver, 15)

  def _go_to_city_page(pref_name):
    """basic_info_change → profile_reg?city=1 へ遷移"""
    driver.get("https://pcmax.jp/mobile/basic_info_change.php?area=1")
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    wait.until(EC.presence_of_element_located((By.NAME, "area_pref_no")))
    time.sleep(1)
    Select(driver.find_element(By.NAME, "area_pref_no")).select_by_visible_text(pref_name)
    time.sleep(0.5)
    driver.find_element(By.ID, "image_button2").click()
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    wait.until(EC.presence_of_element_located((By.ID, "prech")))
    time.sleep(2)

  def _select_city(city_sel_id, city_text):
    """都道府県変更後に詳細地域を選択（選択して下さいの場合はスキップ）"""
    if city_text == "選択して下さい":
      return
    try:
      city_sel = Select(driver.find_element(By.ID, city_sel_id))
      city_sel.select_by_visible_text(city_text)
      time.sleep(0.3)
    except Exception:
      pass

  def _read_activity_areas():
    """現在の活動地域3つを読み取って返す"""
    driver.get("https://pcmax.jp/mobile/basic_info_change.php?area=1")
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    wait.until(EC.presence_of_element_located((By.NAME, "area_pref_no")))
    time.sleep(1)
    pref1 = Select(driver.find_element(By.NAME, "area_pref_no")).first_selected_option.text
    _go_to_city_page(pref1)
    areas = {}
    for i, (pref_id, city_id) in enumerate([("prech","city_id_1"),("prech2","city_id_2"),("prech3","city_id_3")], 1):
      areas[f"pref{i}"] = Select(driver.find_element(By.ID, pref_id)).first_selected_option.text
      areas[f"city{i}"] = Select(driver.find_element(By.ID, city_id)).first_selected_option.text
    return areas

  def _set_activity_areas(areas):
    """保存したエリアデータで3つすべてを設定して送信"""
    _go_to_city_page(areas["pref1"])
    wait.until(EC.presence_of_element_located((By.ID, "prech")))
    # エリア1
    Select(driver.find_element(By.ID, "prech")).select_by_visible_text(areas["pref1"])
    time.sleep(1)
    _select_city("city_id_1", areas["city1"])
    # エリア2
    wait.until(EC.presence_of_element_located((By.ID, "prech2")))
    Select(driver.find_element(By.ID, "prech2")).select_by_visible_text(areas["pref2"])
    time.sleep(1)
    _select_city("city_id_2", areas["city2"])
    # エリア3
    wait.until(EC.presence_of_element_located((By.ID, "prech3")))
    Select(driver.find_element(By.ID, "prech3")).select_by_visible_text(areas["pref3"])
    time.sleep(1)
    _select_city("city_id_3", areas["city3"])
    driver.find_element(By.ID, "p_reg_btn").click()
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(1)

  # 現在の活動地域を保存
  original_areas = None
  _area_pool    = ["東京都", "栃木県", "静岡県", "群馬県", "埼玉県", "千葉県", "神奈川県"]
  _area_weights = [28, 12, 12, 12, 12, 12, 12]
  chosen_area = random.choices(_area_pool, weights=_area_weights)[0]
  try:
    driver.get("https://pcmax.jp/mobile/basic_info_change.php?area=1")
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
    original_areas = _read_activity_areas()
    print(f"{name} 活動地域保存: {original_areas}")
    # 新しい地域に変更（エリア1のみ、詳細なし）
    _go_to_city_page(chosen_area)
    Select(driver.find_element(By.ID, "prech")).select_by_visible_text(chosen_area)
    time.sleep(1)
    driver.find_element(By.ID, "p_reg_btn").click()
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(1)
    print(f"{name} 活動地域変更: {chosen_area}")
  except Exception as e:
    print(f"{name} 活動地域変更エラー: {e}")

  # 活動地域が正しく変更されたか確認
  try:
    current_areas = _read_activity_areas()
    current_pref = current_areas.get("pref1", "")
    if current_pref != chosen_area:
      print(f"{name} 活動地域変更が反映されていません: 期待={chosen_area}, 実際={current_pref} → 再設定")
      _go_to_city_page(chosen_area)
      Select(driver.find_element(By.ID, "prech")).select_by_visible_text(chosen_area)
      time.sleep(1)
      driver.find_element(By.ID, "p_reg_btn").click()
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1)
    else:
      print(f"{name} 活動地域確認OK: {current_pref}")
  except Exception as e:
    print(f"{name} 活動地域確認エラー: {e}")

  # TOPページへ移動してリンクを取得
  top_url = "https://pcmax.jp/pcm/index.php" if "pcmax" in driver.current_url else "https://linkleweb.jp/pcm/index.php"
  driver.get(top_url)
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1)
  try:
    link = driver.find_element(By.CSS_SELECTOR, "a[href*='profile_reference.php?direct2=1&sort=3']")
    link.click()
  except Exception as e:
    print(f"{name} いまヒマリンクエラー: {e}")
    # 活動地域を復元してからreturn
    if original_areas:
      try:
        _set_activity_areas(original_areas)
        print(f"{name} 活動地域復元: {original_areas}")
      except Exception as e2:
        print(f"{name} 活動地域復元エラー: {e2}")
    return 0
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(1)

  list_url = driver.current_url
  visited_ids = set()
  ft_cnt = 0
  encoded_memo = urllib.parse.quote("いまヒマリスト", encoding='shift_jis')

  while ft_cnt < footprint_count:
    links = driver.find_elements(By.CSS_SELECTOR, "a[href*='profile_detail']")
    targets = []
    for lnk in links:
      href = lnk.get_attribute("href") or ""
      uid_m = re.search(r'user_id=(\d+)', href)
      if not uid_m:
        continue
      uid = uid_m.group(1)
      if uid in visited_ids:
        continue
      link_text = lnk.text
      age_m = re.search(r'(\d+)歳', link_text)
      if not age_m:
        continue
      age = int(age_m.group(1))
      if age > 34:
        visited_ids.add(uid)
        continue
      targets.append((uid, href, age, link_text))

    if not targets:
      # 次ページボタン（▶三角）をクリック
      driver.execute_script('window.scrollTo(0, document.body.scrollHeight)')
      time.sleep(1)
      # 現在のページ番号を取得して次ページリンクを探す
      import re as _re
      current_page_m = _re.search(r'[?&]page=(\d+)', driver.current_url)
      current_page = int(current_page_m.group(1)) if current_page_m else 1
      next_page = current_page + 1
      next_btn = driver.find_elements(By.CSS_SELECTOR, f"a[href*='page={next_page}']")
      if next_btn:
        print(f"{name} 次ページへ移動 (page {next_page})")
        next_btn[0].click()
        wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
        time.sleep(1)
        list_url = driver.current_url
        continue
      print(f"{name} いまヒマ足跡付け終了（対象ユーザーなし・次ページなし） {ft_cnt}件")
      break

    for uid, href, age, link_text in targets:
      if ft_cnt >= footprint_count:
        break
      visited_ids.add(uid)
      driver.get(href)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(random.uniform(0.8, 2.0))
      # いいかも処理
      iikamo_text = ""
      if iikamo_count > 0:
        arleady_iikamo = driver.find_elements(By.CLASS_NAME, 'type5')
        iikamo = driver.find_elements(By.CLASS_NAME, 'type1')
        iikamo_arigatou = driver.find_elements(By.CLASS_NAME, 'type4')
        if arleady_iikamo:
          iikamo_text = "いいかも済み"
        elif iikamo:
          iikamo[0].click()
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          iikamo_count -= 1
          iikamo_text = "いいかも"
        elif iikamo_arigatou:
          iikamo_arigatou[0].click()
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(0.7)
          iikamo_count -= 1
          iikamo_text = "いいかもありがとう"
      # メモ確認：いまヒマリスト済みならスキップ
      try:
        memo_edit = driver.find_elements(By.CLASS_NAME, 'memo_edit')
        if memo_edit and "いまヒマリスト" in memo_edit[0].text:
          display_name = re.sub(r'\s*\d+歳.*', '', link_text.split('\n')[0])[:12]
          print(f"{name} スキップ（いまヒマリスト済み） {display_name} {age}歳")
          driver.get(list_url)
          wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
          time.sleep(1)
          continue
      except Exception as e:
        print(f"{name} メモ確認エラー: {e}")
      # メモ登録
      try:
        driver.execute_script(
          f"$.get('https://pcmax.jp/mobile/memo_reg.php?memo_user_id={uid}&memo={encoded_memo}&regist=1');"
        )
        time.sleep(0.5)
      except Exception as e:
        print(f"{name} メモ登録エラー: {e}")
      ft_cnt += 1
      display_name = re.sub(r'\s*\d+歳.*', '', link_text.split('\n')[0])[:12]
      print(f"{name} いまヒマ足跡 {ft_cnt}件 {display_name} {age}歳 {datetime.now().strftime('%m/%d %H:%M:%S')}")
      driver.get(list_url)
      wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
      time.sleep(1)

  # 活動地域を元に戻す
  if original_areas:
    try:
      _set_activity_areas(original_areas)
      print(f"{name} 活動地域復元: {original_areas}")
      # 復元後に確認
      restored = _read_activity_areas()
      if restored.get("pref1") != original_areas.get("pref1"):
        print(f"{name} 活動地域復元失敗: 期待={original_areas.get('pref1')}, 実際={restored.get('pref1')} → 再試行")
        _set_activity_areas(original_areas)
        print(f"{name} 活動地域再復元完了")
      else:
        print(f"{name} 活動地域復元確認OK: {restored.get('pref1')}")
      original_areas = None
    except Exception as e:
      print(f"{name} 活動地域復元エラー: {e}")

  return ft_cnt


def pcmax_profile_edit(chara_data, driver, wait):
  """
  PCMAXのプロフィールを編集する関数
  1. profile_reg.php でプロフィール情報を入力して送信
  2. basic_info_change.php?name=1 でニックネームを修正
  3. basic_info_change.php?work=1 で職業を修正
  """
  name = chara_data['name']

  def set_select_by_name(field_name, value):
    try:
      el = driver.find_element(By.NAME, field_name)
      sel = Select(el)
      sel.select_by_visible_text(str(value))
      print(f'  {field_name} = {value} ✓')
    except Exception as e:
      print(f'  {field_name} = {value} ✗ ({e})')

  # 1. プロフィール編集ページへ移動
  driver.get('https://pcmax.jp/mobile/profile_reg.php')
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)

  # 2. フォームに入力
  set_select_by_name('height', chara_data['height'])
  set_select_by_name('body_type', chara_data['body_shape'])
  set_select_by_name('taste', chara_data['car_ownership'])
  set_select_by_name('smoke', chara_data['smoking'])
  set_select_by_name('spare_time', chara_data['freetime'])
  set_select_by_name('dirty_minded', chara_data['ecchiness_level'])
  set_select_by_name('drinking', chara_data['sake'])
  set_select_by_name('dating_process', chara_data['process_before_meeting'])
  set_select_by_name('dating_payment', chara_data['first_date_cost'])
  set_select_by_name('dating_travel', chara_data['travel'])
  set_select_by_name('birth_pref_no', chara_data['birth_place'])
  set_select_by_name('academic_background', chara_data['education'])
  set_select_by_name('housemate', chara_data['roommate'])
  set_select_by_name('marriage', chara_data['marry'])
  set_select_by_name('children', chara_data['child'])
  set_select_by_name('housework', chara_data['housework'])
  set_select_by_name('sociality', chara_data['sociability'])

  # 自己PR（絵文字などBMP外文字対応：JS本文に\uXXXXエスケープで直接埋め込む）
  try:
    el = driver.find_element(By.NAME, 'self_pr')
    js_value = json.dumps(chara_data['self_promotion'] or '', ensure_ascii=True)
    driver.execute_script(
      f"var el = arguments[0];"
      f"el.value = {js_value};"
      f"el.dispatchEvent(new Event('input', {{bubbles:true}}));"
      f"el.dispatchEvent(new Event('change', {{bubbles:true}}));",
      el
    )
    print('  self_pr 入力完了 ✓')
  except Exception as e:
    print(f'  self_pr ✗ ({e})')

  # 活動エリア（都道府県）→ 活動エリア詳細（市区町村）
  # name属性なしのselectが活動エリア・活動エリア詳細
  try:
    selects = driver.find_elements(By.TAG_NAME, 'select')
    nameless = [s for s in selects if not (s.get_attribute('name') or '').strip()]
    activity_area = chara_data.get('activity_area')
    detail_area = chara_data.get('detail_activity_area')
    # activity_areaがNoneの場合、detail_areaが現在の都道府県候補に含まれるかをチェック
    if not activity_area and detail_area and len(nameless) >= 2:
      try:
        current_options = [o.text for o in Select(nameless[1]).options]
        if detail_area not in current_options:
          # 現在の都道府県には含まれないので、東京都にfallback
          activity_area = '東京都'
          print(f'  ⚠ activity_area未設定 + 現都道府県に「{detail_area}」なし → {activity_area}にfallback')
      except Exception:
        pass
    if activity_area and len(nameless) >= 1:
      Select(nameless[0]).select_by_visible_text(activity_area)
      time.sleep(1)
      # 詳細selectの中身がAjaxで更新される可能性があるため取り直し
      selects = driver.find_elements(By.TAG_NAME, 'select')
      nameless = [s for s in selects if not (s.get_attribute('name') or '').strip()]
      print(f'  活動エリア = {activity_area} ✓')
    if detail_area and len(nameless) >= 2:
      Select(nameless[1]).select_by_visible_text(detail_area)
      print(f'  活動エリア詳細 = {detail_area} ✓')
  except Exception as e:
    print(f'  活動エリア詳細 ✗ ({e})')

  time.sleep(1)

  # 3. 次へボタンをクリックして送信
  btn = driver.find_element(By.XPATH, "//*[contains(text(), '次へ')]")
  btn.click()
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  print(f'プロフィール編集送信完了: {driver.current_url}')

  # 4. ニックネームを修正
  driver.get('https://pcmax.jp/mobile/basic_info_change.php?name=1')
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  for inp in driver.find_elements(By.TAG_NAME, 'input'):
    if inp.get_attribute('type') in ('text', '') and inp.is_displayed():
      inp.clear()
      inp.send_keys(name)
      print(f'  ニックネーム = {name} ✓')
      break
  human_click(driver, driver.find_element(By.ID, 'image_button2'))
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  print(f'ニックネーム変更完了: {driver.current_url}')

  # 5. 職業を修正
  driver.get('https://pcmax.jp/mobile/basic_info_change.php?work=1')
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  try:
    sel_el = driver.find_element(By.XPATH, "//select[@name='occupation']")
    Select(sel_el).select_by_visible_text(chara_data['profession'])
    print(f'  職業 = {chara_data["profession"]} ✓')
  except Exception as e:
    print(f'  職業 ✗ ({e})')
  time.sleep(1)
  human_click(driver, driver.find_element(By.ID, 'image_button2'))
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  print(f'職業変更完了: {driver.current_url}')

  # 6. 血液型を修正
  driver.get('https://pcmax.jp/mobile/basic_info_change.php?blood=1')
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  try:
    sel_el = driver.find_element(By.XPATH, "//select[@name='blood_type']")
    Select(sel_el).select_by_visible_text(chara_data['blood_type'])
    print(f'  血液型 = {chara_data["blood_type"]} ✓')
  except Exception as e:
    print(f'  血液型 ✗ ({e})')
  time.sleep(1)
  human_click(driver, driver.find_element(By.ID, 'image_button2'))
  wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
  time.sleep(2)
  print(f'血液型変更完了: {driver.current_url}')

  # 7. メイン活動エリア（area_pref_no）を修正
  # 1段目 basic_info_change.php?area=1: area_pref_no select + 次へ(image_button2)
  # 2段目 profile_reg.php?city=1: prech/city_id_1〜3 + 設定(p_reg_btn)
  # ※ 1段目で都道府県変更→次へ で 2段目は city_id_1=千代田区 にリセットされる → 詳細1を再設定が必要
  main_area = chara_data.get('activity_area') or '東京都'
  detail_area = chara_data.get('detail_activity_area')
  try:
    driver.get('https://pcmax.jp/mobile/basic_info_change.php?area=1')
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    Select(driver.find_element(By.NAME, 'area_pref_no')).select_by_visible_text(main_area)
    print(f'  メイン活動エリア = {main_area} ✓')
    time.sleep(1)
    # 1段目「次へ」(image_button2) で 2段目に遷移
    human_click(driver, driver.find_element(By.ID, 'image_button2'))
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    # 2段目: 詳細1 (city_id_1) を detail_area に再設定（次へ通過時にリセットされるため）
    if detail_area:
      try:
        city1 = driver.find_element(By.ID, 'city_id_1')
        opts = [o.text for o in Select(city1).options]
        if detail_area in opts:
          Select(city1).select_by_visible_text(detail_area)
          time.sleep(0.5)
          print(f'  詳細1 = {main_area}-{detail_area} ✓')
        else:
          print(f'  ⚠ city_id_1に「{detail_area}」なし(opts先頭={opts[:5]})')
      except Exception as e:
        print(f'  詳細1 ✗ ({e})')
    # 2段目「設定」(p_reg_btn) で保存
    human_click(driver, driver.find_element(By.ID, 'p_reg_btn'))
    wait.until(lambda d: d.execute_script('return document.readyState') == 'complete')
    time.sleep(2)
    print(f'メイン活動エリア変更完了: {driver.current_url}')
  except Exception as e:
    print(f'  メイン活動エリア ✗ ({e})')

  print(f'\n{name} のプロフィール編集がすべて完了しました')

