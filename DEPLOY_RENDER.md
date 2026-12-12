# Putting the system online with Render

Render runs the Python app. **Render does not offer MySQL**, so the database lives
with a separate MySQL provider. The app connects to it over an encrypted link.

## Pick a setup

| | Try it out (free) | Real use (about US$7–13 a month) |
|---|---|---|
| Render web service | Free | Starter ($7/mo) |
| Database | TiDB Cloud Starter (free, MySQL-compatible) | TiDB Cloud Starter (free) or Aiven MySQL Developer ($5/mo) |
| Photos uploaded in the office system | **Deleted whenever Render restarts or sleeps** | Kept on a 1 GB disk (~$0.25/mo) |
| Sleeps when nobody visits for 15 min | Yes, first visit then takes ~1 minute | No |

Photos that ship with the website (logo, leaders, farm photos) are always fine.
Only photos added later through the admin pages need the disk.

Start with the free setup. Upgrade the Render service later without losing anything
in the database.

---

## Step 1. Put the code on GitHub

1. Create a free account at github.com and make a **new private repository**,
   e.g. `pur-en-lonyo`.
2. Upload this folder's contents to it. Easiest: install **GitHub Desktop**,
   *File → Add local repository* → choose this folder → *Publish repository*
   (keep "Private" ticked).
3. Check on github.com that **`.env` and `.venv` are not in the repository**
   (`.gitignore` keeps them out). Passwords must never go to GitHub.

## Step 2. Create the database (TiDB Cloud Starter, free)

1. Sign up at **tidbcloud.com** (Google sign-in works).
2. Create a **Starter** cluster. Region: choose **Frankfurt (eu-central-1)**, the
   same area as the Render region in step 3.
3. Open the cluster → **Connect**:
   - Connection type: **Public**
   - Press **Generate password** and copy it somewhere safe (shown only once).
   - Note the **Host**, **Port** (4000) and **User** (looks like `2abcXYZ.root`).

You don't need to create tables. The app does it on first start.

> **Using Aiven MySQL instead?** Its free MySQL plan has been retired; the Developer
> plan is $5/mo. Use the host/port/user/password it shows, and download its
> **CA certificate**: put the file in the project as `ca.pem` and set
> `DB_SSL_CA=ca.pem` in Render.

## Step 3. Create the service on Render

1. Sign up at **render.com** with your GitHub account.
2. **New → Blueprint** → choose your `pur-en-lonyo` repository.
   Render reads `render.yaml` and sets almost everything up.
3. It asks for four values from step 2:
   - `DB_HOST`: the TiDB host
   - `DB_PORT`: `4000`
   - `DB_USER`: e.g. `2abcXYZ.root`
   - `DB_PASSWORD`: the generated password
4. Press **Apply / Deploy**. The first build takes a few minutes. Watch the log for
   `Database 'pur_en_lonyo' is ready.` and then `running`.
5. Open the address Render gives you, e.g. `https://pur-en-lonyo.onrender.com`.
6. Go to **/login**, sign in with `admin` / `Admin@123`, and **change the password
   immediately** under *Settings*. The site is now public on the internet.

(Region: if Render asks, choose **Frankfurt**.)

## Step 4 (optional). Move your existing XAMPP data online

1. On your computer, open **http://localhost/phpmyadmin** → database
   `pur_en_lonyo` → **Export** → *Custom* → tick **data only** → Go.
2. In TiDB Cloud open the cluster's **SQL Editor** (or use the MySQL Workbench
   connection details), choose the `pur_en_lonyo` database and run the exported file.
3. Photos uploaded on your computer are in `static/uploads`. Commit them to GitHub
   before deploying, or upload them again after you add the disk (step 5).

## Step 5. Upgrade for real use (keeps uploaded photos, no sleeping)

1. In Render, open the service → **Settings → Instance type** → **Starter**.
2. **Disks → Add disk**: name `uploads`, mount path **`/var/data`**, size **1 GB**.
3. **Environment → Add variable**: `UPLOAD_DIR` = `/var/data/uploads` → Save.
4. Render redeploys. On first start the app copies the bundled photos onto the disk,
   and every photo uploaded afterwards is kept across restarts and deploys.

## Your own domain (optional)
Service → **Settings → Custom Domains** → add e.g. `www.purenlonyo.co.ug`, then
create the DNS record your domain seller shows. Render adds HTTPS automatically.

## Updating the site later
Change files on your computer → in GitHub Desktop *Commit* → *Push*. Render
redeploys automatically. Database changes in `database.sql` are applied on start.

## Email notifications (optional)
Render → service → **Environment**: add `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`,
`SMTP_EMAIL`, `SMTP_APP_PASSWORD` (a Gmail *App Password*) and
`CONTACT_RECEIVER_EMAIL`.

## If something goes wrong
| What you see | What to do |
|---|---|
| "The database is not reachable" page | Check `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD` in Render → Environment. TiDB: make sure the cluster isn't paused. |
| `CERTIFICATE_VERIFY_FAILED` in the log | Aiven: set `DB_SSL_CA=ca.pem` and commit `ca.pem`. TiDB: leave `DB_SSL_CA` empty. |
| Site takes about a minute to open | Free plan was asleep. Normal; upgrade to Starter to stop it. |
| Uploaded photos disappeared | Free plan. Do step 5. |
| "Too many attempts" | The login/application rate limit; wait a few minutes. |
