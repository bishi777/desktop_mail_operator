import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from widget import func, pcmax_2
from widget.human_input import make_driver


def find_matching_tab(driver, login_id):
    """login_idと一致するタブを探してswitchする"""
    for handle in driver.window_handles:
        try:
            driver.switch_to.window(handle)
            elements = driver.find_elements(By.CLASS_NAME, 'mydata_id')
            if elements:
                page_id = elements[0].text.replace('ID：', '').strip()
                if page_id == str(login_id):
                    print(f'  対象タブ発見: ID={page_id} (handle={handle})')
                    return True
        except Exception:
            continue
    return False


def main():
    if len(sys.argv) < 3:
        print("使い方: python p_profile_edit.py <デバッグポート> <キャラ名>")
        print("例: python p_profile_edit.py 9222 あゆ")
        sys.exit(1)

    port = sys.argv[1]
    chara_name = sys.argv[2]
    if not str(port).isdigit():
      # 引数の順番を間違えると "port must be > 0" という分かりにくい例外になるため、
      # ここで止めて正しい使い方を示す（ポートが先、キャラ名が後）
      print(f"ポート番号が不正です: {port!r}")
      print("引数の順番は <デバッグポート> <キャラ名> です")
      print("例: python p_profile_edit.py 9222 あゆ")
      sys.exit(1)

    # デバッグ用Chromeに接続
    options = Options()
    options.add_experimental_option('debuggerAddress', f'127.0.0.1:{port}')
    driver = make_driver(options, port=port)
    wait = WebDriverWait(driver, 10)

    # ユーザーデータ取得（準備中のキャラもプロフ編集できるよう include_ready=True）
    user_data = func.get_user_data(include_ready=True)
    if not user_data or user_data == 2:
        print('ユーザーデータの取得に失敗しました')
        sys.exit(1)

    # キャラデータを探す
    chara_data = next((c for c in user_data.get('pcmax', []) if c['name'] == chara_name), None)
    if not chara_data:
        print(f'{chara_name} が見つかりません')
        print('PCMAXキャラ一覧:', [c['name'] for c in user_data.get('pcmax', [])])
        sys.exit(1)

    print(f'{chara_name} のデータ取得完了 (login_id: {chara_data["login_id"]})')

    # login_idと一致するタブに切り替え
    if not find_matching_tab(driver, chara_data['login_id']):
        print(f'login_id={chara_data["login_id"]} と一致するタブが見つかりません')
        sys.exit(1)

    pcmax_2.pcmax_profile_edit(chara_data, driver, wait)


if __name__ == '__main__':
    main()
