# Dzaleka Music (Flask)

## Run it
Needs Python 3.9 or newer. Unzip, open a terminal in the `dzaleka-music` folder.

Linux / macOS:

    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    python app.py

Windows (PowerShell):

    py -m venv venv
    venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    python app.py

Open http://127.0.0.1:5000

## Folders (already in the zip)
To recreate them by hand: `mkdir -p templates/admin static/css static/image instance`

    app.py             routes, database, admin
    templates/         pages (templates/admin = admin pages)
    static/css/        styles
    static/image/      logo and artist photos
    instance/          database and secret key (made on first run; never share or commit)

## Artist photos
Copy djemira.png, cecile.png, atolo.png, jay.png, val.png, job.png, Tresor.png and fil.png into
`static/image/` (names are case-sensitive), or upload them in the admin center.

## Admin center
Local: http://127.0.0.1:5000/admin/admin-center
Live: https://music.dzaleka.com/admin/admin-center
Default password: 0000. Change it under Settings before going live.

## Going live (Linux server)
    pip install -r requirements.txt
    gunicorn -w 1 -b 127.0.0.1:8000 app:app
Point Nginx (or your host) for music.dzaleka.com to port 8000 and turn on HTTPS.
When HTTPS works, add `SESSION_COOKIE_SECURE=True` to app.config in app.py.
Back up `instance/` and `static/image/`.

## Planned for V3.0
Accounts and sign-in for artists and listeners.

## Updating from the first version
Keep your old `instance/` folder and `static/image/` photos: copy them into this folder. The database upgrades itself on first start.
Automatic video titles and thumbnails need an internet connection.
