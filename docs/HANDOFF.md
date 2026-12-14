# 交接说明（2026-12-14）

## 代码在哪
- git：`master` / tag `pre-xmas-2026` = 原版，不要动；`xmas-2026` = 圣诞版 + 新功能（当前工作分支）。
- 构建：`cp source.html sim.html && python3 build.py && cp dist/index.html index.html`
  （build.py 读 sim.html 写 dist/index.html，deploy.sh 传的是 index.html，所以要这三步）
- 其它平台包：`python3 make_portable.py itch|crazygames|desktop` → release/
- 只改 source.html；部署前必须问用户。

## 已完成
- 阶段 A 圣诞版（v4.0）、语言条修复（v4.1）、海报/文案/送人生/今日人生/如果当初/图鉴（v4.2）
- stats_server.py：gift、gift_claim、rarity、今日榜、src 渠道计数、CORS 白名单（官网、app://lifesim、itch/CrazyGames/Newgrounds/GameJolt）
- 语言检查：zh/en/es 各 1 局快速模式自动试玩，0 报错，en/es 0 混排
- itch.io：release/ITCH_PAGE.md（三语页面文案）、release/itch-cover.png（630×500）、release/lifesim-itch.zip
- 部署包 deploy-xmas/（deploy_xmas.sh 带备份，rollback_xmas.sh 回滚）

## 未完成
见 docs/TASK_steam_plan.md 原始任务，以及给新会话的提示词。
