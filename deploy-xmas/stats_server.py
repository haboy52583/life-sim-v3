#!/usr/bin/env python3
"""人生模拟游戏 · 统计服务（标准库，无依赖）。nginx 把 /api/ 转发到 127.0.0.1:8081。
POST/GET /hit?e=<事件>&src=<渠道>   -> 计数（只计数，不收集任何个人信息）
POST /gift  /  GET /gift?id=           -> 圣诞「送你一段人生」贺卡；POST /gift_claim 收礼领人生币（每天有上限）
GET  /rarity?tid=&grade=               -> 真实统计：同称号 / 同评级的人生占比（样本太少时不返回百分比）
GET      /ping?v=<visitor id>          -> {"plays","visits","shares","ends","online"}
在线人数 = 最近 120 秒内 ping 过的不同访客。"""
import json, sqlite3, time, threading, secrets, re
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

DB = '/var/lib/lifesim/stats.db'
EVENTS = {'visit', 'start', 'end', 'share', 'gift_make', 'gift_open', 'gift_claim', 'wishlist', 'poster', 'copy', 'daily_start', 'daily_end', 'whatif', 'challenge_make', 'challenge_open'}
SRC_RE = re.compile(r'[a-z0-9_-]{1,24}')
GIFT_COINS, GIFT_DAILY = 20, 3          # 送礼 / 收礼各得 20 人生币；每人每天各最多 3 次
ALLOWED_ORIGINS = {'https://coreignites.com', 'https://www.coreignites.com', 'http://coreignites.com', 'app://lifesim', 'null'}
# 免费游戏平台（itch.io / CrazyGames / Newgrounds / Game Jolt）的游戏 iframe 域名
ALLOWED_ORIGIN_RE = re.compile(r'https://([a-z0-9-]+\.)*(itch\.zone|itch\.io|hwcdn\.net|crazygames\.com|ungrounded\.net|newgrounds\.com|gamejolt\.net|gamejolt\.com)')
lock = threading.Lock()
online = {}  # visitor id -> last seen

db = sqlite3.connect(DB, check_same_thread=False)
db.execute('CREATE TABLE IF NOT EXISTS counts (k TEXT PRIMARY KEY, n INTEGER NOT NULL DEFAULT 0)')
db.execute('CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, data TEXT NOT NULL, ts INTEGER NOT NULL)')
db.execute('CREATE TABLE IF NOT EXISTS players (tok TEXT PRIMARY KEY, name TEXT, coins INTEGER NOT NULL DEFAULT 100, lives INTEGER NOT NULL DEFAULT 0, last INTEGER NOT NULL DEFAULT 0, bet TEXT)')
db.execute('CREATE TABLE IF NOT EXISTS results (id INTEGER PRIMARY KEY AUTOINCREMENT, tok TEXT, name TEXT, gk TEXT, age INTEGER, score INTEGER, grade TEXT, tid INTEGER, wealth INTEGER, ts INTEGER)')
db.execute('CREATE INDEX IF NOT EXISTS r_ts ON results(ts)')
db.execute('CREATE TABLE IF NOT EXISTS gifts (id TEXT PRIMARY KEY, data TEXT NOT NULL, tok TEXT, ts INTEGER NOT NULL)')
db.execute('CREATE TABLE IF NOT EXISTS gift_claims (gid TEXT NOT NULL, tok TEXT NOT NULL, ts INTEGER NOT NULL, PRIMARY KEY (gid, tok))')
if 'daily' not in [c[1] for c in db.execute('PRAGMA table_info(results)').fetchall()]:
    db.execute('ALTER TABLE results ADD COLUMN daily TEXT')
db.execute('CREATE INDEX IF NOT EXISTS r_daily ON results(daily)')
db.commit()

# 押注：人生币是纯虚拟积分，不能充值、不能提现
BETS = {'live80': (lambda r: r['age'] >= 80, 1.8), 'live95': (lambda r: r['age'] >= 95, 4.0),
        'gradeA': (lambda r: r['score'] >= 72, 2.2), 'gradeS': (lambda r: r['score'] >= 85, 4.5),
        'rich': (lambda r: r['wealth'] >= 150, 3.0)}

def player(tok):
    r = db.execute('SELECT name,coins,lives,last,bet FROM players WHERE tok=?', (tok,)).fetchone()
    if not r:
        with lock:
            db.execute('INSERT OR IGNORE INTO players(tok) VALUES(?)', (tok,)); db.commit()
        return {'name': '', 'coins': 100, 'lives': 0, 'last': 0, 'bet': None}
    return {'name': r[0] or '', 'coins': r[1], 'lives': r[2], 'last': r[3], 'bet': json.loads(r[4]) if r[4] else None}

def clean_name(n):
    n = re.sub(r'[<>&"\'\x00-\x1f]', '', str(n or '')).strip()[:16]
    return n or '?'

def ranks(rid, row):
    out = {}
    for k, col in (('score', 'score'), ('age', 'age'), ('wealth', 'wealth')):
        out[k] = db.execute(f'SELECT COUNT(*) FROM results WHERE {col}>?', (row[k],)).fetchone()[0] + 1
    out['total'] = db.execute('SELECT COUNT(*) FROM results').fetchone()[0]
    return out

def plain(v, n):
    """去掉标签与控制字符，截断长度（礼物卡里的文字只当纯文本展示）"""
    v = re.sub(r'<[^>]*>', '', str(v or ''))
    v = re.sub(r'[<>\x00-\x1f]', '', v)
    return v.strip()[:n]

def today_start():
    t = time.gmtime(); return int(time.time()) - (t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec)

def bump(k):
    with lock:
        db.execute('INSERT INTO counts(k,n) VALUES(?,1) ON CONFLICT(k) DO UPDATE SET n=n+1', (k,))
        db.commit()

def get(k):
    r = db.execute('SELECT n FROM counts WHERE k=?', (k,)).fetchone()
    return r[0] if r else 0

class H(BaseHTTPRequestHandler):
    def cors(self):
        o = self.headers.get('Origin')
        if o and (o in ALLOWED_ORIGINS or ALLOWED_ORIGIN_RE.fullmatch(o)):
            self.send_header('Access-Control-Allow-Origin', o)
            self.send_header('Vary', 'Origin')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.send_header('Content-Length', '0'); self.end_headers()

    def _send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.cors()
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def handle_req(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        path = u.path.rstrip('/').rsplit('/', 1)[-1]
        if path == 'hit':
            e = (q.get('e') or [''])[0]
            if e in EVENTS:
                bump(e)
                src = (q.get('src') or [''])[0].lower()
                if SRC_RE.fullmatch(src): bump(e + ':' + src)
            return self._send({})
        if path == 'gift' and self.command == 'POST':
            return self.gift_post()
        if path == 'gift':
            gid = (q.get('id') or [''])[0]
            if not re.fullmatch(r'[A-Za-z0-9_-]{4,16}', gid): return self._send({'error': 'id'}, 400)
            r = db.execute('SELECT data FROM gifts WHERE id=?', (gid,)).fetchone()
            if r: bump('gift_open')
            return self._send(json.loads(r[0]) if r else {'error': 'not found'}, 200 if r else 404)
        if path == 'gift_claim' and self.command == 'POST':
            return self.gift_claim()
        if path == 'rarity':
            return self.rarity(q)
        if path == 'stats' and self.command == 'GET':
            return self.stats(q)
        if path == 'report' and self.command == 'POST':
            n = int(self.headers.get('Content-Length') or 0)
            if n <= 0 or n > 300_000: return self._send({'error': 'size'}, 413)
            try:
                body = json.loads(self.rfile.read(n))
                data = json.dumps({'html': str(body.get('html', ''))[:250_000], 'title': str(body.get('title', ''))[:120], 'lang': str(body.get('lang', 'zh'))[:5]})
            except Exception:
                return self._send({'error': 'bad'}, 400)
            rid = secrets.token_urlsafe(6)
            with lock:
                db.execute('INSERT INTO reports(id,data,ts) VALUES(?,?,?)', (rid, data, int(time.time())))
                db.commit()
            bump('share')
            return self._send({'id': rid})
        if path == 'report':
            rid = (q.get('id') or [''])[0]
            if not re.fullmatch(r'[A-Za-z0-9_-]{4,16}', rid): return self._send({'error': 'id'}, 400)
            r = db.execute('SELECT data FROM reports WHERE id=?', (rid,)).fetchone()
            return self._send(json.loads(r[0]) if r else {'error': 'not found'}, 200 if r else 404)
        if path in ('me', 'bet', 'result', 'board'):
            return self.game(path, q)
        if path == 'ping':
            v = (q.get('v') or [''])[0][:40]
            now = time.time()
            with lock:
                if v: online[v] = now
                for k in [k for k, t in online.items() if now - t > 120]: online.pop(k, None)
                n = len(online)
            return self._send({'plays': get('start'), 'visits': get('visit'), 'shares': get('share'), 'ends': get('end'), 'online': n})
        self._send({'error': 'not found'}, 404)

    def gift_post(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > 16000: return self._send({'error': 'size'}, 413)
        try: b = json.loads(self.rfile.read(n))
        except Exception: return self._send({'error': 'bad'}, 400)
        tok = str(b.get('tok', ''))
        try:
            data = {'from': plain(b.get('from'), 16) or '?', 'gk': 'M' if b.get('gk') == 'M' else 'F',
                    'age': max(0, min(110, int(b.get('age') or 0))), 'tid': max(0, min(99, int(b.get('tid') or 0))),
                    'grade': plain(b.get('grade'), 1), 'lang': plain(b.get('lang'), 2) or 'zh',
                    'title': plain(b.get('title'), 60), 'line': plain(b.get('line'), 160),
                    'hl': [plain(x, 90) for x in (b.get('hl') or [])[:3] if plain(x, 90)],
                    'bless': plain(b.get('bless'), 12)}
            tr = b.get('tr') if isinstance(b.get('tr'), dict) else {}
            data['tr'] = {l: {'title': plain(v.get('title'), 60), 'line': plain(v.get('line'), 160),
                              'hl': [plain(x, 90) for x in (v.get('hl') or [])[:3] if plain(x, 90)]}
                          for l, v in tr.items() if l in ('zh', 'en', 'es') and isinstance(v, dict)}
        except Exception:
            return self._send({'error': 'bad'}, 400)
        gid = secrets.token_urlsafe(6)
        coins = 0
        if re.fullmatch(r'[A-Za-z0-9_-]{16,48}', tok): player(tok)   # 先建档（player 自己会加锁，不能放进下面的锁里）
        with lock:
            db.execute('INSERT INTO gifts(id,data,tok,ts) VALUES(?,?,?,?)', (gid, json.dumps(data), tok if re.fullmatch(r'[A-Za-z0-9_-]{16,48}', tok) else None, int(time.time())))
            if re.fullmatch(r'[A-Za-z0-9_-]{16,48}', tok):
                made = db.execute('SELECT COUNT(*) FROM gifts WHERE tok=? AND ts>=?', (tok, today_start())).fetchone()[0]
                if made <= GIFT_DAILY:
                    db.execute('UPDATE players SET coins=coins+? WHERE tok=?', (GIFT_COINS, tok)); coins = GIFT_COINS
            db.commit()
        bump('gift_make')
        return self._send({'id': gid, 'coins': coins})

    def gift_claim(self):
        b = self.body()
        if not b: return self._send({'error': 'bad'}, 400)
        gid, tok = str(b.get('id', '')), str(b.get('tok', ''))
        if not re.fullmatch(r'[A-Za-z0-9_-]{4,16}', gid) or not re.fullmatch(r'[A-Za-z0-9_-]{16,48}', tok): return self._send({'error': 'bad'}, 400)
        g = db.execute('SELECT tok FROM gifts WHERE id=?', (gid,)).fetchone()
        if not g: return self._send({'error': 'not found'}, 404)
        if g[0] == tok: return self._send({'coins': 0, 'reason': 'own'})
        player(tok)
        with lock:
            if db.execute('SELECT 1 FROM gift_claims WHERE gid=? AND tok=?', (gid, tok)).fetchone(): return self._send({'coins': 0, 'reason': 'claimed'})
            got = db.execute('SELECT COUNT(*) FROM gift_claims WHERE tok=? AND ts>=?', (tok, today_start())).fetchone()[0]
            db.execute('INSERT INTO gift_claims(gid,tok,ts) VALUES(?,?,?)', (gid, tok, int(time.time())))
            coins = 0
            if got < GIFT_DAILY:
                db.execute('UPDATE players SET coins=coins+? WHERE tok=?', (GIFT_COINS, tok)); coins = GIFT_COINS
            db.commit()
        bump('gift_claim')
        return self._send({'coins': coins, 'reason': '' if coins else 'daily'})

    def rarity(self, q):
        try: tid = int((q.get('tid') or ['-1'])[0])
        except ValueError: tid = -1
        grade = (q.get('grade') or [''])[0][:1]
        total = db.execute('SELECT COUNT(*) FROM results').fetchone()[0]
        out = {'total': total}
        if total >= 50:   # 样本太少时不给百分比，绝不编造
            if tid >= 0: out['tid_pct'] = round(100.0 * db.execute('SELECT COUNT(*) FROM results WHERE tid=?', (tid,)).fetchone()[0] / total, 1)
            if grade: out['grade_pct'] = round(100.0 * db.execute('SELECT COUNT(*) FROM results WHERE grade=?', (grade,)).fetchone()[0] / total, 1)
        return self._send(out)

    def stats(self, q):
        """运营周报用：只返回计数器（含 事件:渠道），需要 STATS_KEY 环境变量匹配，避免公开"""
        import os
        key = os.environ.get('STATS_KEY')
        if not key or (q.get('k') or [''])[0] != key: return self._send({'error': 'forbidden'}, 403)
        rows = db.execute('SELECT k,n FROM counts ORDER BY k').fetchall()
        return self._send({'counts': dict(rows), 'results': db.execute('SELECT COUNT(*) FROM results').fetchone()[0]})

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > 4000: return None
        try: return json.loads(self.rfile.read(n))
        except Exception: return None

    def game(self, path, q):
        if path == 'board':
            k = (q.get('k') or ['score'])[0]; per = (q.get('p') or ['all'])[0]
            since = int(time.time()) - 7 * 86400 if per == 'week' else 0
            if per == 'today':
                day = time.strftime('%Y-%m-%d', time.gmtime())
                col = {'score': 'score', 'age': 'age', 'wealth': 'wealth'}.get(k, 'score')
                rows = db.execute(f'SELECT name,gk,age,score,grade,tid,wealth,ts FROM results WHERE daily=? ORDER BY {col} DESC, ts ASC LIMIT 50', (day,)).fetchall()
                return self._send({'rows': [dict(zip(('name','gk','age','score','grade','tid','wealth','ts'), r)) for r in rows], 'day': day})
            if k == 'coins':
                rows = db.execute('SELECT name,coins,lives FROM players WHERE lives>0 ORDER BY coins DESC LIMIT 50').fetchall()
                return self._send({'rows': [{'name': r[0], 'coins': r[1], 'lives': r[2]} for r in rows]})
            col = {'score': 'score', 'age': 'age', 'wealth': 'wealth'}.get(k, 'score')
            rows = db.execute(f'SELECT name,gk,age,score,grade,tid,wealth,ts FROM results WHERE ts>=? ORDER BY {col} DESC, ts ASC LIMIT 50', (since,)).fetchall()
            return self._send({'rows': [dict(zip(('name','gk','age','score','grade','tid','wealth','ts'), r)) for r in rows]})
        b = self.body() if self.command == 'POST' else {'tok': (q.get('t') or [''])[0]}
        if not b: return self._send({'error': 'bad'}, 400)
        tok = str(b.get('tok', ''))
        if not re.fullmatch(r'[A-Za-z0-9_-]{16,48}', tok): return self._send({'error': 'tok'}, 400)
        p = player(tok)
        if path == 'me':
            return self._send(p)
        if path == 'bet':
            if p['bet']: return self._send({'error': 'pending', **p}, 409)
            t = b.get('type'); stake = int(b.get('stake') or 0)
            if t not in BETS or stake < 10 or stake > p['coins']: return self._send({'error': 'invalid', **p}, 400)
            bet = {'type': t, 'stake': stake, 'mult': BETS[t][1]}
            with lock:
                db.execute('UPDATE players SET coins=coins-?, bet=? WHERE tok=?', (stake, json.dumps(bet), tok)); db.commit()
            return self._send(player(tok))
        if path == 'result':
            now = int(time.time())
            if now - p['last'] < 45: return self._send({'error': 'slow', **p}, 429)
            try:
                row = {'age': max(0, min(110, int(b['age']))), 'score': max(0, min(100, int(b['score']))),
                       'wealth': max(-20, min(2000, int(b['wealth']))), 'grade': str(b.get('grade', 'D'))[:1],
                       'tid': int(b.get('tid') or 0), 'gk': 'F' if b.get('gk') == 'F' else 'M', 'name': clean_name(b.get('name'))}
                daily = str(b.get('daily') or '')
                row['daily'] = daily if daily == time.strftime('%Y-%m-%d', time.gmtime()) else None
            except Exception:
                return self._send({'error': 'bad'}, 400)
            earned = row['score'] + row['age'] // 5
            betres = None
            if p['bet']:
                won = bool(BETS[p['bet']['type']][0](row)) if p['bet']['type'] in BETS else False
                pay = int(p['bet']['stake'] * p['bet']['mult']) if won else 0
                betres = {**p['bet'], 'won': won, 'payout': pay}
                earned += pay
            with lock:
                cur = db.execute('INSERT INTO results(tok,name,gk,age,score,grade,tid,wealth,ts,daily) VALUES(?,?,?,?,?,?,?,?,?,?)',
                                 (tok, row['name'], row['gk'], row['age'], row['score'], row['grade'], row['tid'], row['wealth'], now, row['daily']))
                db.execute('UPDATE players SET coins=coins+?, lives=lives+1, last=?, bet=NULL, name=? WHERE tok=?', (earned, now, row['name'], tok))
                db.commit()
            return self._send({**player(tok), 'earned': earned, 'bet': betres, 'rank': ranks(cur.lastrowid, row)})

    do_GET = handle_req
    do_POST = handle_req
    def log_message(self, *a): pass

if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', 8081), H).serve_forever()
