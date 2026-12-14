#!/bin/sh
# 圣诞版一键上线：网页 + 统计服务。会先在服务器上备份旧文件（*.pre-xmas），出问题跑 rollback_xmas.sh。
# 用法：把这个文件夹放到 Mac 上，cd 进去，运行  sh deploy_xmas.sh
set -e
KEY=~/Downloads/t3A.pem
HOST=ubuntu@98.81.139.94
cd "$(dirname "$0")"
scp -i $KEY index.html stats_server.py $HOST:/tmp/
ssh -i $KEY $HOST 'set -e
  PY=$(systemctl cat lifesim-stats 2>/dev/null | grep -o "/[^ ]*stats_server.py" | head -1)
  [ -n "$PY" ] || { echo "找不到 lifesim-stats 服务里的 stats_server.py 路径"; exit 1; }
  echo "统计服务文件: $PY"
  [ -f /var/www/lifesim/index.html.pre-xmas ] || sudo cp /var/www/lifesim/index.html /var/www/lifesim/index.html.pre-xmas
  [ -f "$PY.pre-xmas" ] || sudo cp "$PY" "$PY.pre-xmas"
  sudo cp /tmp/stats_server.py "$PY"
  sudo systemctl restart lifesim-stats
  sleep 2
  systemctl is-active lifesim-stats
  sudo cp /tmp/index.html /var/www/lifesim/index.html
  echo "---- 检查 ----"
  curl -s -m5 "http://127.0.0.1:8081/rarity?tid=1"; echo
  curl -s -o /dev/null -w "OPTIONS via nginx (itch): %{http_code}\n" -X OPTIONS -H "Origin: https://html-classic.itch.zone" -H "Access-Control-Request-Method: POST" https://coreignites.com/api/gift
  curl -s -D - -o /dev/null -H "Origin: https://html-classic.itch.zone" "https://coreignites.com/api/rarity?tid=1" | grep -i "access-control-allow-origin" || echo "注意：nginx 没把 CORS 头带出来"
'
echo "完成。打开 https://coreignites.com/?xmas=1 看圣诞版（12/15 起不加参数也会自动开启）。"
