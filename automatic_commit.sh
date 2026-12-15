#!/bin/bash

git add .
git commit -m"auto commit"
# 別の環境が先にプッシュしていても、取り込んでから送る（競合したらプッシュせず止める）
if ! git pull --rebase; then
  echo "pull --rebase で競合しました。git status で確認してください（取り込みをやめるなら git rebase --abort）"
  exit 1
fi
git push