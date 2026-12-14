#!/usr/bin/env python3
"""人生模拟游戏 · 统计服务（标准库，无依赖）。nginx 把 /api/ 转发到 127.0.0.1:8081。
POST/GET /hit?e=visit|start|end|share  -> 计数
GET      /ping?v=<visitor id>          -> {"plays","visits","shares","ends","online"}
在线人数 = 最近 120 秒内 ping 过的不同访客。"""
import json, sqlite3, time, threading, secrets, re
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

DB = '/var/lib/lifesim/stats.db'
EVENTS = {'visit', 'start', 'end', 'share'}
lock = threading.Lock()
online = {}  # visitor id -> last seen

db = sqlite3.connect(DB, check_same_thread=False)
db.execute('CREATE TABLE IF NOT EXISTS counts (k TEXT PRIMARY KEY, n INTEGER NOT NULL DEFAULT 0)')
db.execute('CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, data TEXT NOT NULL, ts INTEGER NOT NULL)')
db.execute('CREATE TABLE IF NOT EXISTS players (tok TEXT PRIMARY KEY, name TEXT, coins INTEGER NOT NULL DEFAULT 100, lives INTEGER NOT NULL DEFAULT 0, last INTEGER NOT NULL DEFAULT 0, bet TEXT)')
db.execute('CREATE TABLE IF NOT EXISTS results (id INTEGER PRIMARY KEY AUTOINCREMENT, tok TEXT, name TEXT, gk TEXT, age INTEGER, score INTEGER, grade TEXT, tid INTEGER, wealth INTEGER, ts INTEGER)')
db.execute('CREATE INDEX IF NOT EXISTS r_ts ON results(ts)')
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

def bump(k):
    with lock:
        db.execute('INSERT INTO counts(k,n) VALUES(?,1) ON CONFLICT(k) DO UPDATE SET n=n+1', (k,))
        db.commit()

def get(k):
    r = db.execute('SELECT n FROM counts WHERE k=?', (k,)).fetchone()
    return r[0] if r else 0

class H(BaseHTTPRequestHandler):
    def _send(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def handle_req(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        path = u.path.rstrip('/').rsplit('/', 1)[-1]
        if path == 'hit':
            e = (q.get('e') or [''])[0]
            if e in EVENTS: bump(e)
            return self._send({})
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

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > 4000: return None
        try: return json.loads(self.rfile.read(n))
        except Exception: return None

    def game(self, path, q):
        if path == 'board':
            k = (q.get('k') or ['score'])[0]; per = (q.get('p') or ['all'])[0]
            since = int(time.time()) - 7 * 86400 if per == 'week' else 0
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
                cur = db.execute('INSERT INTO results(tok,name,gk,age,score,grade,tid,wealth,ts) VALUES(?,?,?,?,?,?,?,?,?)',
                                 (tok, row['name'], row['gk'], row['age'], row['score'], row['grade'], row['tid'], row['wealth'], now))
                db.execute('UPDATE players SET coins=coins+?, lives=lives+1, last=?, bet=NULL, name=? WHERE tok=?', (earned, now, row['name'], tok))
                db.commit()
            return self._send({**player(tok), 'earned': earned, 'bet': betres, 'rank': ranks(cur.lastrowid, row)})

    do_GET = handle_req
    do_POST = handle_req
    def log_message(self, *a): pass

if __name__ == '__main__':
    ThreadingHTTPServer(('127.0.0.1', 8081), H).serve_forever()
