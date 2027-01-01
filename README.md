# Clivoy

Clivoy lets small businesses send proposals, invoices, appointments and invitations from their own email accounts.
There are three ways to run it. All of them use the same code, and none of them has made-up customers.

| | What it is | Accounts | Sends email |
|---|---|---|---|
| 1. Website on Vercel | The public pages: home, prices, contact and policies | Not open | Never |
| 2. Test copy on your computer | The whole app | Yes | Only to a test inbox that nobody else sees |
| 3. Your server | The live app, with the public pages too | Yes | Yes |

## 1. Website on Vercel

**Vercel:** choose **Add New**, then **Project**, and import this repository. Set **Root Directory** to `frontend` and press **Deploy**.

Vercel cannot run the app, because it needs a database and a program that sends emails all day. So **Sign in**, **Apply** and every client link
say that accounts are not open yet.

**When your server runs (part 3),** open the project on Vercel, then **Settings**, then **Environment Variables**. Add `APP_URL` with your
address, such as `https://clivoy.com`, and press **Redeploy**. The Vercel address then sends every visitor to your server. You do not need Vercel after that.

The prices here come from `frontend/plans.json`. It must be the same as `backend/settings/plans.json`, and a test checks that.

## 2. Test copy on your computer

Install [Docker Desktop](https://www.docker.com/products/docker-desktop/), download this repository, open a terminal in its folder and run:

```
docker compose -f compose.try.yml up --build
```

The first start takes some minutes. Then, in a second terminal:

```
docker compose -f compose.try.yml exec api python -m app.cli create-admin admin@example.com
```

- The app: <http://localhost:3000>. The admin panel: <http://localhost:3000/admin/login>.
- The test inbox: <http://localhost:8025>. Every email lands here, whatever address you type.

Try this:

1. Open the test inbox, use the link to set the admin password, and sign in. You need an authenticator app on your phone for the second step.
2. Create a customer. Use any address, such as `owner@example.com`. The password link is in the test inbox.
3. Sign in as the customer in another browser. Under **Accounts**, connect an account, press **Use the test mail server**, and save.
4. Send a proposal and accept it as the client, send an invoice, open your booking link, and make an invitation. Look at each email in the test inbox.

Stop it with Ctrl+C. To erase the test data: `docker compose -f compose.try.yml down -v`.

## 3. Your server

This is for a VPS with **Ubuntu 24.04**, full root access and 2 GB of free memory or more. Shared hosting with cPanel cannot run it.

**Other websites can run on the same server, with the same IP address.** Each domain points to that address, and the web server in front
(Nginx or Apache) looks at the domain and picks the right site. Clivoy stays in its own folder, containers and database, and uses its own port
inside the server. The set-up does not change your other sites. Make a snapshot or backup of the server before you start, to be safe.

**Have these ready:**

- Your server's IP address and root password. They are in the email from your server company.
- Your domain.
- An email account for Clivoy's own messages, such as password links, and its server name. Gmail is `smtp.gmail.com`, with an
  [app password](https://myaccount.google.com/apppasswords). Namecheap Private Email is `mail.privateemail.com`.
- You can add these later: the check inbox (see below), and two free [Cloudflare Turnstile](https://dash.cloudflare.com) keys.
  Until the keys are there, public booking pages stay closed.

**Step 1. Point the domain to the server.** Where you manage the domain, open its DNS settings. Add an **A record**: host `@`, value your
server's IP address. Delete other A records or redirects for `@`, but leave the MX and TXT records, because your email needs them.

**Step 2. Sign in to the server.** Open Terminal on a Mac, or PowerShell on Windows. Use your own IP address, then type the password. Nothing shows while you type it.

```
ssh root@203.0.113.10
```

**Step 3. Install Clivoy.** Copy and paste these lines one at a time. The last one asks you some questions, then works for about 10 minutes.

```
apt-get update && apt-get install -y git
git clone https://github.com/KaraDoom/Dakflow.git /opt/clivoy
cd /opt/clivoy
bash setup.sh
```

It checks that email can leave the server, installs Docker, makes all the secret keys, starts Clivoy, and sends you a test email.
If it says that port 465 or 587 is **BLOCKED**, ask your server company to open outgoing ports 465 and 587.
If something goes wrong, run `bash setup.sh` again. It keeps your settings and your data.

**Step 4. Add the domain to your web server.** If other websites run here, or will run here, the script ends with about five lines to copy and
paste. They add one new file for Clivoy to Nginx or Apache, and get a free HTTPS certificate. Wait until the domain points to the server first.
If Clivoy is the only website, skip this step, because it does this itself.

**Step 5. Open the link in the email** within 48 hours, set your password, and turn on two-step verification with an authenticator app on your phone.

**To change a setting later:** `cd /opt/clivoy`, then `nano .env`, save, and run `docker compose up -d`. Each line is explained in the file.

**Copy `ENCRYPTION_KEYS` from `.env` to a safe place outside the server.** Without it, nobody can read your customers' saved email passwords again.

**Another web server than Nginx or Apache:** send your Clivoy domain to `http://127.0.0.1:3000`, or the port in `WEB_PORT` in `.env`. It must
replace the `X-Forwarded-For` header with the visitor's address, or visitors can avoid the rate limits.

### The check inbox

Clivoy sends one email from each connected address to this inbox, and reads there whether SPF, DKIM and DMARC passed.
**Without it, every customer stays at 10 emails a day**, except those with a fixed number that you set on the customer's page. The admin home page warns you while it is missing.

1. Create a new Gmail address. Turn on two-step verification, then create an [app password](https://myaccount.google.com/apppasswords).
2. In the admin panel, open **Set-up**, fill in **Check inbox** and press **Save and test**.

Or set `CHECK_INBOX_EMAIL` and `CHECK_INBOX_PASSWORD` in `.env` and run `docker compose up -d`.

The test copy on your computer skips these checks, because its test mail server cannot do them.

### Set-up in the admin panel

**Set-up** holds Clivoy's own email, the two Cloudflare Turnstile keys that open online booking, and the check inbox. Each part is tested before it
is saved, works at once, and is stored encrypted. What you save there wins over `.env`. **Use the .env file again** goes back.

### Google, Outlook and Zoom

Customers can connect their own calendar or Zoom account under **Booking settings**, **Calendar and video**. Each service shows there once you save its
two keys under **Set-up**, which also shows the redirect URL to enter. Everything else works without them.

| | Where you make the keys | Permissions to add | Before everybody can use it |
|---|---|---|---|
| Google | [Google Cloud](https://console.cloud.google.com/auth/clients), a client of the type Web application, with the Google Calendar API switched on | `calendar.events.owned`, `calendar.freebusy` | Google checks the app. Until then at most 100 people can connect, with a warning |
| Outlook | [Microsoft Entra](https://entra.microsoft.com), a registration for work, school and personal accounts | Microsoft Graph, delegated: `Calendars.ReadWrite`, `offline_access`, `openid`, `email` | Many companies ask for a verified publisher, or for a yes from their own IT administrator |
| Zoom | [Zoom App Marketplace](https://marketplace.zoom.us/user/build), a General app that is user-managed | `meeting:write:meeting`, `meeting:update:meeting`, `meeting:delete:meeting`, `user:read:user` | Zoom approves the app. Until then only people in your own Zoom account can connect |

- Clivoy reads only when a calendar is busy. It changes only events and meetings that it made itself.
- A confirmation waits up to 3 minutes for its new video link. If the other side is down, the email leaves without it and the link follows.
- If a customer's connection ends, Clivoy emails them once. Bookings go on.
- The keys of customers are stored encrypted with `ENCRYPTION_KEYS`.

### What the super admin can do for a customer

On the customer's page:

- See each email account: server, port, security, username, state, limits and errors. Passwords are never shown.
- Turn proposals, invoices, appointments and invitations on or off. Off means that the customer cannot create, change or send them. Records, pages that clients already have, and emails that already wait stay as they are. The booking page closes when appointments are off.
- **Open their account** to work in it as the customer does: change or test the email account, switch on booking, or send an invoice. It ends after 2 hours, or with **Back to admin**. Each opening is in the activity log.

**Write email** sends one email from Clivoy's own address. It is not counted in any customer's plan. It can also go to all active customers at once:

- **A notice about the service** goes to everyone. **News or an offer** leaves out the customers who stopped your news, and has a link to stop it.
- Each customer gets their own email, about 6 a minute. If your mail server refuses to go on, for example because of its hourly limit, the rest waits until you press **Continue**.
- An email with an unclear result is never sent again, so nobody gets it twice.

**Prices** changes the plan prices, the emails in each plan, extra emails, the set-up price and the yearly discount. They show on the site at once. Plans that are already paid stay as they are.

### Looking after it

| Job | Command |
|---|---|
| Update | `git pull && docker compose up -d --build` (make a backup first) |
| Back up | `docker compose exec -T db pg_dump -U clivoy_owner -Fc clivoy > clivoy-$(date +%F).dump` |
| Restore on a new server | `docker compose up -d --wait db`, then `docker compose exec -T db pg_restore -U clivoy_owner -d clivoy --clean --if-exists < FILE`, then `docker compose up -d` |
| See errors | `docker compose logs --tail 200 api worker` |
| Lost your authenticator phone | `docker compose exec api python -m app.cli reset-two-step` |

Make a backup every day and keep it on another machine. `docker compose down -v` **deletes all data**, so never use `-v` on the server.

### Before the first paying customer

- Fill in `frontend/company.json`. See below.
- Read the terms, privacy and refund pages. Ask a lawyer to check them, because the law differs by country.
- The privacy policy says that people can ask you to delete their details. For one of your own customers, open the customer in the admin panel and press **Delete customer**. Only the name and the payments stay. Backups keep the old data until you delete them too.
- Send yourself one real invoice through a real email account, and open it in Gmail.
- Prices are in US dollars. Change them in the admin panel under **Prices**. The first prices and all limits are in `backend/settings/plans.json`, with a copy in `frontend/plans.json`. To change those, edit both files and run the update command again. A website without the app (part 1) always shows the prices in the file.

### Your company details

Your company name, email, phone and address are in one file: `frontend/company.json`. The contact page, the policies and the footer read them from there.

You can also change them in the admin panel, under **Company details**. That shows on the live site at once, with no update command.
What you save there wins over the file. To follow the file again, press **Use the file again** there.

| Line | What to write |
|---|---|
| `legal_name` | The registered name of the business, or your own name if it is not registered |
| `email`, `phone` | How customers reach you. Write the phone number with its country code |
| `address` | The postal address. Use `\n` for a new line |
| `law`, `courts` | The country or state whose law applies, and the city of the courts |
| `refund_days` | How many days after a payment a customer can ask for a refund |
| `deletion_days` | How many days you take to delete details after someone asks |
| `policies_updated` | The day you last changed a policy, as year-month-day |

An empty line is left out of the pages. These details are public, so never put a password or a private number here.
After a change in the file, run the update command again, or push to GitHub if the site is on Vercel.

## Good to know

- **Proposals** can be written in Clivoy or uploaded as a PDF (up to 3 MB and 30 pages). A file with a password, scripts or attached files is refused.
- A proposal is open until the end of its expiry day, in the time zone of the business.
- Each business has one time zone. It chooses it with its first password and can change it in Settings. Invitations and sent proposals keep the zone they were made in. Daily limits, plan months, the admin panel and the GST tax year use India time.
- What was sent never changes. A change makes a new version, and the old link closes when the new version is sent.
- Accepting makes one draft invoice. It is never sent by itself. For an uploaded PDF, the business must tick that it checked the tax first.
- Typing a name and ticking a box is a simple acceptance, not a certified electronic signature.
- The update that adds proposals changes the database (`0005`). Going back needs a backup, so make one before you update.
- **Tax is off until someone enters a rate.** An invoice without a tax rate looks and is numbered as before.
- **Plain tax** is what every business starts with: any name, such as VAT or Sales tax, and any rate.
- **Indian GST** is used only when it is chosen: as the usual tax in Settings, on one invoice, or by CGST, SGST or IGST columns in a CSV.
  It needs a GSTIN and rupees. GST invoices are called "Tax Invoice" and have their own numbers, such as `GST/26-27/0001`.
- The GSTIN check finds typing mistakes. It cannot tell if a GSTIN is active.
- GST rates are in `backend/settings/plans.json` under `gst_rates`. Ask an accountant to check them.
- Not included: government e-invoicing (IRN), credit notes, bills of supply, exports, and currencies without exactly two decimals, such as the yen.
- Each business has one currency, set in Settings. The UPI button and code appear on rupee invoices only.
- Customers choose their email provider or sending service, or enter any other server by hand (SMTP, port 465, 587 or 2525). Gmail needs an app password. Microsoft 365 is not promised.
- "Accepted by server" does not mean delivered. If a result is unclear, Clivoy asks the customer and does not send again.
- An address sends one email every 5 to 20 seconds, so 50 emails take about 10 minutes. Appointment reminders go first, then other appointment emails. Bulk emails go last.
- **Bulk sending** sends one email to up to 500 people at a time. Each person gets their own email with a link to stop more of them, and it counts in the plan and the daily limit. You can turn it off for a customer in the admin panel.
- An address can send 10 emails a day until its SPF, DKIM and DMARC checks pass. **Email accounts** shows the customer what to add.
- After that it starts at 50 a day and grows to 500 while few emails bounce. It grows only if the bounce inbox is connected. Free addresses, such as gmail.com, stop at 100.
- You can set a fixed number for a customer in the admin panel. It then counts for every address, also before the checks pass. Leave it empty for automatic. These numbers are in `backend/settings/plans.json`.
- An appointment holds one email for each reminder and each person when it is booked, so reminders go out even after the limit is reached.
- **Meeting types** are by phone, by video, at the business or at the client. For video, the business pastes its own link, or a connected account makes a new Google Meet, Teams or Zoom link for each meeting. Clivoy does not hold video calls itself.
- A booking page is at `/book/name` and a meeting type at `/book/name/type`. Older `/b/` links still work. Pages are hidden from search engines. Changing the name stops the links with the old name.
- Only `/embed/` pages can be shown inside other websites. The button code that customers copy loads `/embed.js` from your address, so keep `PUBLIC_URL` right.
- Emails to a business about bookings come from Clivoy's own email and do not count in its plan. They never hold what the visitor wrote.
- Event reminders are queued when they are due. If one cannot go out, for example because no emails are left, it is not tried again and the host sees why.
- The update that adds meeting types changes the database (`0013`), and so does the one that adds Google, Outlook and Zoom (`0014`). Going back needs a backup, so make one before you update.
- Extra emails cannot be used while a plan has ended. They come back when the plan is renewed.
- One row in an invoice CSV makes one invoice. Several items on one invoice need the form.

## For developers

The home page is `frontend/app/(site)/page.tsx`. Its scrolling film is `frontend/components/film.tsx`, with no extra library. It stands still for people who turn motion off.

Python 3.12 or later, FastAPI, SQLAlchemy, Celery and PostgreSQL 18 are in `backend/`. Next.js is in `frontend/`.
Every business table has PostgreSQL row rules, and the app signs in with a role that cannot bypass them.

Tests need PostgreSQL and Redis on localhost. They erase only databases whose name starts with `clivoy_test`:

```
docker run -d --name df-pg -p 5432:5432 -e POSTGRES_USER=clivoy_owner -e POSTGRES_PASSWORD=dev -e POSTGRES_DB=clivoy_test \
  -e APP_DB_PASSWORD=dev -v ./docker/create-app-role.sh:/docker-entrypoint-initdb.d/role.sh postgres:18-alpine
docker run -d --name df-redis -p 6379:6379 redis:8-alpine
cd backend && python3.12 -m venv .venv && . .venv/bin/activate && pip install -r requirements-dev.txt && pytest -n 4
```

Browser tests need Playwright and a fresh test copy (part 2, with the admin's password link still unused):

```
SMTP_HOST=mailpit node e2e/phase1.mjs && SMTP_HOST=mailpit node e2e/phase2.mjs && node e2e/meetings.mjs && node e2e/proposals.mjs && node e2e/tax.mjs && SMTP_HOST=mailpit node e2e/timezones.mjs && SMTP_HOST=mailpit node e2e/admin.mjs && SMTP_HOST=mailpit node e2e/everyone.mjs && SMTP_HOST=mailpit node e2e/bulk.mjs && node e2e/screens.mjs
```

`e2e/outside.mjs` plays Google and Zoom itself and never contacts them. Run it after `phase2.mjs`, on an app that was started with `OUTSIDE_TEST_URL=http://localhost:9099`. A live server refuses this setting.

`e2e/mailaccounts.mjs` checks the email account form and a bounced address. It needs the backend’s Python packages and settings in the same shell. Run it after `phase2.mjs`.

`e2e/website.mjs` checks the website without the app: `cd frontend && VERCEL=1 npm run build && VERCEL=1 npx next start -p 3100`, then `node e2e/website.mjs`.
