# Changelog

## 0.9.0

- Baby log: new "Last 24 h" page, opened from the button next to Babies. It
  shows the 24 hours up to now, with totals for those 24 hours at the top.
  - Chart: one lane each for sleep, milk and food (plus diapers, temperature
    and vomiting, but only when something was logged), sleeps as bars and the
    rest as dots, hour marks every 3 hours and midnight labelled with the day.
    Every entry is listed below it, newest first.
  - Timeline: switch to it for a vertical timeline only, newest at the top,
    with sleeps as bars along the time line. The page remembers which of the
    two you used last on each phone.
  - Tap an entry's time to open that day's log.
- Log a temperature (°C, for example 37.8 or 37,8) and vomiting (S, M or L)
  with the two new buttons. The day's highest temperature and the number of
  vomits show at the top of the day, only when there are any. Diapers there
  now also only show once one is logged.
- New "Milk" page: total ml of milk per day as a bar chart for the last 7, 14
  or 30 days, with the average over the finished days and a table of the
  numbers. Feeds without an amount are counted but add no ml.

## 0.8.0

- Recipes opens on a grid of categories: All recipes, Favourites, Quick, Not
  made lately, Most made, then Diet (vegan, vegetarian, fish, meat), Meal
  (breakfast, lunch, dinner, snack, dessert & baking) and one tile per cuisine.
  Each tile shows how many recipes it has; empty ones are hidden.
- Tap a tile to list its recipes, then narrow it down with the + chips (for
  example Vegetarian and Quick).
- Give a recipe its categories with ⋯ (diet, meals, cuisine, quick), and star
  favourites with ☆. A new recipe opens with ⋯ ready to fill in.

## 0.7.0

- To-do is much more compact: each item is one row with its title and due date;
  tap the title to see the schedule, area and notes. Start, Done, Skip and Undo
  are icon buttons, and a new bin button deletes the task (it asks first).
- To-do and the Tasks page list repeating tasks and "just once" tasks
  separately.
- Tiles are tinted by owner, one colour for each of you; "either of us" tiles
  stay plain and the owner drop-down is simply empty for them.
- The month and year at the top of To-do are smaller, so the heading and its
  buttons fit on one row.
- New tasks are "Just once" unless you pick another schedule.

## 0.6.0

- Baby log: a sleep is now one entry with its start, end and length
  ("13:00–14:30 · 1h 30m"). The sleeping-face button starts a sleep (or logs a
  finished one, with "Woke at"); the awake-face button ends the open sleep. A
  night's sleep shows on both days. Existing "fell asleep" / "woke up" pairs are
  merged into one entry when you update; a "woke up" with no sleep right before
  it is removed.
- Baby log: entries can be edited. Tap ⋯ on an entry to change its time, what
  happened or its details, or to remove it (who logged it is shown there too).
- Baby log is much more compact on a phone: the name and age fit on one line,
  the daycare switch sits next to the day, and the summary and the entry types
  use icons (bottle, spoon, sleeping face, awake face, diaper). Adding an entry
  takes two rows: type and time, then details and **Add**. Each entry in the
  day's list is one line with its icon.
- The menu row under the header is gone; every part of the app is reached from
  the home page tiles, and **Family app** at the top left goes home. The Tasks
  page has a **To-do** button back to the monthly view.

## 0.5.0

- Baby log: add your babies with their date of birth; their age (days, weeks,
  months, then years) is shown everywhere. For each day, log on a 15-minute
  grid: milk (formula by default, or breast milk, with optional ml), food (what
  and optionally how many grams), fell asleep, woke up, and diaper changes
  (wet, dirty or both). Mark whether the baby was at daycare that day.
- The day view sums up feeds, ml, grams, diapers and total sleep. Each wake-up
  shows how long the baby slept, also for a night's sleep across midnight, and
  "Asleep since …" shows while a sleep has no wake-up yet.
- Home page: a Baby log tile ("Mia, 4 months 12 days · 3 feeds today").
  Menu: Baby.

## 0.4.0

- Meal planner: one dinner per day, Monday to Sunday, with week navigation and
  "Copy last week into the empty days". Dinners come from the recipe catalog;
  typing a new dish name adds it to the catalog.
- Recipes: a catalog of dishes (name only for now) with add, rename and delete,
  showing how often and when each was planned.
- Home page: the Meal planner and Recipes tiles are live ("Tonight: …").
- Menu: To-do, Shopping, Meals, Recipes. "All tasks" is now a button on the
  To-do page.
- Fix: on Android, Back needed one press for every tap on the shopping list or
  to-do page before the app would close. In-place updates no longer add browser
  history entries.

## 0.3.1

- Home-screen app: a web app manifest and app icons (a house with a heart), so
  "Add to Home screen" on a phone gives a proper Family app icon that opens
  full-screen. The browser tab shows the icon too.
- Docs: how to give the app an HTTPS address on your tailnet (Tailscale
  Services) and add it to a phone's home screen.

## 0.3.0

- Home page with a tile per part of the app (To-do, Shopping list, and "coming
  soon" tiles for Meal planner and Recipes), each with a short summary such as
  "3 to do this month · 1 overdue". The monthly to-do view moved to its own page.
- Light / dark mode switch in the header (Auto → Dark → Light). Auto follows the
  device; the choice is remembered per device.
- Shopping list: one shared list grouped by category in supermarket order. Quick
  add with suggestions from earlier items, optional amount or note, no
  duplicates. Tick items into the basket while shopping; "Clear basket" removes
  them. The app remembers each item's category for next time.
- The list refreshes itself every few seconds, so you see each other's changes
  (paused while you are typing or editing an item).

## 0.2.1

- Fix: after an update, browsers could keep showing the old styling. Stylesheet
  and script links now include a content fingerprint, so a new version is always
  fetched.

## 0.2.0

- Recurring tasks: in set months (e.g. lawn in Mar, May, Sep), on set dates every
  year, every N days/weeks/months (counted from when it was last done, or on a
  fixed rhythm), or just once.
- "This month" page: everything due this month plus overdue items, with owner
  (either of us, or one person), Start / Done / Skip / Undo, and a filter for
  everyone / mine / the other person's.
- Tasks page: add, edit, archive, restore and delete tasks; shows when each was
  last done and by whom.

## 0.1.0

- Walking skeleton: first-run setup for two accounts, login, logout and a
  placeholder home page. No features yet.
