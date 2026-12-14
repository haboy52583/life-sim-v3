#!/bin/sh
# 更新游戏：在 life-sim-v3 文件夹里运行  sh deploy.sh
scp -i ~/Downloads/t3A.pem index.html ubuntu@98.81.139.94:/tmp/index.html && \
ssh -i ~/Downloads/t3A.pem ubuntu@98.81.139.94 'sudo cp /tmp/index.html /var/www/lifesim/index.html' && echo "已更新 http://coreignites.com/"
