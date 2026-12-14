#!/bin/sh
# 回滚到圣诞前的版本（1/6 之后也用这个下线圣诞版）
set -e
KEY=~/Downloads/t3A.pem
HOST=ubuntu@98.81.139.94
ssh -i $KEY $HOST 'set -e
  PY=$(systemctl cat lifesim-stats 2>/dev/null | grep -o "/[^ ]*stats_server.py" | head -1)
  sudo cp /var/www/lifesim/index.html.pre-xmas /var/www/lifesim/index.html
  sudo cp "$PY.pre-xmas" "$PY"
  sudo systemctl restart lifesim-stats && systemctl is-active lifesim-stats'
echo "已回滚到圣诞前版本。"
