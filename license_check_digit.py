#!/usr/bin/env python3
"""
日本の運転免許証番号 チェックデジット計算ツール

使い方:
  python license_check_digit.py 7423055367
  python license_check_digit.py 3092123456

上位10桁を渡すと、11桁目（チェックデジット）を計算して表示します。
"""

import sys


def calc_check_digit(first10: str) -> int:
    """
    運転免許証番号の上位10桁から11桁目（チェックデジット）を計算する

    方式: モジュラス11・ウェイト 5,4,3,2,7,6,5,4,3,2
    """
    if len(first10) != 10 or not first10.isdigit():
        raise ValueError("上位10桁は半角数字10文字で入力してください")

    weights = [5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    total = sum(int(d) * w for d, w in zip(first10, weights))
    remainder = total % 11
    check = 11 - remainder

    # 例外処理（11→1、10→0）
    if check == 11:
        check = 1
    elif check == 10:
        check = 0

    return check


def main():
    if len(sys.argv) != 2:
        print("使い方: python license_check_digit.py <上位10桁>")
        print("例:     python license_check_digit.py 7423055367")
        sys.exit(1)

    first10 = sys.argv[1].strip()

    try:
        check = calc_check_digit(first10)
        full_example = first10 + str(check) + "0"

        print(f"入力（1〜10桁）: {first10}")
        print(f"チェックデジット（11桁目）: {check}")
        print(f"完成例（再発行0回）: {full_example}")
    except ValueError as e:
        print(f"エラー: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
