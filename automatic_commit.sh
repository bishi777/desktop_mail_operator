#!/bin/bash

git add .
git commit -m"auto commit"
# 別の環境が先にプッシュしていても、取り込んでから送る（競合したらプッシュせず止める）
if ! git pull --rebase; then
  if [ -d .git/rebase-merge ] || [ -d .git/rebase-apply ]; then
    echo "pull --rebase で競合しました。git status で確認してください（取り込みをやめるなら git rebase --abort）"
  else
    echo "pull に失敗しました（GitHub に接続できない等）。コミットは手元にあるので、少し待ってからもう一度実行してください"
  fi
  exit 1
fi
git push