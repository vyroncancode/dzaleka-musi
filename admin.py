import json, os, secrets, time
from datetime import date, timedelta
from functools import wraps
from flask import render_template, request, redirect, session, abort, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from app import app, q, one, run, field, now, slugify, embed, title_of, socials, IMG, ADMIN

SOCIALS = ['youtube','instagram','facebook','tiktok','x-twitter','whatsapp','spotify','soundcloud','website']
fails = {}

def pw():
    return one("SELECT v FROM settings WHERE k='password'")['v']

def authed():
    return session.get('admin') == pw()[-16:]

def log(what):
    run('INSERT INTO log(what,at) VALUES(?,?)', what, now())

def guard(path, **kw):
    def wrap(fn):
        @wraps(fn)
        def inner(*a, **k):
            if not authed():
                abort(404)
            return fn(*a, **k)
        app.add_url_rule(ADMIN + path, fn.__name__, inner, **kw)
        return inner
    return wrap

def page(name, **k):
    return render_template(f'admin/{name}.html', here=name,
        new_msgs=one('SELECT COUNT(*) c FROM messages WHERE seen=0')['c'],
        new_subs=one("SELECT COUNT(*) c FROM submissions WHERE status='pending'")['c'], **k)

@app.after_request
def private(resp):
    if request.path.startswith(ADMIN):
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        resp.headers['Cache-Control'] = 'no-store'
    return resp

def series(sql):
    got = {r[0]: r[1] for r in q(sql)}
    days = [(date.today() - timedelta(n)).isoformat() for n in range(13, -1, -1)]
    return [(d[5:], got.get(d, 0)) for d in days]

@app.route(ADMIN, methods=['GET', 'POST'])
def admin_home():
    if not authed():
        if request.method == 'POST':
            ip = request.remote_addr
            recent = [t for t in fails.get(ip, []) if time.time() - t < 600]
            if len(recent) >= 5:
                flash('Too many attempts. Wait 10 minutes.')
            elif check_password_hash(pw(), request.form.get('password', '')):
                session['admin'] = pw()[-16:]
            else:
                fails[ip] = recent + [time.time()]
                flash('Wrong password.')
            return redirect(ADMIN)
        return render_template('admin/login.html')
    count = lambda t, w='1': one(f'SELECT COUNT(*) c FROM {t} WHERE {w}')['c']
    return page('dashboard', weak=check_password_hash(pw(), '0000'),
        stats=[('users','Artists',count('artists')), ('ban','Banned',count('artists','banned=1')), ('music','Releases',count('releases')), ('inbox','Requests',count('submissions'))],
        charts=[('Artist page views', series('SELECT day,SUM(n) FROM views GROUP BY day')),
                ('Music requests', series('SELECT substr(created,1,10),COUNT(*) FROM submissions GROUP BY 1')),
                ('Messages', series('SELECT substr(created,1,10),COUNT(*) FROM messages GROUP BY 1'))],
        top=q('SELECT a.name,SUM(v.n) n FROM views v JOIN artists a ON a.id=v.artist_id GROUP BY a.id ORDER BY n DESC LIMIT 5'))

@guard('/requests')
def requests_page():
    return page('requests', subs=q("SELECT * FROM submissions ORDER BY status!='pending', id DESC"))

@guard('/messages')
def messages_page():
    return page('messages', msgs=q('SELECT * FROM messages ORDER BY id DESC'))

@guard('/messages/<int:id>')
def message(id):
    m = one('SELECT * FROM messages WHERE id=?', id) or abort(404)
    run('UPDATE messages SET seen=1 WHERE id=?', id)
    c = m['contact']
    digits = ''.join(x for x in c if x.isdigit())
    reply = 'mailto:' + c if '@' in c[1:] else 'https://wa.me/' + digits if len(digits) > 6 else ''
    return page('message', m=m, reply=reply)

@guard('/artists')
def artists_admin():
    return page('artists', artists=q('SELECT * FROM artists ORDER BY name'))

@guard('/homepage', methods=['GET', 'POST'])
def homepage():
    if request.method == 'POST':
        ids = [int(x) for x in request.form.get('order', '').split(',') if x.isdigit()][:8]
        run('UPDATE artists SET home=0')
        for n, i in enumerate(ids, 1):
            run('UPDATE artists SET home=? WHERE id=?', n, i)
        log('Changed home page artists')
        flash('Home page saved.')
        return redirect(request.path)
    return page('homepage', on=q('SELECT * FROM artists WHERE home>0 AND banned=0 ORDER BY home'), off=q('SELECT * FROM artists WHERE home=0 AND banned=0 ORDER BY name'))

@guard('/notifications')
def notifications():
    return page('notifications', sent=q('SELECT * FROM notes ORDER BY id DESC'))

@guard('/social', methods=['GET', 'POST'])
def social():
    if request.method == 'POST':
        rows = [[p, u.strip()] for p, u in zip(request.form.getlist('p'), request.form.getlist('u')) if p in SOCIALS and u.strip().startswith(('http://','https://'))]
        run("INSERT OR REPLACE INTO settings VALUES('socials',?)", json.dumps(rows))
        log('Updated footer social links')
        flash('Footer icons saved.')
        return redirect(request.path)
    return page('social', rows=socials(), options=SOCIALS)

@guard('/activity')
def activity():
    return page('activity', items=q('SELECT * FROM log ORDER BY id DESC LIMIT 100'))

@guard('/settings')
def admin_settings():
    return page('settings')

@guard('/title')
def title():
    return jsonify(title=title_of(request.args.get('url', '')))

@guard('/<action>/<int:id>', methods=['POST'])
def act(action, id):
    if action == 'approve':
        s = one("SELECT * FROM submissions WHERE id=? AND status!='approved'", id)
        if s:
            a = one('SELECT id FROM artists WHERE lower(name)=lower(?)', s['artist'])
            if not a:
                slug = slugify(s['artist'])
                run('INSERT INTO artists(name,slug,bio) VALUES(?,?,?)', s['artist'], slug, s['notes'])
                a = one('SELECT id FROM artists WHERE slug=?', slug)
            run('INSERT INTO releases(artist_id,title,url,released) VALUES(?,?,?,?)', a['id'], s['title'] or title_of(s['link']), s['link'], now()[:10])
            run("UPDATE submissions SET status='approved', artist_id=? WHERE id=?", a['id'], id)
    elif action == 'reject':
        run("UPDATE submissions SET status='rejected' WHERE id=? AND status='pending'", id)
    elif action in ('ban', 'verify'):
        col = 'banned' if action == 'ban' else 'verified'
        run(f'UPDATE artists SET {col}=1-{col} WHERE id=?', id)
    elif action == 'hide':
        run('UPDATE releases SET hidden=1-hidden WHERE id=?', id)
    elif action == 'remove-artist':
        run('DELETE FROM releases WHERE artist_id=?', id)
        run('DELETE FROM views WHERE artist_id=?', id)
        run('DELETE FROM artists WHERE id=?', id)
    elif action in ('submissions', 'messages', 'notes', 'releases'):
        run(f'DELETE FROM {action} WHERE id=?', id)
    elif action == 'notify' and field('body'):
        run('INSERT INTO notes(body,created) VALUES(?,?)', field('body', 500), now())
    elif action == 'logout':
        session.pop('admin', None)
    elif action == 'password':
        new = request.form.get('new', '')
        if check_password_hash(pw(), request.form.get('old', '')) and len(new) >= 6 and new == request.form.get('again'):
            run("UPDATE settings SET v=? WHERE k='password'", generate_password_hash(new))
            session['admin'] = pw()[-16:]
            flash('Password changed.')
        else:
            flash('Not changed. Check the old password; the new one needs 6+ characters, typed twice.')
    else:
        abort(404)
    log(f'{action} #{id}')
    if action == 'remove-artist':
        return redirect(ADMIN + '/artists')
    if action == 'messages':
        return redirect(ADMIN + '/messages')
    return redirect(request.referrer or ADMIN)

@guard('/artist/<int:id>', methods=['GET', 'POST'])
def edit(id):
    if id == 0 and request.method == 'POST' and field('name'):
        slug = slugify(field('name'))
        run('INSERT INTO artists(name,slug) VALUES(?,?)', field('name'), slug)
        log('Added artist ' + field('name'))
        return redirect(f"{ADMIN}/artist/{one('SELECT id FROM artists WHERE slug=?', slug)['id']}")
    a = one('SELECT * FROM artists WHERE id=?', id) or abort(404)
    if request.method == 'POST':
        form = request.form.get('form')
        if form == 'release':
            url = field('url', 500)
            if embed(url):
                v = (field('title') or title_of(url) or 'Untitled', url, field('released'))
                if request.form.get('rid'):
                    run('UPDATE releases SET title=?,url=?,released=? WHERE id=? AND artist_id=?', *v, request.form['rid'], id)
                else:
                    run('INSERT INTO releases(title,url,released,artist_id) VALUES(?,?,?,?)', *v, id)
                flash('Release saved.')
            else:
                flash('Use a YouTube or Spotify link.')
        elif form == 'photo':
            f = request.files.get('photo')
            head = f.stream.read(12) if f else b''
            ext = 'png' if head.startswith(b'\x89PNG') else 'jpg' if head.startswith(b'\xff\xd8') else 'webp' if head[8:] == b'WEBP' else ''
            if ext:
                f.stream.seek(0)
                name = f'artist-{id}-{secrets.token_hex(4)}.{ext}'
                f.save(os.path.join(IMG, name))
                run('UPDATE artists SET photo=? WHERE id=?', name, id)
                flash('Photo saved.')
            else:
                flash('Photo must be PNG, JPG or WEBP.')
        else:
            cols = [c for c in ('name','bio','genre','location','realname','phone','email','private_notes', *SOCIALS) if c in request.form and c not in ('x-twitter','whatsapp')]
            vals = [field(c, 3000) for c in cols]
            vals = [v if c not in SOCIALS or v.startswith(('http://','https://')) else '' for c, v in zip(cols, vals)]
            vals = [a['name'] if c == 'name' and not v else v for c, v in zip(cols, vals)]
            if cols:
                run(f"UPDATE artists SET {','.join(c + '=?' for c in cols)} WHERE id=?", *vals, id)
                flash('Saved.')
        log('Edited ' + a['name'])
        return redirect(request.path)
    return page('artist', a=a, releases=q('SELECT * FROM releases WHERE artist_id=? ORDER BY released DESC', id),
        subs=q('SELECT * FROM submissions WHERE artist_id=? OR lower(artist)=lower(?) ORDER BY id DESC', id, a['name']),
        views=one('SELECT COALESCE(SUM(n),0) n FROM views WHERE artist_id=?', id)['n'])
