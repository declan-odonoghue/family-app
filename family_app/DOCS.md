# Family app

Private to-do lists, shopping lists, recipes and a baby log for two people.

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

## Home page

After logging in you land on the home page: one tile per part of the app, each
with a short summary (what is due this month, how many items are on the shopping
list, what's for dinner tonight). Tap a tile to open that part of the app; the
**Family app** name in the top-left always brings you back here.

## Light and dark mode

The button at the top right switches between **Auto** (follow the device),
**Dark** and **Light**. The choice is remembered on each device separately, so
you can, for example, keep the Home Assistant view dark while your phone
follows its own setting.

## Tasks

**Tasks** holds everything you want to keep track of. Each task has a schedule:

| Schedule | Example | When it comes up |
|---|---|---|
| In set months | Fertilise lawn in Mar, May, Sep | Once in each chosen month, any day that month |
| On set dates every year | Service boiler on 15 Oct | Every year on that date |
| Every few days, weeks or months | Clean bathrooms every month | That long after it was last done (or skipped). Tick "Keep a fixed rhythm" to stay on the calendar instead |
| Just once | Fix the gate | Once, with an optional due date |

**To-do** (the monthly view) shows everything due this month, plus anything overdue,
with repeating tasks and "just once" tasks in separate lists. Each item is one row:
tap its title to see the schedule, area and notes (and a link to edit the task).
The tile is tinted by owner, one colour each, plain for "either of you"; change
the owner with the drop-down (empty = either of you). The buttons are:

| Button | Does |
|---|---|
| ▶ | Start (in progress) |
| ✓ | Done |
| ⏭ | Skip (not needed this time) |
| Bin | Delete the task (asks first) |
| ↶ | Undo a done or skipped one |

Picking up an "either of us" item makes you its owner. New tasks are "just once"
unless you pick another schedule.

Good to know:

- Each task has at most one open item. Items for a month appear on the 1st.
- If a month or date task is still open when its next one comes round, the old one
  is closed as missed. "Every …" tasks never get missed: they stay overdue until
  done or skipped.
- Changing a task's schedule only changes the future. History is kept.
- Archiving a task stops it coming up but keeps its history. Delete (the bin on
  To-do, or from the archive) removes it and its history for good.

## Shopping list

**Shopping** is one list you share. Type an item and press Enter; earlier items
are suggested as you type. Open "Amount / category" to add a note such as
"2 kg" or pick a category. Otherwise the app uses the category the item had last
time, or "Other".

- Items are grouped by category in supermarket order (Fruit & veg, Bakery, Meat &
  fish, Dairy, Cupboard, Frozen, Drinks, Household, Other).
- Adding something already on the list doesn't add it twice; a new note is added
  to the existing one.
- Tap an item to put it in the basket; tap it again to put it back. **Clear
  basket** removes everything in the basket.
- Use ⋯ on an item to change its note or category (remembered for next time) or
  to remove it.
- The page refreshes itself every few seconds while it is open, so you see each
  other's changes.

## Meal planner and recipes

**Meals** shows one week, Monday to Sunday, with one dinner per day. Type a
dish and press Enter (or Save); dishes you have planned before are suggested as
you type. ✕ clears a day. Use ‹ and › to move between weeks, and **Copy last
week into the empty days** to start from last week's plan.

Every dinner is a recipe from the catalog. Typing a dish that isn't there yet
adds it automatically.

**Recipes** opens on a grid of categories, each with how many recipes it has:

| Tile | Shows |
|---|---|
| All recipes | Everything |
| Favourites | Recipes you starred (tap ☆ next to a recipe) |
| Quick | Recipes ticked "Quick (under 30 min)" |
| Not made lately | Nothing planned in the last 2 months and nothing coming up |
| Most made | Planned 3 times or more, most planned first |
| Diet | Vegan, Vegetarian, Fish, Meat. Vegan recipes also count as vegetarian |
| Meal | Breakfast, Lunch, Dinner, Snack, Dessert & baking |
| Cuisine | One tile per cuisine you have typed (Italian, Greek, Irish …) |

Tiles without recipes are hidden. Tap a tile to list its recipes; under the
title, the **+** chips narrow the list further (for example Vegetarian + Quick)
and × removes a part again. Each recipe shows its categories and how often and
when it was planned. Use ⋯ to rename it (planned days follow the new name), set
its diet, meals, cuisine and Quick, or delete it (it is also removed from every
day it was planned on). A recipe you add opens with ⋯ already open.

Ingredients and steps come later.

## Baby log

The **Baby log** tile opens the log for one day. The first time, it asks you to add your
baby: a name and date of birth. The baby's age is shown next to their name (and
under **Babies**, where you can add more babies, fix a name or date of birth with
⋯, or remove a baby with everything logged for them). With more than one baby,
switch between them at the top.

To log something, tap the icon for what happened, pick a time (in steps of 15
minutes; it starts at the current time), fill in the details and press **Add**:

| Icon | Entry | Details |
|---|---|---|
| Bottle | Milk | Formula (the default) or breast milk; ml is optional |
| Spoon | Food | What the baby ate, e.g. "Banana"; grams are optional. Earlier foods are suggested |
| Sleeping face | Sleep | Starts a sleep. Set "Woke at" to log a sleep that is already over |
| Awake face | Woke up | Ends the sleep that is still going, at the time you pick |
| Diaper | Diaper | Wet, dirty, or both |

A sleep is one entry showing when it started and ended and how long it was, for
example "13:00–14:30 · 1h 30m", or "still asleep" until it is ended. A night's
sleep shows on the evening it started and on the next morning.

The row of icons above shows the day so far: feeds and ml, food and grams,
total sleep, and diapers. **Daycare** marks the day as a daycare day; tap it
again to undo. Use ‹ and › to look at other days.

Tap ⋯ on an entry to change its time, what happened or its details (**Save**),
or to remove it. It also shows who logged it.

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
so the app also works behind a reverse proxy, including under a sub-path. Turn on
`secure_cookies` only if *every* way you open the app uses HTTPS; with it on,
logging in over plain `http://` stops working.

### HTTPS address on your tailnet (recommended for phones)

Browsers force HTTPS for `*.ts.net` names, so `http://<name>.ts.net:8470` fails
with "connection reset". Give the app its own HTTPS address with the Tailscale
app's `services` option instead:

1. Tailscale admin console: under **DNS**, enable HTTPS certificates; under
   **Access controls → Definitions → Tags**, create `tag:homeassistant`; under
   **Network → Services**, define a service `family` on `tcp:443`.
2. Home Assistant → Tailscale app → Configuration → Edit in YAML, add (keeping
   the existing options):

   ```yaml
   advertise_tags:
     - tag:homeassistant
   services:
     - name: svc:family
       target: http://127.0.0.1:8470
       protocol: https
       port: 443
   ```

   Save and restart the Tailscale app.
3. Tailscale admin console → **Network → Services → family**: approve the Home
   Assistant machine as host.

The app is then at `https://family.<your-tailnet>.ts.net` on every device that
is on your tailnet.

### Add it to your phone's home screen

Open the app's address in the phone's browser and use **Add to Home screen**
(Chrome: ⋮ → "Add to Home screen" or "Install app"; Safari: Share → "Add to
Home Screen"). You get a Family app icon that opens full-screen like an app. On
iPhone the home-screen app keeps its own login, so log in once more there.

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
