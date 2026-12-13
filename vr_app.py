#!/usr/bin/env python3
# VR panorama platform v2: works (multi-scene) + groups, modeled on
# JustEasy / 720yun. Static fallthrough serves node-files as before.
import hashlib
import json
import os
import re
import secrets
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote, quote

ROOT = os.environ.get('DIANJING_ROOT', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'public'))
DATA_DIR = os.environ.get('DIANJING_DATA_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data'))
STATE_FILE = os.path.join(DATA_DIR, 'state.json')
EVENTS_FILE = os.path.join(DATA_DIR, 'events.jsonl')


def log_event(ev):
    try:
        ev = dict(ev)
        ev['ts'] = int(time.time())
        with open(EVENTS_FILE, 'a', encoding='utf-8') as f:
            f.write(json.dumps(ev, ensure_ascii=False) + '\n')
    except Exception:
        pass
OLD_PROJECTS = os.path.join(DATA_DIR, 'projects.json')
IMG_DIR = os.path.join(ROOT, 'vr', 'p')
PASSWORD_HASH = os.environ.get('DIANJING_PASSWORD_HASH', '')  # sha256 hex of admin password; set via env, never commit
AI_TOKEN_FILE = os.path.join(DATA_DIR, 'ai-token.txt')
SESSIONS_FILE = os.path.join(DATA_DIR, 'sessions.json')
UP_DIR = os.path.join(DATA_DIR, 'uploads')
OUT_DIR = os.path.join(DATA_DIR, 'outbox')
UP_TOKEN_FILE = os.path.join(DATA_DIR, 'upload-token.txt')


def _load_sessions():
    try:
        with open(SESSIONS_FILE, encoding='utf-8') as f:
            return set(json.load(f))
    except Exception:
        return set()


def _save_sessions():
    try:
        with open(SESSIONS_FILE, 'w', encoding='utf-8') as f:
            json.dump(list(SESSIONS), f)
    except Exception:
        pass


SESSIONS = _load_sessions()
IMG_EXTS = ('.jpg', '.jpeg', '.png', '.webp')
MAX_IMG = 80 * 1024 * 1024

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(IMG_DIR, exist_ok=True)


def now_bj():
    return time.strftime('%Y-%m-%d %H:%M', time.gmtime(time.time() + 8 * 3600))


def today_bj():
    return time.strftime('%Y%m%d', time.gmtime(time.time() + 8 * 3600))


def new_id(prefix):
    return prefix + today_bj() + '-' + secrets.token_hex(4)


PROFILE_DEFAULTS = {'name': '我的工作室', 'phone': '',
                    'wechat': '', 'identity': '室内设计',
                    'region': '', 'avatar': None, 'banner': None,
                    'wechatqr': None}


def get_profile(st):
    p = st.setdefault('profile', {})
    for k, v in PROFILE_DEFAULTS.items():
        p.setdefault(k, v)
    return p


def default_state():
    return {'groups': [{'id': 'default', 'name': '默认分组'}], 'works': [],
            'musiclib': [], 'profile': dict(PROFILE_DEFAULTS)}


def load_state():
    try:
        with open(STATE_FILE, encoding='utf-8') as f:
            st = json.load(f)
        if 'groups' in st and 'works' in st:
            lib = st.setdefault('musiclib', [])
            byfile = {e['file']: e['id'] for e in lib}
            changed = False
            for w in st['works']:
                mv = w.get('music')
                if mv and isinstance(mv, str) and '.' in mv:
                    if mv in byfile:
                        w['music'] = byfile[mv]
                    else:
                        nid = 'lib-' + secrets.token_hex(4)
                        lib.append({'id': nid, 'name': mv, 'file': mv})
                        byfile[mv] = nid
                        w['music'] = nid
                    changed = True
            before = len(lib)
            music_lib(st)
            if len(lib) != before:
                changed = True
            if changed:
                save_state(st)
            return st
    except Exception:
        pass
    st = default_state()
    # migrate v1 projects.json: each project -> work with one scene
    try:
        with open(OLD_PROJECTS, encoding='utf-8') as f:
            old = json.load(f)
        for p in old:
            st['works'].append({
                'id': p['id'], 'title': p['title'], 'group': 'default',
                'created': p.get('created', ''),
                'scenes': [{'id': 's-' + secrets.token_hex(3),
                            'name': p['title'], 'file': p['file']}]})
        save_state(st)
    except Exception:
        pass
    return st


def save_state(st):
    tmp = STATE_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_FILE)


PRESET_MUSIC = [
    {'id': 'preset-allura', 'name': 'Allura · Kjartan Abel（CC BY-SA）',
     'file': 'preset-allura.ogg', 'preset': True},
    {'id': 'preset-sunny', 'name': 'Sunny Dream · Kjartan Abel（CC BY-SA）',
     'file': 'preset-sunny.ogg', 'preset': True},
    {'id': 'preset-whispers', 'name': 'Whispers · Kjartan Abel（CC BY-SA）',
     'file': 'preset-whispers.ogg', 'preset': True},
    {'id': 'preset-endless', 'name': 'Endless Space · SolusLunes（CC BY）',
     'file': 'preset-endless.mp3', 'preset': True},
]


def music_lib(st):
    lib = st.setdefault('musiclib', [])
    have = {e['id'] for e in lib}
    for p in PRESET_MUSIC:
        if p['id'] not in have:
            lib.append(dict(p))
    return lib


def music_entry(st, mid):
    if not mid:
        return None
    for e in music_lib(st):
        if e['id'] == mid:
            return e
    return None


def music_file(st, mid):
    e = music_entry(st, mid)
    return e['file'] if e else None


def scene_music_file(st, w, s):
    sm = s.get('music')
    if sm == 'off':
        return None
    if sm:
        return music_file(st, sm)
    return music_file(st, w.get('music'))


def prev_name(fname):
    return os.path.splitext(fname)[0] + '.prev.jpg'


def make_preview(fname):
    try:
        from PIL import Image
        p = os.path.join(IMG_DIR, fname)
        im = Image.open(p)
        im = im.convert('RGB')
        if im.width > 1024:
            im = im.resize((1024, int(im.height * 1024 / im.width)),
                           Image.LANCZOS)
        im.save(os.path.join(IMG_DIR, prev_name(fname)), quality=72,
                optimize=True)
    except Exception:
        pass


def still_name(fname):
    return os.path.splitext(fname)[0] + '.still.jpg'


def make_still(fname):
    # Perspective "photo" extracted from the equirectangular panorama, so
    # showcase cards show a normal static picture instead of a flat strip.
    try:
        from PIL import Image
        p = os.path.join(IMG_DIR, fname)
        im = Image.open(p).convert('RGB')
        out_w, out_h = 1200, 900
        try:
            import numpy as np
            src = np.asarray(im).astype(np.float32)
            sh, sw = src.shape[0], src.shape[1]
            t = float(np.tan(np.radians(95.0) / 2.0))
            xs = (2.0 * (np.arange(out_w) + 0.5) / out_w - 1.0) * t
            ys = (1.0 - 2.0 * (np.arange(out_h) + 0.5) / out_h) \
                * t * (out_h / out_w)
            gx, gy = np.meshgrid(xs, ys)
            gz = np.ones_like(gx)
            norm = np.sqrt(gx * gx + gy * gy + gz * gz)
            dx, dy, dz = gx / norm, gy / norm, gz / norm
            lon = np.arctan2(dx, dz)
            lat = np.arcsin(np.clip(dy, -1.0, 1.0))
            u = (lon / (2.0 * np.pi) + 0.5) * (sw - 1)
            v = (0.5 - lat / np.pi) * (sh - 1)
            u0 = np.floor(u).astype(np.int32)
            v0 = np.floor(v).astype(np.int32)
            u1 = np.minimum(u0 + 1, sw - 1)
            v1 = np.minimum(v0 + 1, sh - 1)
            fu = (u - u0)[..., None]
            fv = (v - v0)[..., None]
            top = src[v0, u0] * (1 - fu) + src[v0, u1] * fu
            bot = src[v1, u0] * (1 - fu) + src[v1, u1] * fu
            out = (top * (1 - fv) + bot * fv).astype(np.uint8)
            Image.fromarray(out).save(
                os.path.join(IMG_DIR, still_name(fname)), quality=84,
                optimize=True)
            return
        except ImportError:
            pass
        w, h = im.size
        crop = im.crop((int(w * 0.30), int(h * 0.30),
                        int(w * 0.70), int(h * 0.70)))
        crop = crop.resize((out_w, out_h), Image.LANCZOS)
        crop.save(os.path.join(IMG_DIR, still_name(fname)), quality=84,
                  optimize=True)
    except Exception:
        pass


def normalize_image(fname):
    # Re-encode oversized uploads (raw exports can be 10MB+) to a web-size
    # JPEG so first load is fast; keep the original if shrinking fails or
    # would not help.
    try:
        from PIL import Image
        p = os.path.join(IMG_DIR, fname)
        orig = os.path.getsize(p)
        im = Image.open(p)
        im = im.convert('RGB')
        if im.width > 4096:
            im = im.resize((4096, int(im.height * 4096 / im.width)),
                           Image.LANCZOS)
        tmp = p + '.norm.jpg'
        im.save(tmp, quality=85, optimize=True)
        if os.path.getsize(tmp) < orig:
            os.replace(tmp, p)
        else:
            os.remove(tmp)
    except Exception:
        try:
            os.remove(os.path.join(IMG_DIR, fname) + '.norm.jpg')
        except OSError:
            pass


def remove_img(fname):
    for f in (fname, prev_name(fname), still_name(fname)):
        try:
            os.remove(os.path.join(IMG_DIR, f))
        except OSError:
            pass


def clean_client(data):
    c = data.get('client') or {}
    if not isinstance(c, dict):
        return None
    out = {}
    for k, lim in (('name', 40), ('contact', 60), ('note', 120)):
        v = c.get(k)
        v = v.strip()[:lim] if isinstance(v, str) else ''
        if v:
            out[k] = v
    return out or None


def shrink_logo(fname):
    try:
        from PIL import Image
        p = os.path.join(IMG_DIR, fname)
        im = Image.open(p)
        if im.width > 512:
            im = im.resize((512, int(im.height * 512 / im.width)),
                           Image.LANCZOS)
            fmt = ('PNG' if fname.endswith('.png')
                   else 'WEBP' if fname.endswith('.webp') else 'JPEG')
            if fmt == 'JPEG' and im.mode in ('RGBA', 'LA', 'P'):
                im = im.convert('RGB')
            im.save(p, format=fmt, quality=88, optimize=True)
    except Exception:
        pass


TRASH_DAYS = 30


def purge_expired(st):
    now = int(time.time())
    keep, changed = [], False
    for w in st['works']:
        if w.get('trashed') and now - w['trashed'] > TRASH_DAYS * 86400:
            for s in w['scenes']:
                remove_img(s['file'])
            if w.get('logo'):
                try:
                    os.remove(os.path.join(IMG_DIR, w['logo']))
                except OSError:
                    pass
            changed = True
        else:
            keep.append(w)
    st['works'] = keep
    return changed


def public_author(w):
    c = w.get('client') or {}
    out = {}
    if c.get('name'):
        out['name'] = c['name']
    if c.get('contact'):
        out['contact'] = c['contact']
    return out or None


def public_designer(st):
    p = get_profile(st)
    out = {}
    for k in ('name', 'phone', 'wechat'):
        v = (p.get(k) or '').strip()
        if v and v != '0':
            out[k] = v
    return out or None


def view_token(w):
    return hashlib.sha256(
        (w['id'] + ':' + w.get('view_pw', '')).encode()).hexdigest()


def find_work(st, wid):
    for w in st['works']:
        if w['id'] == wid:
            return w
    return None


def parse_multipart(raw, boundary):
    fields, files = {}, {}
    for part in raw.split(b'--' + boundary):
        if not part or part.strip() in (b'', b'--'):
            continue
        if part.startswith(b'\r\n'):
            part = part[2:]
        if part.endswith(b'--'):
            part = part[:-2]
        if part.endswith(b'\r\n'):
            part = part[:-2]
        head, sep, body = part.partition(b'\r\n\r\n')
        if not sep:
            continue
        disp = head.decode('utf-8', 'replace')
        nm = re.search(r'name="([^"]+)"', disp)
        if not nm:
            continue
        fm = re.search(r'filename="([^"]*)"', disp)
        if fm:
            files[nm.group(1)] = (fm.group(1), body)
        else:
            fields[nm.group(1)] = body.decode('utf-8', 'replace')
    return fields, files


UP_PAGE_HTML = r'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<!-- up-page v2 -->
<title>传文件 · 点景</title>
<style>
  body { margin:0; font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif; background:#12100c; color:#eee3cb; }
  .wrap { max-width:640px; margin:0 auto; padding:28px 18px 48px; }
  h1 { font-size:21px; margin:6px 0 4px; }
  .sub { color:#b3a586; font-size:13px; margin-bottom:20px; }
  #drop { border:2px dashed rgba(201,168,106,.55); border-radius:16px; padding:38px 16px; text-align:center; cursor:pointer; background:rgba(201,168,106,.05); }
  #drop.over { background:rgba(201,168,106,.16); }
  #drop .big { font-size:17px; font-weight:700; color:#f0dcae; }
  #drop .small { color:#b3a586; font-size:13px; margin-top:8px; }
  .item { margin-top:14px; background:#1c1913; border:1px solid rgba(201,168,106,.25); border-radius:12px; padding:12px 14px; }
  .item .nm { font-size:14px; word-break:break-all; }
  .item .st { font-size:12px; color:#b3a586; margin-top:5px; }
  .bar { height:8px; border-radius:99px; background:#33291a; margin-top:9px; overflow:hidden; }
  .bar i { display:block; height:100%; width:0; background:linear-gradient(90deg,#b98e4e,#f0dcae); transition:width .2s; }
  .ok { color:#9fd08a !important; }
  .err { color:#e08a8a !important; }
  h2 { font-size:16px; margin:28px 0 4px; color:#f0dcae; }
  a.dl { color:#f0dcae; text-decoration:none; word-break:break-all; }
  a.dl:hover { text-decoration:underline; }
  .delbtn { margin-top:8px; background:none; border:1px solid rgba(224,138,138,.5); color:#e08a8a; border-radius:8px; padding:4px 12px; font-size:12px; cursor:pointer; }
  .empty { color:#b3a586; font-size:13px; margin-top:12px; }
</style></head><body>
<div class="wrap">
  <h1>📤 传文件</h1>
  <div class="sub">点下面选文件，或者把文件拖进来。传完告诉二狗子一声就行。</div>
  <div id="drop"><div class="big">点这里选文件</div><div class="small">支持大文件（自动分片上传），可一次选多个</div></div>
  <input type="file" id="pick" multiple style="display:none">
  <div id="list"></div>
  <h2>📁 已上传文件</h2>
  <div id="files"></div>
</div>
<script>
  var TOK = '__TOK__';
  var CHUNK = 8 * 1024 * 1024;
  var drop = document.getElementById('drop'), pick = document.getElementById('pick'), list = document.getElementById('list'), filesBox = document.getElementById('files');
  drop.onclick = function () { pick.click(); };
  ['dragover', 'dragenter'].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add('over'); }); });
  ['dragleave', 'drop'].forEach(function (ev) { drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove('over'); }); });
  drop.addEventListener('drop', function (e) { handle(e.dataTransfer.files); });
  pick.addEventListener('change', function () { handle(pick.files); pick.value = ''; });
  function fmt(n) { return n >= 1073741824 ? (n / 1073741824).toFixed(2) + ' GB' : n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB'; }
  function fmtTime(ts) { var d = new Date(ts * 1000), p = function (x) { return String(x).padStart(2, '0'); }; return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()); }
  function handle(files) {
    var q = Promise.resolve();
    Array.prototype.forEach.call(files, function (f) { q = q.then(function () { return upload(f); }); });
  }
  function sendChunk(uid, name, idx, total, blob, onprog) {
    return new Promise(function (resolve, reject) {
      var xhr = new XMLHttpRequest();
      xhr.open('POST', '/up/' + TOK + '/chunk');
      xhr.setRequestHeader('X-Up-Id', uid);
      xhr.setRequestHeader('X-Up-Name', encodeURIComponent(name));
      xhr.setRequestHeader('X-Up-Index', String(idx));
      xhr.setRequestHeader('X-Up-Total', String(total));
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.upload.onprogress = function (e) { if (e.lengthComputable) onprog(e.loaded); };
      xhr.onload = function () { if (xhr.status >= 200 && xhr.status < 300) resolve(); else reject(new Error('HTTP ' + xhr.status)); };
      xhr.onerror = function () { reject(new Error('网络错误')); };
      xhr.send(blob);
    });
  }
  async function upload(file) {
    var row = document.createElement('div'); row.className = 'item';
    row.innerHTML = '<div class="nm"></div><div class="bar"><i></i></div><div class="st">准备中…</div>';
    row.querySelector('.nm').textContent = file.name + '（' + fmt(file.size) + '）';
    list.prepend(row);
    var bar = row.querySelector('.bar i'), st = row.querySelector('.st');
    var uid = 'u' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
    var total = Math.max(1, Math.ceil(file.size / CHUNK));
    var sentBase = 0;
    try {
      for (var i = 0; i < total; i++) {
        var blob = file.slice(i * CHUNK, Math.min(file.size, (i + 1) * CHUNK));
        await sendChunk(uid, file.name, i, total, blob, function (loaded) {
          var sent = sentBase + loaded;
          var pct = file.size ? Math.round(sent / file.size * 100) : 100;
          bar.style.width = pct + '%';
          st.textContent = '已传 ' + fmt(sent) + ' / 共 ' + fmt(file.size) + ' · ' + pct + '%';
        });
        sentBase += blob.size;
      }
      bar.style.width = '100%';
      st.textContent = '✅ 传完了'; st.classList.add('ok');
      loadFiles();
    } catch (e) {
      st.textContent = '❌ 失败：' + e.message + '，刷新页面重试'; st.classList.add('err');
    }
  }
  async function loadFiles() {
    try {
      var r = await fetch('/up/' + TOK + '/list');
      if (!r.ok) return;
      var arr = await r.json();
      filesBox.innerHTML = '';
      if (!arr.length) { filesBox.innerHTML = '<div class="empty">还没有文件</div>'; return; }
      arr.forEach(function (f) {
        var row = document.createElement('div'); row.className = 'item';
        var nm = document.createElement('div'); nm.className = 'nm';
        var a = document.createElement('a');
        a.className = 'dl';
        a.href = '/up/' + TOK + '/file/' + encodeURIComponent(f.name);
        a.textContent = f.name;
        nm.appendChild(a);
        var st = document.createElement('div'); st.className = 'st';
        st.textContent = fmt(f.size) + ' · ' + fmtTime(f.mtime);
        var del = document.createElement('button'); del.className = 'delbtn'; del.textContent = '🗑 删除';
        del.onclick = async function () {
          if (!confirm('删除「' + f.name + '」？删了就没了。')) return;
          await fetch('/up/' + TOK + '/del', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: f.name }) });
          loadFiles();
        };
        row.append(nm, st, del);
        filesBox.appendChild(row);
      });
    } catch (e) {}
  }
  loadFiles();
</script>
</body></html>'''

class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def _json(self, code, obj, extra_headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _session_token(self):
        m = re.search(r'vr_session=([A-Za-z0-9_-]+)',
                      self.headers.get('Cookie') or '')
        return m.group(1) if m else None

    def _authed(self):
        t = self._session_token()
        return bool(t and t in SESSIONS)

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else b''

    def _body_json(self):
        try:
            return json.loads(self._body() or b'{}')
        except Exception:
            return {}

    def end_headers(self):
        p = urlparse(self.path).path
        if p.startswith('/vr/p/'):
            self.send_header('Cache-Control',
                             'public, max-age=31536000, immutable')
        elif p.endswith('/') or p.endswith('.html'):
            self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def _work_payload(self, st, w):
        if w.get('view_pw'):
            return self._json(200, {'id': w['id'], 'title': w['title'],
                                    'likes': w.get('likes', 0),
                                    'locked': True})
        scenes = []
        for s in w['scenes']:
            item = dict(s)
            item['music_file'] = scene_music_file(st, w, s)
            if os.path.exists(os.path.join(IMG_DIR, prev_name(s['file']))):
                item['preview'] = prev_name(s['file'])
            scenes.append(item)
        return self._json(200, {'id': w['id'], 'title': w['title'],
                                'logo': w.get('logo'),
                                'music': music_file(st, w.get('music')),
                                'likes': w.get('likes', 0),
                                'author': public_author(w),
                                'designer': public_designer(st),
                                'scenes': scenes})

    def _find_xlink(self, st, code):
        for x in st.get('xlinks', []):
            if x['code'] == code:
                return x
        return None

    def _up_token_ok(self, tok):
        try:
            with open(UP_TOKEN_FILE, encoding='utf-8') as f:
                real = f.read().strip()
        except Exception:
            return False
        return bool(real) and secrets.compare_digest(tok, real)

    def _up_page(self, tok):
        if not self._up_token_ok(tok):
            return self._json(404, {'error': 'not found'})
        body = UP_PAGE_HTML.replace('__TOK__', tok).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _up_chunk(self, tok):
        if not self._up_token_ok(tok):
            return self._json(404, {'error': 'not found'})
        uid = self.headers.get('X-Up-Id') or ''
        if not re.fullmatch(r'[A-Za-z0-9_-]{6,40}', uid):
            return self._json(400, {'error': 'bad id'})
        try:
            idx = int(self.headers.get('X-Up-Index') or 0)
            total = int(self.headers.get('X-Up-Total') or 1)
        except Exception:
            return self._json(400, {'error': 'bad index'})
        raw_name = unquote(self.headers.get('X-Up-Name') or 'file.bin')
        name = re.sub(r'[^\w.\-]+', '_',
                      os.path.basename(raw_name))[:120] or 'file.bin'
        os.makedirs(UP_DIR, exist_ok=True)
        part = os.path.join(UP_DIR, '.tmp-' + uid + '.part')
        if idx == 0:
            with open(part, 'wb'):
                pass
        left = int(self.headers.get('Content-Length') or 0)
        with open(part, 'ab') as f:
            while left > 0:
                buf = self.rfile.read(min(1024 * 1024, left))
                if not buf:
                    break
                f.write(buf)
                left -= len(buf)
        done = idx >= total - 1
        final = None
        if done:
            final = time.strftime('%Y%m%d-%H%M%S') + '-' + name
            os.replace(part, os.path.join(UP_DIR, final))
        return self._json(200, {'ok': True, 'done': done, 'file': final})

    def _up_list(self, tok):
        if not self._up_token_ok(tok):
            return self._json(404, {'error': 'not found'})
        os.makedirs(UP_DIR, exist_ok=True)
        now = time.time()
        out = []
        for fn in os.listdir(UP_DIR):
            fp = os.path.join(UP_DIR, fn)
            if not os.path.isfile(fp):
                continue
            try:
                stt = os.stat(fp)
            except Exception:
                continue
            if fn.startswith('.tmp-'):
                if now - stt.st_mtime > 86400:
                    try:
                        os.remove(fp)
                    except Exception:
                        pass
                continue
            out.append({'name': fn, 'size': stt.st_size,
                        'mtime': int(stt.st_mtime)})
        out.sort(key=lambda x: -x['mtime'])
        return self._json(200, out)

    def _up_del(self, tok):
        if not self._up_token_ok(tok):
            return self._json(404, {'error': 'not found'})
        data = self._body_json()
        name = os.path.basename(str(data.get('name') or ''))
        if not name or name.startswith('.tmp-'):
            return self._json(400, {'error': 'bad name'})
        fp = os.path.join(UP_DIR, name)
        if not os.path.isfile(fp):
            return self._json(404, {'error': 'not found'})
        try:
            os.remove(fp)
        except Exception as e:
            return self._json(500, {'error': str(e)})
        return self._json(200, {'ok': True})

    def _up_outlist(self, tok):
        if not self._up_token_ok(tok):
            return self._json(404, {'error': 'not found'})
        os.makedirs(OUT_DIR, exist_ok=True)
        out = []
        for fn in os.listdir(OUT_DIR):
            fp = os.path.join(OUT_DIR, fn)
            if not os.path.isfile(fp):
                continue
            try:
                stt = os.stat(fp)
            except Exception:
                continue
            out.append({'name': fn, 'size': stt.st_size,
                        'mtime': int(stt.st_mtime)})
        out.sort(key=lambda x: -x['mtime'])
        return self._json(200, out)

    def _up_file(self, tok, raw_name, dirpath=None):
        if not self._up_token_ok(tok):
            return self._json(404, {'error': 'not found'})
        name = os.path.basename(unquote(raw_name))
        if not name or name.startswith('.tmp-'):
            return self._json(404, {'error': 'not found'})
        fp = os.path.join(dirpath or UP_DIR, name)
        if not os.path.isfile(fp):
            return self._json(404, {'error': 'not found'})
        self.send_response(200)
        self.send_header('Content-Type', 'application/octet-stream')
        self.send_header('Content-Length', str(os.path.getsize(fp)))
        self.send_header('Content-Disposition',
                         "attachment; filename*=UTF-8''" + quote(name))
        self.end_headers()
        with open(fp, 'rb') as f:
            while True:
                buf = f.read(1024 * 1024)
                if not buf:
                    break
                self.wfile.write(buf)

    def do_GET(self):
        path = urlparse(self.path).path
        self._vr_img = path.startswith('/vr/p/')
        um = re.match(r'^/up/([\w-]+)$', path)
        if um:
            return self._up_page(um.group(1))
        um = re.match(r'^/up/([\w-]+)/list$', path)
        if um:
            return self._up_list(um.group(1))
        um = re.match(r'^/up/([\w-]+)/file/(.+)$', path)
        if um:
            return self._up_file(um.group(1), um.group(2))
        um = re.match(r'^/up/([\w-]+)/outlist$', path)
        if um:
            return self._up_outlist(um.group(1))
        um = re.match(r'^/up/([\w-]+)/outfile/(.+)$', path)
        if um:
            return self._up_file(um.group(1), um.group(2), OUT_DIR)
        xm = re.match(r'^/vr/api/xwork/([\w-]+)$', path)
        if xm:  # timed link: same payload, gated by expiry
            st = load_state()
            link = self._find_xlink(st, xm.group(1))
            if not link:
                return self._json(404, {'error': 'not found'})
            if link['exp'] < int(time.time()):
                return self._json(410, {'error': 'expired',
                                        'expired': True})
            w = find_work(st, link['work'])
            if not w or w.get('trashed'):
                return self._json(404, {'error': 'work not found'})
            return self._work_payload(st, w)
        m = re.match(r'^/vr/api/work/([\w-]+)$', path)
        if m:  # public: viewer fetches a work's scenes
            st = load_state()
            w = find_work(st, m.group(1))
            if not w or w.get('trashed'):
                return self._json(404, {'error': 'work not found'})
            return self._work_payload(st, w)
        if path == '/vr/api/showcase':
            st = load_state()
            p = get_profile(st)
            gnames = {g['id']: g['name'] for g in st['groups']}
            out = []
            total_views = 0
            for w in st['works']:
                if w.get('trashed'):
                    continue
                total_views += w.get('views', 0)
                if w.get('showcase') is False or not w['scenes']:
                    continue
                s0 = w['scenes'][0]
                stf = os.path.join(IMG_DIR, still_name(s0['file']))
                pv = os.path.join(IMG_DIR, prev_name(s0['file']))
                if os.path.exists(stf):
                    cover = still_name(s0['file'])
                elif os.path.exists(pv):
                    cover = prev_name(s0['file'])
                else:
                    cover = s0['file']
                out.append({'id': w['id'], 'title': w['title'],
                            'cover': cover, 'img': s0['file'],
                            'count': len(w['scenes']),
                            'logo': w.get('logo'),
                            'group': gnames.get(w['group'], ''),
                            'views': w.get('views', 0),
                            'likes': w.get('likes', 0),
                            'locked': bool(w.get('view_pw'))})
            banner = p.get('banner')
            if not banner and os.path.exists(
                    os.path.join(IMG_DIR, 'banner-default.jpg')):
                banner = 'banner-default.jpg'
            return self._json(200, {
                'profile': {k: p.get(k) for k in
                            ('name', 'phone', 'wechat', 'identity',
                             'region', 'avatar', 'wechatqr')},
                'banner': banner,
                'stats': {'works': len(out), 'views': total_views},
                'works': out})
        if path == '/vr/api/stats/7d':
            if not self._authed():
                return self._json(401, {'error': 'unauthorized'})
            return self._stats_7d()
        if path == '/vr/api/state':
            if not self._authed():
                return self._json(401, {'error': 'unauthorized'})
            st = load_state()
            had_profile = 'profile' in st
            get_profile(st)
            if purge_expired(st) or not had_profile:
                save_state(st)
            return self._json(200, st)
        if path == '/vr/api/visits':
            if not self._authed():
                return self._json(401, {'error': 'unauthorized'})
            from urllib.parse import parse_qs as _pq
            _q = _pq(urlparse(self.path).query)
            return self._visits((_q.get('work') or [''])[0])
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        um = re.match(r'^/up/([\w-]+)/chunk$', path)
        if um:
            return self._up_chunk(um.group(1))
        um = re.match(r'^/up/([\w-]+)/del$', path)
        if um:
            return self._up_del(um.group(1))
        if path == '/vr/api/login':
            data = self._body_json()
            pw = (data.get('password') or '').encode('utf-8')
            if hashlib.sha256(pw).hexdigest() == PASSWORD_HASH:
                tok = secrets.token_urlsafe(24)
                SESSIONS.add(tok)
                _save_sessions()
                return self._json(200, {'ok': True}, {
                    'Set-Cookie': 'vr_session=%s; Path=/vr; HttpOnly; '
                                  'SameSite=Lax; Max-Age=2592000' % tok})
            return self._json(403, {'error': 'wrong password'})
        lm = re.match(r'^/vr/api/work/([\w-]+)/like$', path)
        if lm:
            st = load_state()
            w = find_work(st, lm.group(1))
            if not w or w.get('trashed'):
                return self._json(404, {'error': 'work not found'})
            ck = re.search(r'vrl_' + re.escape(w['id']) + r'=1',
                           self.headers.get('Cookie') or '')
            if not ck:
                w['likes'] = w.get('likes', 0) + 1
                save_state(st)
                try:
                    lb = self._body_json()
                except Exception:
                    lb = {}
                log_event({'t': 'like', 'w': w['id'],
                           'sid': str(lb.get('sid', ''))[:48],
                           'vid': str(lb.get('vid', ''))[:48]})
            return self._json(200, {'likes': w.get('likes', 0)}, {
                'Set-Cookie': 'vrl_%s=1; Path=/; Max-Age=31536000; '
                              'SameSite=Lax' % w['id']})
        um = re.match(r'^/vr/api/work/([\w-]+)/unlock$', path)
        if um:
            data = self._body_json()
            st = load_state()
            w = find_work(st, um.group(1))
            if not w or w.get('trashed'):
                return self._json(404, {'error': 'work not found'})
            pw = (data.get('password') or '').encode('utf-8')
            if not w.get('view_pw') or \
                    hashlib.sha256(pw).hexdigest() == w['view_pw']:
                w2 = dict(w)
                w2['view_pw'] = ''
                return self._work_payload(st, w2)
            return self._json(403, {'error': '密码不对'})
        xu = re.match(r'^/vr/api/xwork/([\w-]+)/unlock$', path)
        if xu:
            data = self._body_json()
            st = load_state()
            link = self._find_xlink(st, xu.group(1))
            if not link:
                return self._json(404, {'error': 'not found'})
            if link['exp'] < int(time.time()):
                return self._json(410, {'error': 'expired',
                                        'expired': True})
            w = find_work(st, link['work'])
            if not w or w.get('trashed'):
                return self._json(404, {'error': 'work not found'})
            pw = (data.get('password') or '').encode('utf-8')
            if not w.get('view_pw') or \
                    hashlib.sha256(pw).hexdigest() == w['view_pw']:
                w2 = dict(w)
                w2['view_pw'] = ''
                return self._work_payload(st, w2)
            return self._json(403, {'error': '密码不对'})
        tm = re.match(r'^/vr/api/track/(view|stay)$', path)
        if tm:
            data = self._body_json()
            st = load_state()
            w = find_work(st, data.get('id', ''))
            if not w or w.get('trashed'):
                return self._json(404, {'error': 'work not found'})
            sid = str(data.get('sid', ''))[:48]
            vid = str(data.get('vid', ''))[:48]
            if tm.group(1) == 'view':
                w['views'] = w.get('views', 0) + 1
                save_state(st)
                ip = (self.headers.get('CF-Connecting-IP')
                      or (self.headers.get('X-Forwarded-For') or '')
                      .split(',')[0].strip()
                      or self.client_address[0])
                log_event({'t': 'view', 'w': w['id'], 'sid': sid,
                           'vid': vid, 'ip': ip,
                           'ua': (self.headers.get('User-Agent') or '')[:200]})
            else:
                try:
                    sec = max(0, min(86400, int(data.get('sec', 0))))
                except Exception:
                    sec = 0
                log_event({'t': 'stay', 'w': w['id'], 'sid': sid,
                           'vid': vid, 'sec': sec})
            return self._json(200, {'ok': True})
        if not path.startswith('/vr/api/'):
            return self._json(404, {'error': 'not found'})
        if not self._authed():
            return self._json(401, {'error': 'unauthorized'})
        handler = {
            '/vr/api/logout': self._logout,
            '/vr/api/group/create': self._group_create,
            '/vr/api/group/delete': self._group_delete,
            '/vr/api/work/create': self._work_create,
            '/vr/api/work/update': self._work_update,
            '/vr/api/work/delete': self._work_delete,
            '/vr/api/work/restore': self._work_restore,
            '/vr/api/work/purge': self._work_purge,
            '/vr/api/profile/update': self._profile_update,
            '/vr/api/profile/media': self._profile_media,
            '/vr/api/ai/chat': self._ai_chat,
            '/vr/api/work/logo': self._work_logo,
            '/vr/api/scene/add': self._scene_add,
            '/vr/api/scene/update': self._scene_update,
            '/vr/api/scene/delete': self._scene_delete,
            '/vr/api/scene/reorder': self._scene_reorder,
            '/vr/api/scene/replace': self._scene_replace,
            '/vr/api/scene/hotspots': self._scene_hotspots,
            '/vr/api/work/xlink': self._xlink_create,
            '/vr/api/work/xlink-list': self._xlink_list,
            '/vr/api/work/xlink-revoke': self._xlink_revoke,
            '/vr/api/work/music': self._music_upload,
            '/vr/api/work/hsimg': self._hsimg_upload,
            '/vr/api/work/music-delete': self._music_delete,
            '/vr/api/musiclib/upload': self._musiclib_upload,
            '/vr/api/musiclib/delete': self._musiclib_delete,
            '/vr/api/work/music-apply': self._music_apply,
        }.get(path)
        if handler:
            return handler()
        return self._json(404, {'error': 'not found'})

    def _stats_7d(self):
        from datetime import datetime, timedelta, timezone
        tz = timezone(timedelta(hours=8))
        today = datetime.now(tz).date()
        day_list = [today - timedelta(days=i) for i in range(6, -1, -1)]
        days = {d.isoformat(): {'date': d.isoformat(), 'views': 0,
                                'stay': 0, 'likes': 0} for d in day_list}
        stay_max = {}
        wagg = {}
        day_vids = {d: set() for d in days}
        work_vids = {}
        all_vids = set()
        try:
            with open(EVENTS_FILE, encoding='utf-8') as f:
                lines = f.read().splitlines()
        except OSError:
            lines = []
        for ln in lines:
            try:
                ev = json.loads(ln)
            except Exception:
                continue
            d = datetime.fromtimestamp(ev.get('ts', 0), tz).date().isoformat()
            if d not in days:
                continue
            wid = ev.get('w', '')
            wa = wagg.setdefault(wid, {'views': 0, 'stay': 0, 'likes': 0})
            t = ev.get('t')
            if t == 'view':
                days[d]['views'] += 1
                wa['views'] += 1
                vid = ev.get('vid', '')
                if vid:
                    day_vids[d].add(vid)
                    work_vids.setdefault(wid, set()).add(vid)
                    all_vids.add(vid)
            elif t == 'like':
                days[d]['likes'] += 1
                wa['likes'] += 1
            elif t == 'stay':
                k = (d, ev.get('sid', ''), wid)
                sec = int(ev.get('sec', 0) or 0)
                if sec > stay_max.get(k, 0):
                    stay_max[k] = sec
        for (d, _sid, wid), sec in stay_max.items():
            days[d]['stay'] += sec
            if wid in wagg:
                wagg[wid]['stay'] += sec
        st = load_state()
        titles = {w['id']: w['title'] for w in st['works']}
        out_days = []
        tot = {'views': 0, 'stay': 0, 'likes': 0}
        for d in day_list:
            row = days[d.isoformat()]
            row['visitors'] = len(day_vids[d.isoformat()])
            row['avg'] = row['stay'] // row['views'] if row['views'] else 0
            out_days.append(row)
            for k in tot:
                tot[k] += row[k]
        tot['avg'] = tot['stay'] // tot['views'] if tot['views'] else 0
        tot['visitors'] = len(all_vids)
        out_works = [{'id': wid, 'title': titles.get(wid, '（已删除作品）'),
                      **a} for wid, a in wagg.items()
                     if a['views'] or a['likes']]
        for a in out_works:
            a['avg'] = a['stay'] // a['views'] if a['views'] else 0
            a['visitors'] = len(work_vids.get(a['id'], set()))
        out_works.sort(key=lambda a: -a['views'])
        return self._json(200, {'days': out_days, 'works': out_works,
                                'totals': tot})

    def _visits(self, only_work=''):
        def device(ua):
            ua = ua or ''
            if 'iPhone' in ua:
                return 'iPhone'
            if 'iPad' in ua:
                return 'iPad'
            if 'Android' in ua:
                return '安卓手机'
            if 'Windows' in ua:
                return 'Windows 电脑'
            if 'Macintosh' in ua:
                return 'Mac 电脑'
            return '其他设备'
        try:
            with open(EVENTS_FILE, encoding='utf-8') as f:
                lines = f.read().splitlines()
        except OSError:
            lines = []
        views, stay, likes = [], {}, set()
        for ln in lines:
            try:
                ev = json.loads(ln)
            except Exception:
                continue
            if ev.get('t') == 'view':
                views.append(ev)
            elif ev.get('t') == 'stay':
                k = ev.get('sid', '')
                if int(ev.get('sec', 0) or 0) > stay.get(k, 0):
                    stay[k] = int(ev.get('sec', 0) or 0)
            elif ev.get('t') == 'like' and ev.get('sid'):
                likes.add(ev['sid'])
        st = load_state()
        works = {w['id']: w for w in st['works']}
        if only_work:
            views = [e for e in views if e.get('w') == only_work][-100:]
        else:
            views = views[-60:]
        out = []
        for ev in views[::-1]:
            w = works.get(ev.get('w', ''), {})
            out.append({'ts': ev.get('ts', 0),
                        'title': w.get('title', '（已删除作品）'),
                        'vid': (ev.get('vid', '') or '')[-6:],
                        'ip': ev.get('ip', ''),
                        'device': device(ev.get('ua', '')),
                        'stay': stay.get(ev.get('sid', ''), 0),
                        'liked': ev.get('sid', '') in likes,
                        'client': w.get('client') or {}})
        return self._json(200, {'visits': out})

    # ---------- AI 管家 ----------
    def _ai_chat(self):
        data = self._body_json()
        msgs = [m for m in (data.get('messages') or [])
                if m.get('role') in ('user', 'assistant') and m.get('content')][-10:]
        if not msgs:
            return self._json(400, {'error': 'empty'})
        st = load_state()
        prof = get_profile(st)
        gname = {g['id']: g['name'] for g in st['groups']}
        wlines = []
        for w in st['works']:
            if w.get('trashed'):
                continue
            cl = w.get('client') or {}
            wlines.append('- 《%s》(id:%s) 分组:%s 场景:%d 人气:%s 点赞:%s 主页展示:%s 观看密码:%s 客户:%s %s' % (
                w['title'], w['id'], gname.get(w['group'], ''), len(w['scenes']),
                w.get('views', 0), w.get('likes', 0),
                '开' if w.get('showcase') is not False else '关',
                '有' if w.get('view_pw') else '无',
                cl.get('name', ''), cl.get('contact', '')))
        ctx = ('主页资料：名称=%s 电话=%s 微信=%s 身份=%s 地区=%s\n作品共%d个：\n%s' % (
            prof.get('name', ''), prof.get('phone', ''), prof.get('wechat', ''),
            prof.get('identity', ''), prof.get('region', ''),
            len(wlines), '\n'.join(wlines) or '（暂无作品）'))
        system = ('你是「点景 DianJing」全景平台的 AI 智能管家，帮主人管理他的全景主页和作品。说话简洁亲切，用中文。\n'
                  '当前数据：\n' + ctx + '\n'
                  '当主人要求执行操作时，你的回复里要单独附一个动作块，格式严格如下：\n'
                  '```action\n{"action": "动作名", "args": {...}}\n```\n'
                  '可用动作：\n'
                  'update_profile 改主页资料，args 可含 name/phone/wechat/identity/region\n'
                  'rename_work 改作品名，args: work(作品标题或id), title(新名)\n'
                  'set_view_password 设/清观看密码，args: work, password(空字符串=取消密码)\n'
                  'toggle_showcase 开关主页展示，args: work, on(true/false)\n'
                  'get_share_link 取作品的分享(反馈)链接，args: work\n'
                  'find_client 查客户，args: query(姓名/电话/作品名关键词)\n'
                  'set_client 登记/修改作品的客户信息，args: work, name, contact, note(给到的才填)\n'
                  'set_logo_avatar 把主页头像设为作品的 Logo，args: work\n'
                  'stats 看总数据，args: {}\n'
                  '主人经常在一条消息里同时给好几件事，比如「滨湖花园 小刘 13800000000」就是：项目名「滨湖花园」+客户名「小刘」+电话「13800000000」。遇到这种要拆开识别，每件事发一个动作块，可以在一条回复里连发多个动作块，系统会逐个执行。手机号一般是 11 位数字，也可能是微信号。主人刚合成的作品就是要登记的对象，别问他是哪一个。系统会把执行结果发回给你，你再用一句话向主人汇报。'
                  '只是聊天或答疑时不要发动作块。不要编造数据，只用上面给的当前数据。')
        convo = [{'role': 'system', 'content': system}] + msgs
        try:
            token = open(AI_TOKEN_FILE, encoding='utf-8').read().strip()
        except Exception:
            token = ''
        actions_done = []
        links = []
        reply = ''
        for _round in range(3):
            out = self._llm_call(token, convo)
            if out is None:
                return self._json(200, {
                    'reply': 'AI 大脑暂时连不上（智能通道离线中）。先用下面的快捷按钮：一键合成、看数据、拿链接都还能用。',
                    'offline': True, 'actions': actions_done, 'links': links})
            blocks = re.findall(r'```action\s*(\{.*?\})\s*```', out, re.S)
            if not blocks:
                reply = out.strip()
                break
            convo.append({'role': 'assistant', 'content': out})
            results = []
            for b in blocks:
                try:
                    act = json.loads(b)
                except Exception:
                    continue
                r1 = self._ai_exec(st, act, links)
                actions_done.append(r1)
                results.append(r1)
            if not results:
                reply = '这个操作我没理解，换个说法试试。'
                break
            convo.append({'role': 'user', 'content': '动作执行结果：' + '；'.join(results)})
        if not reply:
            reply = actions_done[-1] if actions_done else '好的。'
        return self._json(200, {'reply': reply, 'actions': actions_done,
                                'links': links})

    def _llm_call(self, token, convo):
        import urllib.request
        if not token:
            return None
        body = json.dumps({'model': 'smart', 'messages': convo,
                           'stream': False}).encode('utf-8')
        req = urllib.request.Request(
            os.environ.get('DIANJING_LLM_URL', 'http://127.0.0.1:3000/v1/chat/completions'), data=body,
            headers={'Content-Type': 'application/json',
                     'Authorization': 'Bearer ' + token})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.loads(r.read().decode('utf-8'))
            return d['choices'][0]['message']['content']
        except Exception:
            return None

    def _ai_exec(self, st, act, links):
        name = act.get('action')
        args = act.get('args') or {}

        def find(q):
            q = str(q or '')
            for w in st['works']:
                if not w.get('trashed') and (w['id'] == q or w['title'] == q):
                    return w
            for w in st['works']:
                if not w.get('trashed') and q and q in w['title']:
                    return w
            return None

        if name == 'update_profile':
            p = get_profile(st)
            changed = []
            for k in ('name', 'phone', 'wechat', 'identity', 'region'):
                if k in args and str(args[k]).strip():
                    p[k] = str(args[k]).strip()[:40]
                    changed.append(k)
            save_state(st)
            return '已更新主页资料：' + ('、'.join(changed) if changed else '无变化')
        if name == 'rename_work':
            w = find(args.get('work'))
            if not w:
                return '没找到这个作品'
            w['title'] = str(args.get('title') or w['title']).strip()[:60]
            save_state(st)
            return '已把作品改名为《%s》' % w['title']
        if name == 'set_view_password':
            w = find(args.get('work'))
            if not w:
                return '没找到这个作品'
            pw = str(args.get('password') or '').strip()
            w['view_pw'] = (hashlib.sha256(pw.encode('utf-8')).hexdigest()
                            if pw else '')
            save_state(st)
            return ('已给《%s》设置观看密码' % w['title']) if pw else ('已取消《%s》的观看密码' % w['title'])
        if name == 'toggle_showcase':
            w = find(args.get('work'))
            if not w:
                return '没找到这个作品'
            w['showcase'] = bool(args.get('on'))
            save_state(st)
            return '《%s》主页展示已%s' % (w['title'], '开启' if w['showcase'] else '关闭')
        if name == 'get_share_link':
            w = find(args.get('work'))
            if not w:
                return '没找到这个作品'
            url = 'https://example.com/v/' + w['id']
            links.append({'title': w['title'], 'url': url})
            return '《%s》的反馈链接已备好' % w['title']
        if name == 'set_client':
            w = find(args.get('work'))
            if not w:
                return '没找到这个作品'
            cl = dict(w.get('client') or {})
            for k in ('name', 'contact', 'note'):
                if k in args and str(args[k]).strip():
                    cl[k] = str(args[k]).strip()[:60]
            w['client'] = cl
            save_state(st)
            return '已给《%s》登记客户：%s %s' % (w['title'], cl.get('name', ''), cl.get('contact', ''))
        if name == 'set_logo_avatar':
            w = find(args.get('work'))
            if not w:
                return '没找到这个作品'
            av = get_profile(st).get('avatar')
            if not av:
                return '主页还没设头像，没法拿来当 Logo'
            src = os.path.join(IMG_DIR, av)
            if not os.path.exists(src):
                return '头像文件不见了'
            import shutil
            dst_name = 'logo-' + w['id'] + '.jpg'
            shutil.copyfile(src, os.path.join(IMG_DIR, dst_name))
            w['logo'] = dst_name
            save_state(st)
            return '已把主页头像设为《%s》的 Logo' % w['title']
        if name == 'find_client':
            q = str(args.get('query') or '')
            hits = []
            for w in st['works']:
                cl = w.get('client') or {}
                if w.get('trashed') or not (cl.get('name') or cl.get('contact')):
                    continue
                if not q or q in (cl.get('name', '') + cl.get('contact', '') + w['title']):
                    hits.append('%s（%s）— 作品《%s》' % (
                        cl.get('name') or '未填名',
                        cl.get('contact') or '未填联系方式', w['title']))
            return '找到 %d 位客户：%s' % (len(hits), '；'.join(hits) if hits else '无')
        if name == 'stats':
            live = [w for w in st['works'] if not w.get('trashed')]
            return '共 %d 个作品，总人气 %d，总点赞 %d，垃圾箱 %d 个' % (
                len(live), sum(w.get('views', 0) for w in live),
                sum(w.get('likes', 0) for w in live), len(st['works']) - len(live))
        return '未知动作：' + str(name)

    # ---------- groups ----------
    def _logout(self):
        t = self._session_token()
        if t:
            SESSIONS.discard(t)
            _save_sessions()
        return self._json(200, {'ok': True})

    def _group_create(self):
        data = self._body_json()
        name = (data.get('name') or '').strip()[:30]
        if not name:
            return self._json(400, {'error': '分组名不能为空'})
        st = load_state()
        g = {'id': new_id('g'), 'name': name}
        st['groups'].append(g)
        save_state(st)
        return self._json(200, {'group': g})

    def _group_delete(self):
        data = self._body_json()
        gid = data.get('id')
        if gid == 'default':
            return self._json(400, {'error': '默认分组不能删'})
        st = load_state()
        st['groups'] = [g for g in st['groups'] if g['id'] != gid]
        for w in st['works']:
            if w['group'] == gid:
                w['group'] = 'default'
        save_state(st)
        return self._json(200, {'ok': True})

    # ---------- works ----------
    def _work_create(self):
        data = self._body_json()
        title = (data.get('title') or '').strip()[:60] or '未命名作品'
        st = load_state()
        gid = data.get('group') or 'default'
        if not any(g['id'] == gid for g in st['groups']):
            gid = 'default'
        w = {'id': new_id('w'), 'title': title, 'group': gid,
             'created': now_bj(), 'scenes': []}
        cl = clean_client(data)
        if cl:
            w['client'] = cl
        st['works'].insert(0, w)
        save_state(st)
        return self._json(200, {'work': w})

    def _work_update(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        if data.get('title'):
            w['title'] = data['title'].strip()[:60]
        if data.get('group') and any(g['id'] == data['group']
                                     for g in st['groups']):
            w['group'] = data['group']
        if 'showcase' in data:
            w['showcase'] = bool(data['showcase'])
        if 'client' in data:
            cl = clean_client(data)
            if cl:
                w['client'] = cl
            else:
                w.pop('client', None)
        if 'logo' in data and data['logo'] is None and w.get('logo'):
            try:
                os.remove(os.path.join(IMG_DIR, w['logo']))
            except OSError:
                pass
            w.pop('logo', None)
        if 'view_password' in data:
            pw = (data.get('view_password') or '').strip()
            w['view_pw'] = hashlib.sha256(pw.encode('utf-8')).hexdigest() \
                if pw else ''
        save_state(st)
        return self._json(200, {'ok': True})

    def _work_delete(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        w['trashed'] = int(time.time())
        save_state(st)
        return self._json(200, {'ok': True})

    def _work_restore(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        w.pop('trashed', None)
        save_state(st)
        return self._json(200, {'ok': True})

    def _work_purge(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        for s in w['scenes']:
            remove_img(s['file'])
            for hsp in (s.get('hotspots') or []):
                for fn in (hsp.get('img') or []):
                    try:
                        os.remove(os.path.join(IMG_DIR, fn))
                    except OSError:
                        pass
        if w.get('music'):
            try:
                os.remove(os.path.join(IMG_DIR, w['music']))
            except OSError:
                pass
        if w.get('logo'):
            try:
                os.remove(os.path.join(IMG_DIR, w['logo']))
            except OSError:
                pass
        st['works'] = [x for x in st['works'] if x['id'] != w['id']]
        save_state(st)
        return self._json(200, {'ok': True})

    def _profile_update(self):
        data = self._body_json()
        st = load_state()
        p = get_profile(st)
        for k in ('name', 'phone', 'wechat', 'identity', 'region'):
            if k in data:
                p[k] = str(data[k]).strip()[:40]
        save_state(st)
        return self._json(200, {'ok': True, 'profile': p})

    def _profile_media(self):
        import io
        from PIL import Image, ImageOps
        fields, up, err = self._read_upload()
        if err:
            return self._json(400, {'error': err})
        kind = (fields or {}).get('kind', '')
        if kind not in ('avatar', 'banner', 'wechatqr'):
            return self._json(400, {'error': 'bad kind'})
        ext, data = up
        try:
            im = Image.open(io.BytesIO(data))
            im = ImageOps.exif_transpose(im).convert('RGB')
        except Exception:
            return self._json(400, {'error': '图片打不开'})
        if kind == 'wechatqr':
            if max(im.size) > 1024:
                r = 1024 / max(im.size)
                im = im.resize((int(im.size[0] * r), int(im.size[1] * r)),
                               Image.LANCZOS)
            fname = 'profile-wechatqr.jpg'
        elif kind == 'avatar':
            w0, h0 = im.size
            side = min(w0, h0)
            im = im.crop(((w0 - side) // 2, (h0 - side) // 2,
                          (w0 + side) // 2, (h0 + side) // 2))
            im = im.resize((512, 512), Image.LANCZOS)
            fname = 'profile-avatar.jpg'
        else:
            if im.size[0] > 2048:
                im = im.resize((2048, int(im.size[1] * 2048 / im.size[0])),
                               Image.LANCZOS)
            fname = 'profile-banner.jpg'
        im.save(os.path.join(IMG_DIR, fname), 'JPEG', quality=88)
        st = load_state()
        p = get_profile(st)
        p[kind] = fname
        save_state(st)
        return self._json(200, {'ok': True, 'file': fname})

    # ---------- scenes ----------
    def _read_upload(self):
        m = re.search(r'boundary=(.+)$', self.headers.get('Content-Type') or '')
        if not m:
            return None, None, 'no boundary'
        fields, files = parse_multipart(self._body(),
                                        m.group(1).strip().encode())
        if 'file' not in files:
            return fields, None, 'no file'
        filename, data = files['file']
        ext = os.path.splitext(filename)[1].lower()
        if ext not in IMG_EXTS:
            return fields, None, '只支持 jpg / png / webp'
        if len(data) > MAX_IMG:
            return fields, None, '文件超过 80MB'
        return fields, (ext, data), None

    def _hsimg_upload(self):
        fields, up, err = self._read_upload()
        if up is None:
            return self._json(400, {'error': err or '请选择图片文件'})
        st = load_state()
        w = find_work(st, fields.get('work_id', ''))
        if not w:
            return self._json(404, {'error': 'work not found'})
        ext, data = up
        fname = '%s-hs-%s%s' % (w['id'], secrets.token_hex(4), ext)
        with open(os.path.join(IMG_DIR, fname), 'wb') as f:
            f.write(data)
        return self._json(200, {'ok': True, 'file': fname})

    def _work_logo(self):
        fields, up, err = self._read_upload()
        if up is None:
            return self._json(400, {'error': err or '请选择图片文件'})
        st = load_state()
        w = find_work(st, fields.get('work_id', ''))
        if not w:
            return self._json(404, {'error': 'work not found'})
        ext, data = up
        fname = '%s-logo%s' % (w['id'], ext)
        if w.get('logo') and w['logo'] != fname:
            try:
                os.remove(os.path.join(IMG_DIR, w['logo']))
            except OSError:
                pass
        with open(os.path.join(IMG_DIR, fname), 'wb') as f:
            f.write(data)
        shrink_logo(fname)
        w['logo'] = fname
        save_state(st)
        return self._json(200, {'ok': True, 'work': w})

    def _xlink_create(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('id', ''))
        if not w or w.get('trashed'):
            return self._json(404, {'error': 'work not found'})
        try:
            hours = float(data.get('hours', 24))
        except Exception:
            hours = 24
        hours = max(1, min(24 * 30, hours))
        code = secrets.token_hex(4)
        link = {'code': code, 'work': w['id'],
                'exp': int(time.time() + hours * 3600),
                'created': int(time.time())}
        st.setdefault('xlinks', []).append(link)
        save_state(st)
        return self._json(200, {'ok': True, 'code': code,
                                'exp': link['exp'],
                                'path': '/x/' + code})

    def _xlink_list(self):
        data = self._body_json()
        st = load_state()
        now = int(time.time())
        out = [{'code': x['code'], 'exp': x['exp'],
                'created': x['created']}
               for x in st.get('xlinks', [])
               if x['work'] == data.get('id', '') and x['exp'] > now]
        return self._json(200, {'links': out})

    def _xlink_revoke(self):
        data = self._body_json()
        st = load_state()
        st['xlinks'] = [x for x in st.get('xlinks', [])
                        if x['code'] != data.get('code', '')]
        save_state(st)
        return self._json(200, {'ok': True})

    def _music_upload(self):
        m = re.search(r'boundary=(.+)$',
                      self.headers.get('Content-Type') or '')
        if not m:
            return self._json(400, {'error': 'bad upload'})
        fields, files = parse_multipart(self._body(),
                                        m.group(1).strip().encode())
        if 'file' not in files:
            return self._json(400, {'error': '请选择音乐文件'})
        filename, data = files['file']
        ext = os.path.splitext(filename)[1].lower()
        if ext not in ('.mp3', '.ogg', '.m4a'):
            return self._json(400, {'error': '只支持 mp3 / ogg / m4a'})
        if len(data) > 20 * 1024 * 1024:
            return self._json(400, {'error': '音乐文件超过 20MB'})
        st = load_state()
        w = find_work(st, fields.get('work_id', ''))
        if not w:
            return self._json(404, {'error': 'work not found'})
        fname = '%s-music%s' % (w['id'], ext)
        if w.get('music') and w['music'] != fname:
            try:
                os.remove(os.path.join(IMG_DIR, w['music']))
            except OSError:
                pass
        with open(os.path.join(IMG_DIR, fname), 'wb') as f:
            f.write(data)
        w['music'] = fname
        save_state(st)
        return self._json(200, {'ok': True, 'music': fname})

    def _music_delete(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('id', ''))
        if not w:
            return self._json(404, {'error': 'work not found'})
        if w.get('music'):
            try:
                os.remove(os.path.join(IMG_DIR, w['music']))
            except OSError:
                pass
        w['music'] = None
        save_state(st)
        return self._json(200, {'ok': True})

    def _musiclib_upload(self):
        m = re.search(r'boundary=(.+)$',
                      self.headers.get('Content-Type') or '')
        if not m:
            return self._json(400, {'error': 'bad upload'})
        fields, files = parse_multipart(self._body(),
                                        m.group(1).strip().encode())
        if 'file' not in files:
            return self._json(400, {'error': '请选择音乐文件'})
        filename, data = files['file']
        ext = os.path.splitext(filename)[1].lower()
        if ext not in ('.mp3', '.ogg', '.m4a'):
            return self._json(400, {'error': '只支持 mp3 / ogg / m4a'})
        if len(data) > 20 * 1024 * 1024:
            return self._json(400, {'error': '音乐文件超过 20MB'})
        st = load_state()
        lib = music_lib(st)
        mine = [e for e in lib if not e.get('preset')]
        if len(mine) >= 20:
            return self._json(400, {'error': '音乐库最多 20 首，先删掉不用的'})
        nid = 'lib-' + secrets.token_hex(4)
        fname = nid + ext
        with open(os.path.join(IMG_DIR, fname), 'wb') as f:
            f.write(data)
        name = os.path.basename(filename).replace('\x00', '').strip()[:80] or fname
        entry = {'id': nid, 'name': name, 'file': fname}
        lib.append(entry)
        save_state(st)
        return self._json(200, {'ok': True, 'entry': entry})

    def _musiclib_delete(self):
        data = self._body_json()
        st = load_state()
        lib = music_lib(st)
        ent = None
        for e in lib:
            if e['id'] == data.get('id'):
                ent = e
        if not ent:
            return self._json(404, {'error': 'music not found'})
        if ent.get('preset'):
            return self._json(400, {'error': '内置音乐不能删除'})
        try:
            os.remove(os.path.join(IMG_DIR, ent['file']))
        except OSError:
            pass
        st['musiclib'] = [e for e in lib if e['id'] != ent['id']]
        for w in st['works']:
            if w.get('music') == ent['id']:
                w['music'] = None
            for s in w['scenes']:
                if s.get('music') == ent['id']:
                    s['music'] = None
        save_state(st)
        return self._json(200, {'ok': True})

    def _music_apply(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('work_id', ''))
        if not w:
            return self._json(404, {'error': 'work not found'})
        lib_id = data.get('lib_id')
        if lib_id is not None and not music_entry(st, lib_id):
            return self._json(400, {'error': 'music not in library'})
        if data.get('scope') == 'scene':
            scene = None
            for sc in w['scenes']:
                if sc['id'] == data.get('scene_id'):
                    scene = sc
            if not scene:
                return self._json(404, {'error': 'scene not found'})
            scene['music'] = lib_id if lib_id else 'off'
        else:
            w['music'] = lib_id
            for sc in w['scenes']:
                sc.pop('music', None)
        save_state(st)
        return self._json(200, {'ok': True})

    def _scene_hotspots(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('work_id', ''))
        if not w:
            return self._json(404, {'error': 'work not found'})
        scene = None
        for sc in w['scenes']:
            if sc['id'] == data.get('scene_id'):
                scene = sc
        if not scene:
            return self._json(404, {'error': 'scene not found'})
        valid = {sc['id'] for sc in w['scenes']}
        icons = {'up', 'left', 'right', 'down', 'dot', 'ring',
                 'hand', 'search', 'info', 'star'}
        out = []
        for hsp in (data.get('hotspots') or [])[:30]:
            try:
                yaw = float(hsp.get('yaw', 0))
                pitch = max(-1.45, min(1.45, float(hsp.get('pitch', 0))))
            except Exception:
                continue
            htype = str(hsp.get('type') or 'scene')
            if htype not in ('scene', 'text', 'link', 'image', 'none'):
                htype = 'scene'
            item = {'id': str(hsp.get('id') or
                              ('h-' + secrets.token_hex(3))),
                    'yaw': yaw, 'pitch': pitch, 'type': htype,
                    'label': str(hsp.get('label', ''))[:24],
                    'icon': str(hsp.get('icon') or 'up')
                    if str(hsp.get('icon') or 'up') in icons else 'up',
                    'showLabel': bool(hsp.get('showLabel', True))}
            try:
                item['size'] = max(0.6, min(1.8,
                                            float(hsp.get('size', 1))))
            except Exception:
                item['size'] = 1
            if htype == 'scene':
                tgt = hsp.get('target', '')
                if tgt not in valid or tgt == scene['id']:
                    continue
                item['target'] = tgt
            elif htype == 'text':
                txt = str(hsp.get('text', '')).strip()[:500]
                if not txt:
                    continue
                item['text'] = txt
            elif htype == 'link':
                url = str(hsp.get('url', '')).strip()[:300]
                if not (url.startswith('http://') or
                        url.startswith('https://')):
                    continue
                item['url'] = url
            elif htype == 'image':
                pref = w['id'] + '-hs-'
                imgs = []
                for fn in (hsp.get('img') or [])[:6]:
                    fn = str(fn)
                    if fn.startswith(pref) and \
                            re.fullmatch(r'[A-Za-z0-9_.\-]+', fn):
                        imgs.append(fn)
                if not imgs:
                    continue
                item['img'] = imgs
                item['nodl'] = bool(hsp.get('nodl'))
            out.append(item)
        scene['hotspots'] = out
        save_state(st)
        return self._json(200, {'ok': True, 'hotspots': out})

    def _scene_add(self):
        fields, up, err = self._read_upload()
        if err:
            return self._json(400, {'error': err})
        st = load_state()
        w = find_work(st, fields.get('work_id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        if len(w['scenes']) >= 20:
            return self._json(400, {'error': '一个作品最多 20 个场景'})
        ext, data = up
        sid = 's-' + secrets.token_hex(4)
        fname = '%s-%s%s' % (w['id'], sid, ext)
        with open(os.path.join(IMG_DIR, fname), 'wb') as f:
            f.write(data)
        normalize_image(fname)
        make_preview(fname)
        make_still(fname)
        name = (fields.get('name') or '').strip()[:40] or \
            ('场景 %d' % (len(w['scenes']) + 1))
        scene = {'id': sid, 'name': name, 'file': fname}
        w['scenes'].append(scene)
        save_state(st)
        return self._json(200, {'scene': scene})

    def _scene_update(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('work_id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        for s in w['scenes']:
            if s['id'] == data.get('scene_id'):
                if data.get('name'):
                    s['name'] = data['name'].strip()[:40]
                if 'group' in data:
                    s['group'] = str(data.get('group') or '').strip()[:30]
        save_state(st)
        return self._json(200, {'ok': True})

    def _scene_delete(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('work_id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        keep = []
        for s in w['scenes']:
            if s['id'] == data.get('scene_id'):
                remove_img(s['file'])
            else:
                if s.get('hotspots'):
                    s['hotspots'] = [x for x in s['hotspots']
                                      if x.get('target')
                                      != data.get('scene_id')]
                keep.append(s)
        w['scenes'] = keep
        save_state(st)
        return self._json(200, {'ok': True})

    def _scene_reorder(self):
        data = self._body_json()
        st = load_state()
        w = find_work(st, data.get('work_id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        order = data.get('order') or []
        by_id = {s['id']: s for s in w['scenes']}
        new_scenes = [by_id[i] for i in order if i in by_id]
        for s in w['scenes']:
            if s not in new_scenes:
                new_scenes.append(s)
        w['scenes'] = new_scenes
        save_state(st)
        return self._json(200, {'ok': True})

    def _scene_replace(self):
        fields, up, err = self._read_upload()
        if err:
            return self._json(400, {'error': err})
        st = load_state()
        w = find_work(st, fields.get('work_id'))
        if not w:
            return self._json(404, {'error': 'work not found'})
        scene = None
        for s in w['scenes']:
            if s['id'] == fields.get('scene_id'):
                scene = s
        if not scene:
            return self._json(404, {'error': 'scene not found'})
        ext, data = up
        remove_img(scene['file'])
        fname = '%s-%s%s' % (w['id'], scene['id'], ext)
        with open(os.path.join(IMG_DIR, fname), 'wb') as f:
            f.write(data)
        normalize_image(fname)
        make_preview(fname)
        make_still(fname)
        scene['file'] = fname
        save_state(st)
        return self._json(200, {'scene': scene})


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 10001
    ThreadingHTTPServer(('127.0.0.1', port), H).serve_forever()
