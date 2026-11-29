# Family app

Private to-do lists, shopping lists and recipes for two people.

## First start

The app has no default accounts. On the first start it writes a one-time setup
token to its **Log** tab:

```
No accounts yet. Open the app and go to setup with this one-time token: ...
```

Open the web UI (`http://<home-assistant-host>:8470/`), enter the token, and
create both accounts (passwords of at least 10 characters). Setup then closes
for good. Until setup is done, a new token is made on every restart.

Passwords are stored only as scrypt hashes in the app's database. They are never
put in the app options.

## Options

| Option | Default | What it does |
|---|---|---|
| `log_level` | `info` | `debug`, `info`, `warning` or `error`. |
| `secure_cookies` | `false` | Turn on only when the app is served over HTTPS, e.g. behind a reverse proxy. |
| `root_path` | empty | Only if a reverse proxy serves the app under a sub-path such as `/family`. |

## Network and remote access

The app listens on port **8470** (change the host port under the app's Network
settings). It does not use Home Assistant ingress and has its own login.

For remote access use Tailscale and allow only this port. All links are relative,
so the app also works behind a reverse proxy, including under a sub-path. If you
add HTTPS in front, turn on `secure_cookies`.

## Backups

Everything lives in the app's `/data` folder:

- `family_app.db`: the SQLite database (accounts and, later, lists and recipes)
- `secret_key`: signs login cookies (made on first start)
- `options.json`: written by Home Assistant from the options above

Home Assistant backups include `/data` when the backup includes this app (full
backups always do). The app uses **cold** backups: Home Assistant stops it for
the few seconds the backup takes, so the database is never copied mid-write.

To restore, restore the backup (or just this app from it) in Settings → System →
Backups. To get a copy of the database by hand, stop the app and copy
`family_app.db` from the app's data folder with the Samba or SSH app.

If `secret_key` is lost, everyone is simply logged out. If `family_app.db` is
lost without a backup, the data is gone and setup starts again.

## Forgotten password

Not built yet. For now: stop the app, delete `family_app.db` (after taking a
backup) and run setup again. This loses all data.
