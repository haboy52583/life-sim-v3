#!/usr/bin/env python3
"""把 dist/index.html 打成可以放到别的平台的独立网页包（不改 build.py / 不改官网版本）。

用法：
  python3 build.py                       # 先照常构建
  python3 make_portable.py itch          # -> release/lifesim-itch.zip（itch.io 上传用）
  python3 make_portable.py crazygames    # -> release/lifesim-crazygames.zip
  python3 make_portable.py desktop       # -> release/desktop-web/（Electron 用）

区别只有三点：
  1. 联网功能（统计、排行榜、送人生、稀有度）指向 https://coreignites.com/api
  2. /lib/*.js 改成包内相对路径 lib/*.js（离线也能导出图片/PDF）
  3. 写入渠道名 LIFE_SRC，周报里能看到各平台带来多少人
"""
import os, re, shutil, sys, zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
API = 'https://coreignites.com/api'

def main(target):
    src = os.path.join(ROOT, 'dist', 'index.html')
    html = open(src, encoding='utf-8').read()
    inject = '<script>window.LIFE_API=%r;window.LIFE_SRC=%r;</script>' % (API, target)
    html = html.replace('<head>', '<head>\n' + inject, 1)
    html = html.replace('src="/lib/', 'src="lib/')
    assert 'window.LIFE_API' in html and '"/lib/' not in html
    out = os.path.join(ROOT, 'release', target if target == 'desktop' else 'web-' + target)
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, 'lib'))
    open(os.path.join(out, 'index.html'), 'w', encoding='utf-8').write(html)
    for f in os.listdir(os.path.join(ROOT, 'lib')):
        shutil.copy(os.path.join(ROOT, 'lib', f), os.path.join(out, 'lib', f))
    if target == 'desktop':
        print('->', out); return
    z = os.path.join(ROOT, 'release', 'lifesim-%s.zip' % target)
    with zipfile.ZipFile(z, 'w', zipfile.ZIP_DEFLATED) as zf:
        for d, _, fs in os.walk(out):
            for f in fs:
                p = os.path.join(d, f); zf.write(p, os.path.relpath(p, out))
    print('->', z, os.path.getsize(z) // 1024, 'KB')

if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'itch')
