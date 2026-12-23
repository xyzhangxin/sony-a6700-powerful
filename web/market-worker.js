const listPath = '/v1/shutter-sounds';
const id = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const statId = '[A-Za-z0-9-]+';
const audioPath = new RegExp(`^/v1/shutter-sounds/${id}/audio$`, 'i');
const itemPath = new RegExp(`^/v1/shutter-sounds/${id}$`, 'i');
const soundInstallPath = new RegExp(`^/v1/shutter-sounds/${statId}/install$`, 'i');
const soundFavoritePath = new RegExp(`^/v1/shutter-sounds/${statId}/favorite$`, 'i');
const lookStatsPath = '/v1/looks/stats';
const lookInstallPath = /^\/v1\/looks\/[0-9a-f]{64}\/install$/i;
const lookFavoritePath = /^\/v1\/looks\/[0-9a-f]{64}\/favorite$/i;
const audioService = 'https://sound-market.internal';
const dynamicPkgPath = /^\/(?:catalog\/[\w.+-]+\.json|artifacts\/[\w.+-]+\.pb|downloads\/[\w.+-]+\/[\w.+-]+)$/;

function allowedWriteOrigin(origin) {
  if (!origin || origin === 'https://pb.susukele.com') return true;
  try {
    const url = new URL(origin);
    if (url.protocol !== 'http:' || url.port !== '6700' || url.username || url.password || url.pathname !== '/' || url.search || url.hash) return false;
    if (/^powerbox-\d{3}\.local$/.test(url.hostname)) return true;
    if (!/^\d+\.\d+\.\d+\.\d+$/.test(url.hostname)) return false;
    const [a, b] = url.hostname.split('.').map(Number);
    return a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || url.hostname === '127.0.0.1';
  } catch (_) { return false; }
}

async function serveDynamicPackage(request, env, url) {
  if (!env.PKG_BUCKET || !['GET', 'HEAD'].includes(request.method)) return null;
  const key = url.pathname.slice(1);
  const obj = request.method === 'HEAD' ? await env.PKG_BUCKET.head(key) : await env.PKG_BUCKET.get(key);
  if (!obj) return null;
  const isCatalog = key.startsWith('catalog/');
  const isDownload = key.startsWith('downloads/');
  const headers = new Headers();
  if (isCatalog) {
    headers.set('Content-Type', 'application/json; charset=utf-8');
    headers.set('Cache-Control', 'no-cache');
  } else if (isDownload && key.endsWith('.zip')) {
    const filename = key.split('/').pop();
    headers.set('Content-Type', 'application/zip');
    headers.set('Content-Disposition', `attachment; filename="${filename}"`);
    headers.set('Cache-Control', 'public, max-age=31536000, immutable');
  } else if (isDownload && key.endsWith('.txt')) {
    headers.set('Content-Type', 'text/plain; charset=utf-8');
    headers.set('Cache-Control', 'public, max-age=3600');
  } else {
    headers.set('Content-Type', 'application/octet-stream');
    headers.set('Cache-Control', 'public, max-age=31536000, immutable');
  }
  headers.set('Access-Control-Allow-Origin', '*');
  headers.set('X-Content-Type-Options', 'nosniff');
  headers.set('X-PB-Source', 'r2');
  if (obj.httpEtag) headers.set('ETag', obj.httpEtag);
  if (typeof obj.size === 'number') headers.set('Content-Length', String(obj.size));
  return new Response(request.method === 'HEAD' ? null : obj.body, { status: 200, headers });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url), isList = url.pathname === listPath;
    if (dynamicPkgPath.test(url.pathname)) {
      const hit = await serveDynamicPackage(request, env, url);
      if (hit) return hit;
      return env.ASSETS.fetch(request);
    }
    const webReport = url.pathname === '/v1/web/events' || url.pathname === '/v1/web/feedback';
    if (webReport && url.search) return Response.json({error:'invalid_query'}, {status:400});
    const methods = webReport ? ['POST'] : isList ? ['GET', 'POST']
      : audioPath.test(url.pathname) || url.pathname === lookStatsPath ? ['GET']
      : itemPath.test(url.pathname) ? ['DELETE']
      : soundInstallPath.test(url.pathname) || lookInstallPath.test(url.pathname) ? ['POST']
      : soundFavoritePath.test(url.pathname) || lookFavoritePath.test(url.pathname) ? ['PUT']
      : null;
    if (!methods) return env.ASSETS.fetch(request);
    const origin = request.headers.get('Origin');
    const requested = request.method === 'OPTIONS' ? request.headers.get('Access-Control-Request-Method') : request.method;
    const write = requested === 'POST' || requested === 'PUT' || requested === 'DELETE';
    const headers = { 'Access-Control-Allow-Origin': '*', 'X-Content-Type-Options': 'nosniff' };
    if (write && !allowedWriteOrigin(origin)) return Response.json({ error: 'origin_not_allowed' }, { status: 403 });
    if (write && origin) { headers['Access-Control-Allow-Origin'] = origin; headers.Vary = 'Origin'; }
    if (!methods.includes(requested)) return new Response(null, { status: 405, headers: { ...headers, Allow: methods.join(', ') } });
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: {
      ...headers, 'Access-Control-Allow-Methods': methods.join(', '),
      'Access-Control-Allow-Headers': 'Content-Type, X-Delete-Token', 'Access-Control-Max-Age': '600',
    } });
    if (!env.SHUTTER_MARKET) return Response.json({ error: 'sound_binding_unavailable' }, { status: 503, headers });
    const upstream = new URL(url.pathname, audioService);
    if (isList) upstream.search = url.search;
    // Camera credentials and cookies stay local. Only the sound contract and its own deletion proof are forwarded.
    const forwarded = new Headers();
    for (const name of (webReport ? ['Content-Type','Content-Encoding'] : ['Content-Type', 'X-Delete-Token'])) {
      const value = request.headers.get(name); if (value) forwarded.set(name, value);
    }
    // Preserve Cloudflare's edge-supplied client IP for the shared service's existing rate limiter.
    // The service hashes this value and never includes it in public sound metadata.
    const clientIp = request.headers.get('CF-Connecting-IP');
    if (!webReport && write && clientIp) forwarded.set('CF-Connecting-IP', clientIp);
    let response;
    try {
      response = await env.SHUTTER_MARKET.fetch(new Request(upstream.href, {
        method: request.method, headers: forwarded,
        body: (request.method === 'POST' || request.method === 'PUT') ? request.body : undefined,
      }));
    } catch (error) {
      return Response.json({ error: 'sound_service_unavailable' }, { status: 502, headers });
    }
    for (const name of ['Content-Type', 'Cache-Control', 'ETag', 'Retry-After']) {
      const value = response.headers.get(name); if (value) headers[name] = value;
    }
    return new Response(response.body, { status: response.status, headers });
  },
};
