/* 人生模拟游戏 · 统计后端（Cloudflare Worker，免费额度足够）
   部署：
   1. Cloudflare 控制台 → Workers & Pages → 新建 Worker，粘贴本文件
   2. Storage → KV → 新建命名空间 LIFE_STATS，在 Worker 设置里绑定变量名 STATS
   3. 部署后把 Worker 地址填进游戏里 LIFE_CONFIG.statsEndpoint
   接口：
   POST /hit?e=visit|start|end|share  → 计数
   GET  /ping?v=访客ID                → {plays, visits, shares, online}
   “在线人数”= 最近 2 分钟内发过 ping 的不同访客（每分钟一个桶） */
const CORS = { 'Access-Control-Allow-Origin': '*', 'Content-Type': 'application/json' };
const EVENTS = ['visit', 'start', 'end', 'share'];

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === 'OPTIONS') return new Response(null, { headers: CORS });

    if (url.pathname === '/hit') {
      const e = url.searchParams.get('e');
      if (EVENTS.includes(e)) {
        const n = parseInt((await env.STATS.get('c:' + e)) || '0', 10);
        await env.STATS.put('c:' + e, String(n + 1));
      }
      return new Response('{}', { headers: CORS });
    }

    if (url.pathname === '/ping') {
      const v = (url.searchParams.get('v') || '').slice(0, 40);
      const minute = Math.floor(Date.now() / 60000);
      if (v) await env.STATS.put(`o:${minute}:${v}`, '1', { expirationTtl: 180 });
      const [a, b] = await Promise.all([
        env.STATS.list({ prefix: `o:${minute}:` }),
        env.STATS.list({ prefix: `o:${minute - 1}:` }),
      ]);
      const ids = new Set([...a.keys, ...b.keys].map(k => k.name.split(':')[2]));
      const get = async k => parseInt((await env.STATS.get('c:' + k)) || '0', 10);
      return new Response(JSON.stringify({
        plays: await get('start'), visits: await get('visit'), shares: await get('share'), online: ids.size,
      }), { headers: CORS });
    }
    return new Response('not found', { status: 404, headers: CORS });
  },
};
