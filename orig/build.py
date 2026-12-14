"""Build a protected release: python3 build.py  ->  dist/index.html
- strips comments and blank lines from inline scripts
- packs all game scripts into one deflate-compressed, XOR-scrambled blob decoded at runtime
Note: this deters casual copying/view-source; no client-side code can be made fully secret."""
import re, zlib, base64, os, random

src = open('sim.html', encoding='utf-8').read()

def strip_js(js):
    out, i, n = [], 0, len(js)
    while i < n:
        c = js[i]
        if c in '\'"`':
            j = i + 1
            while j < n and js[j] != c:
                j += 2 if js[j] == '\\' else 1
            out.append(js[i:j+1]); i = j + 1
        elif js.startswith('/*', i):
            j = js.find('*/', i + 2); i = n if j < 0 else j + 2
        elif js.startswith('//', i) and (i == 0 or js[i-1] in ' \t\n;{}(),'):
            j = js.find('\n', i); i = n if j < 0 else j
        else:
            out.append(c); i += 1
    return '\n'.join(l.strip() for l in ''.join(out).split('\n') if l.strip())

scripts = []
def grab(m):
    if 'src=' in m.group(1): return m.group(0)
    scripts.append(strip_js(m.group(2))); return ''
body = re.sub(r'<script([^>]*)>(.*?)</script>', grab, src, flags=re.S)
code = ';\n'.join(scripts).encode('utf-8')
key = random.randrange(1, 255)
packed = bytes(b ^ key for b in zlib.compress(code, 9)[2:-4])   # raw deflate
blob = base64.b64encode(packed).decode()
loader = ('<script>(async()=>{const b=Uint8Array.from(atob("%s"),c=>c.charCodeAt(0)^%d);'
          'const s=new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream("deflate-raw")));'
          '(0,eval)(await s.text());'
          'document.dispatchEvent(new Event("DOMContentLoaded"));})();</script>') % (blob, key)
body = body.replace('</body>', loader + '\n</body>')
body = re.sub(r'<!--(?!\[).*?-->', '', body, flags=re.S)
os.makedirs('dist', exist_ok=True)
open('dist/index.html', 'w', encoding='utf-8').write(body)
print('dist/index.html', len(body)//1024, 'KB  (scripts', len(code)//1024, 'KB -> blob', len(blob)//1024, 'KB)')
