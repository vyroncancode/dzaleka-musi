import os, re, json, sqlite3, secrets, time
from datetime import datetime
from urllib.parse import urlparse, parse_qs, quote
from urllib.request import urlopen
from flask import Flask, g, render_template, request, redirect, session, abort, flash, url_for
from werkzeug.security import generate_password_hash, check_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
IMG = os.path.join(BASE, 'static', 'image')
DB = os.path.join(BASE, 'instance', 'music.db')
ADMIN = '/admin/admin-center'
os.makedirs(os.path.dirname(DB), exist_ok=True)
os.makedirs(IMG, exist_ok=True)

def secret():
    p = os.path.join(BASE, 'instance', 'secret.key')
    if not os.path.exists(p):
        open(p, 'w').write(secrets.token_hex(32))
    return open(p).read()

app = Flask(__name__)
app.config.update(SECRET_KEY=secret(), MAX_CONTENT_LENGTH=4 * 1024 * 1024,
                  SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_HTTPONLY=True)

def db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    if 'db' in g:
        g.db.close()

def q(sql, *a):
    return db().execute(sql, a).fetchall()

def one(sql, *a):
    return db().execute(sql, a).fetchone()

def run(sql, *a):
    db().execute(sql, a)
    db().commit()

def slugify(s):
    base = re.sub(r'[^a-z0-9]+', '-', s.lower()).strip('-') or 'artist'
    slug, n = base, 2
    while one('SELECT 1 FROM artists WHERE slug=?', slug):
        slug, n = f'{base}-{n}', n + 1
    return slug

def init():
    c = sqlite3.connect(DB)
    c.executescript('''
    CREATE TABLE IF NOT EXISTS artists(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, name TEXT, bio TEXT DEFAULT '', photo TEXT DEFAULT '',
      youtube TEXT DEFAULT '', instagram TEXT DEFAULT '', facebook TEXT DEFAULT '', spotify TEXT DEFAULT '', banned INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS releases(id INTEGER PRIMARY KEY, artist_id INTEGER, title TEXT, url TEXT, released TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS submissions(id INTEGER PRIMARY KEY, artist TEXT, title TEXT, connection TEXT, contact TEXT, link TEXT, notes TEXT, status TEXT DEFAULT 'pending', created TEXT);
    CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, name TEXT, contact TEXT, topic TEXT, message TEXT, created TEXT);
    CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, body TEXT, created TEXT);
    CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);''')
    if not c.execute('SELECT 1 FROM settings').fetchone():
        c.execute("INSERT INTO settings VALUES('password',?)", (generate_password_hash('0000'),))
        for name, slug, photo in [('Djemira Classic','djemira-classic','djemira.png'), ('Cecile','cecile','cecile.png'),
            ('Atolo David','atolo-david','atolo.png'), ('Jay Extra','jay-extra','jay.png'), ('Valless Antony','valless-antony','val.png'),
            ('Job Yanga','job-yanga','job.png'), ('Tresor Mpauni (Menes La Plume)','tresor-mpauni','Tresor.png'),
            ('Felixson Shukuru','felixson-shukuru','fil.png')]:
            c.execute('INSERT INTO artists(name,slug,photo) VALUES(?,?,?)', (name, slug, photo))
        c.execute("UPDATE artists SET bio=? WHERE slug='djemira-classic'", ('Djemira Classic is a Congolese musician living in Malawi, known as a singer and drum player. His real name is Jeremie Msambya Djemy, and he was born in Goma, North Kivu Province in the Democratic Republic of Congo (DRC).',))
    c.commit()
    c.close()

def upgrade():
    c = sqlite3.connect(DB)
    def add(t, col, kind="TEXT DEFAULT ''"):
        if col not in [r[1] for r in c.execute(f'PRAGMA table_info({t})')]:
            c.execute(f'ALTER TABLE {t} ADD COLUMN {col} {kind}')
            return True
    if add('artists', 'home', 'INTEGER DEFAULT 0'):
        for n, r in enumerate(c.execute('SELECT id FROM artists ORDER BY id LIMIT 8').fetchall(), 1):
            c.execute('UPDATE artists SET home=? WHERE id=?', (n, r[0]))
    for col in ('tiktok','soundcloud','website','genre','location','realname','phone','email','private_notes'):
        add('artists', col)
    add('artists', 'verified', 'INTEGER DEFAULT 0')
    add('releases', 'hidden', 'INTEGER DEFAULT 0')
    add('messages', 'seen', 'INTEGER DEFAULT 0')
    add('submissions', 'artist_id', 'INTEGER')
    c.executescript("CREATE TABLE IF NOT EXISTS views(day TEXT, artist_id INTEGER, n INTEGER, PRIMARY KEY(day,artist_id)); CREATE TABLE IF NOT EXISTS log(id INTEGER PRIMARY KEY, what TEXT, at TEXT);")
    c.commit()
    c.close()

init()
upgrade()

def socials():
    r = one("SELECT v FROM settings WHERE k='socials'")
    return json.loads(r['v']) if r else []

@app.template_filter()
def ytid(url):
    e = embed(url)
    return e.rsplit('/', 1)[1] if 'youtube' in e and 'videoseries' not in e else ''

def title_of(url):
    e = embed(url)
    base = 'https://open.spotify.com/oembed?url=' if 'spotify' in e else 'https://www.youtube.com/oembed?format=json&url=' if e else ''
    try:
        return json.load(urlopen(base + quote(url, safe=''), timeout=5))['title'] if base else ''
    except Exception:
        return ''

@app.template_global()
def photo(a):
    p = a['photo']
    return url_for('static', filename='image/' + (p if p and os.path.exists(os.path.join(IMG, p)) else 'placeholder.svg'))

@app.template_global()
def csrf():
    return session.setdefault('csrf', secrets.token_hex(16))

@app.template_filter()
def embed(url):
    """Turn a YouTube or Spotify link into a safe player URL."""
    u = urlparse(url or '')
    host = u.netloc.lower().removeprefix('www.').removeprefix('m.').removeprefix('music.')
    vid = ''
    if host == 'youtu.be':
        vid = u.path[1:]
    elif host == 'youtube.com':
        if u.path == '/playlist':
            lst = parse_qs(u.query).get('list', [''])[0]
            return 'https://www.youtube.com/embed/videoseries?list=' + quote(lst)
        vid = parse_qs(u.query).get('v', [''])[0] or u.path.rstrip('/').split('/')[-1]
    elif host == 'open.spotify.com':
        m = re.match(r'/(?:intl-\w+/)?(track|album|playlist)/(\w+)', u.path)
        return f'https://open.spotify.com/embed/{m[1]}/{m[2]}' if m else ''
    return f'https://www.youtube.com/embed/{vid}' if re.fullmatch(r'[\w-]{11}', vid) else ''

@app.before_request
def check_csrf():
    if request.method == 'POST' and not secrets.compare_digest(request.form.get('csrf', ''), session.get('csrf', '-')):
        abort(400)

@app.context_processor
def shared():
    return {'notices': q('SELECT * FROM notes ORDER BY id DESC LIMIT 3'), 'socials': socials()}

def field(name, limit=300):
    return request.form.get(name, '').strip()[:limit]

def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M')

def artists(order='id DESC'):
    return q(f'SELECT * FROM artists WHERE banned=0 ORDER BY {order}')

# ---------- public pages ----------
@app.get('/')
def index():
    return render_template('list.html', page='index', artists=q('SELECT * FROM artists WHERE banned=0 AND home>0 ORDER BY home LIMIT 8'))

@app.get('/artists')
def artists_page():
    return render_template('list.html', page='artists', artists=artists())

@app.get('/library')
def library():
    return render_template('list.html', page='library', artists=artists('name'))

@app.get('/tracks')
def tracks():
    rows = q('SELECT r.*, a.name, a.slug, a.photo FROM releases r JOIN artists a ON a.id=r.artist_id WHERE a.banned=0 AND r.hidden=0 ORDER BY r.released DESC, r.id DESC')
    return render_template('list.html', page='tracks', tracks=rows)

@app.get('/artist/<slug>')
def artist(slug):
    a = one('SELECT * FROM artists WHERE slug=? AND banned=0', slug) or abort(404)
    run('INSERT INTO views VALUES(?,?,1) ON CONFLICT(day,artist_id) DO UPDATE SET n=n+1', now()[:10], a['id'])
    return render_template('artist.html', page='artist', a=a,
        releases=q('SELECT * FROM releases WHERE artist_id=? AND hidden=0 ORDER BY released DESC', a['id']),
        others=q('SELECT * FROM artists WHERE banned=0 AND id!=? ORDER BY RANDOM() LIMIT 5', a['id']))

@app.route('/submit', methods=['GET', 'POST'])
def submit():
    if request.method == 'POST':
        v = [field(x) for x in ('artist', 'title', 'connection', 'contact', 'link')] + [field('notes', 3000)]
        if not all(v[:5]) or not v[4].startswith(('http://', 'https://')):
            flash('Fill in every field and use a full link starting with https://')
        else:
            run('INSERT INTO submissions(artist,title,connection,contact,link,notes,created) VALUES(?,?,?,?,?,?,?)', *v, now())
            flash('Submission sent. The team will review it.')
        return redirect('/submit')
    return render_template('submit.html', page='submit')

@app.route('/contact', methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        v = [field('name'), field('contact'), field('topic'), field('message', 3000)]
        if all(v):
            run('INSERT INTO messages(name,contact,topic,message,created) VALUES(?,?,?,?,?)', *v, now())
            flash('Message sent.')
        return redirect('/contact')
    return render_template('contact.html', page='contact')

@app.get('/settings')
def settings():
    return render_template('settings.html', page='settings')

@app.get('/about')
def about():
    return render_template('about.html', page='contact')

@app.get('/<name>.html')
def old(name):
    name = {'index': '', 'artist-djemira-classic': 'artist/djemira-classic'}.get(name, name)
    return redirect('/' + name, 301)

@app.errorhandler(404)
def missing(_):
    return render_template('404.html', page='contact'), 404

import sys
sys.modules.setdefault('app', sys.modules[__name__])
import admin  # admin routes

if __name__ == '__main__':
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1')
