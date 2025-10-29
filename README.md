# Discord Uber Eats Automation Bot

A Discord bot that signs in to Uber Eats on your behalf, copies items from a group order, applies promos, and checks out without you touching the app. Orders can be triggered immediately or scheduled ahead of time from Discord.

## Features

- Save, list, and delete favorite Uber Eats orders
- Trigger an order immediately from Discord with `/order_now`
- Schedule orders for later delivery and manage the schedule
- Persist orders and schedules to disk so they survive restarts
- Headless Chromium automation (Playwright) that logs into Uber Eats, clones group orders, and places the order directly on your account

## Project layout

```
.
├── bot.py                # Discord bot entry point and slash commands
├── config.py             # Environment variable loading
├── orders/
│   ├── models.py         # Dataclasses for favorites and scheduled jobs
│   ├── scheduler.py      # APScheduler wrapper for future orders
│   ├── storage.py        # JSON-backed persistence
│   └── uber.py           # Playwright automation that drives Uber Eats checkout
├── requirements.txt      # Python dependencies
└── .env.example          # Example environment configuration
```

## Getting started

1. **Create a Discord application**
   - Visit the [Discord developer portal](https://discord.com/developers/applications) and create a new application.
   - Add a bot user, copy the bot token, and invite it to your server with the `applications.commands` and `bot` scopes.

2. **Clone and install dependencies**

   ```bash
   python -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   playwright install chromium
   ```

3. **Configure environment variables**

   Copy `.env.example` to `.env` and fill in the values:

   - `DISCORD_TOKEN`: your bot token from the developer portal.
   - `UBER_EMAIL` / `UBER_PASSWORD`: credentials for the Uber Eats account that should place the orders.
   - `UBER_TOTP_SECRET`: *(optional)* base32 TOTP secret for accounts protected with 2FA.
   - `UBER_PAYMENT_LABEL`: *(optional)* nickname of the saved payment method that must be selected at checkout.
   - `UBER_STATE_PATH`: file path where authenticated browser state should be cached (defaults to `state/uber_state.json`).
   - `UBER_AUTO_APPLY_PROMOS`: set to `true` to automatically tap any "Apply promo" buttons that appear during checkout.
   - `DEFAULT_DELIVERY_ADDRESS`: fallback address used when a favorite does not provide one.

4. **Run the bot**

   ```bash
   python bot.py
   ```

   The first run will create a `data.json` file that stores your favorites and scheduled jobs. On the first automation, the bot will launch headless Chromium, sign into Uber Eats, and persist the authenticated session to `UBER_STATE_PATH` so subsequent runs skip the login prompts.

## Slash commands

| Command | Description |
|---------|-------------|
| `/add_favorite` | Save a new favorite order (comma-separated list of items, optional group-order link). |
| `/list_favorites` | Display all saved favorites. |
| `/delete_favorite` | Remove a favorite by name. |
| `/order_now` | Trigger a favorite immediately via the built-in automation. |
| `/schedule_order` | Schedule a favorite using local time (format: `YYYY-MM-DD HH:MM`). |
| `/list_scheduled` | List upcoming scheduled orders. |
| `/cancel_scheduled` | Cancel a scheduled order by its ID. |

## How the automation works

- The bot uses [Playwright](https://playwright.dev/python/) to launch headless Chromium.
- On startup it loads the persisted storage state from `UBER_STATE_PATH`. If the session has expired it will:
  1. Open `https://www.ubereats.com/`.
  2. Complete the login flow with `UBER_EMAIL` / `UBER_PASSWORD`.
  3. Submit the latest TOTP code when `UBER_TOTP_SECRET` is present.
  4. Save the refreshed session back to `UBER_STATE_PATH` for the next run.
- When `/order_now` (or a scheduled order) runs:
  1. The bot opens the favorite's group-order share link (if provided) and presses **Copy order**.
  2. Items, modifiers, and delivery address are cloned into the account's cart.
  3. The checkout flow ensures the requested delivery address and payment method are selected.
  4. Optional promo buttons are auto-applied if `UBER_AUTO_APPLY_PROMOS=true`.
  5. The order is submitted and the live tracking URL is posted back into Discord.

> Provide a shareable group-order link when saving a favorite so the bot can pull the exact cart contents. The `items` list acts as a fallback if Uber's UI changes.

## Development tips

- Favorites and schedules are stored in `data.json`. Delete the file if you want a clean slate.
- The automation state lives in `state/uber_state.json` by default—remove it to force a re-login.
- If you update slash commands, Discord can take a minute to propagate the changes across guilds.
- When testing scheduling, use times a few minutes in the future to give the bot time to register the job.
- Run `playwright install chromium` after setting up the virtualenv to make sure the browser binary is available.

## License

This project is provided as-is without warranty. Use it responsibly and respect Uber's and Discord's terms of service.
