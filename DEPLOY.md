# Putting the illustrator online (free)

Three free services work together:

| Service | What it does | Free tier |
|---|---|---|
| **GitHub** | holds the code | private repositories are free |
| **Streamlit Community Cloud** | runs the app at *something*.streamlit.app | free; about 1 GB memory; sleeps after 12 hours without visitors (wakes in about a minute); one private app per account |
| **Supabase** | keeps the figures (history, library) | free; 1 GB of files; **pauses after a week without use** (one click restores it, the data is kept) |

The API key, the passwords and the Supabase key are entered as *secrets* in Streamlit's settings.
They are never in the code or on GitHub.

## 1. The code on GitHub

1. Create a free account at github.com.
2. Install **GitHub Desktop** (desktop.github.com) and sign in.
3. *File → Add local repository* → choose the `math_illustrator` folder → it offers to create a
   repository: accept. Then **Publish repository**, and keep **"Keep this code private"** ticked.

The `.gitignore` file makes sure results, local secrets and caches are never uploaded.

## 2. Storage on Supabase

1. Create a free account at supabase.com → **New project** (any name, a strong database password,
   the region closest to you, e.g. Central EU).
2. When it is ready: **SQL Editor → New query**, paste the whole content of `supabase_setup.sql`,
   **Run**. This creates the `figures` table and a private `figures` file bucket.
3. The **Project URL**: the **Connect** button at the top of the project page shows it
   (`https://xxxxxxxxxxxx.supabase.co`).
4. The key: **Project Settings → API Keys**, tab **Publishable and secret API keys** → copy a
   **secret key** (`sb_secret_...`; if there is only a "Create new API keys" button, click it first).
   The older `service_role` key on the **Legacy API keys** tab works too. The secret key gives full
   access: it only ever goes into Streamlit's secrets, never into the code.

## 3. The app on Streamlit Community Cloud

1. Go to share.streamlit.io and sign in with GitHub.
2. **Create app → Deploy a public app from GitHub**: choose the repository, branch `main`, main
   file `app.py`. Under **Advanced settings** choose Python **3.12**, and paste the secrets (see
   `.streamlit/secrets.toml.example`):

   ```toml
   ANTHROPIC_API_KEY = "sk-ant-..."
   APP_PASSWORD = "a shared password for colleagues"
   ADMIN_PASSWORD = "a different password for the Benchmark page"
   SUPABASE_URL = "https://xxxxxxxx.supabase.co"
   SUPABASE_SERVICE_KEY = "sb_secret_..."
   ```

3. **Deploy**. The first start installs the packages (a few minutes).
4. **Make it private** (recommended): in the app's **Settings → Sharing**, choose that only
   invited people can view it, and add your colleagues' e-mail addresses. They sign in once with
   that address; strangers cannot even open the page. Community Cloud allows one private app per
   account.

## Protecting the credits

Anyone with the address can reach a public app, so the credits are protected in layers:

1. **Private app** (step 3.4): only invited e-mail addresses get in.
2. **The app's login**: one shared password (`APP_PASSWORD`). After logging in, the page's address
   carries a signed token, so a refresh or a bookmark keeps you logged in. Changing the password
   (Settings → Secrets) logs everyone out. After 8 wrong passwords within 10 minutes, logins pause.
   "Korábbi ábráim" shows the figures made in that browser; the Könyvtár shows everyone's.
3. **Daily limits** in `config.json` → `limits`: `daily_budget_usd` (the whole app, default $5 a
   day) and `daily_figures_per_user` (default 30). When reached, the page says so until the next day.
4. **The Console's spending limit** (Claude Console → Settings → Limits): the last safety net.

Set the starting credit in `config.json` → `credit` (amount and date) so the counter is right; with
an Admin key (`ANTHROPIC_ADMIN_KEY`) it shows Anthropic's billed costs instead.

## Updating the Supabase table (scores and benchmark)

The scoring and benchmark features need four more columns in the `figures` table. Run the whole
`supabase_setup.sql` again in the SQL Editor (it is safe to run more than once). Until then the app
keeps working, and the scores are saved with the figures' files, but the benchmark summary cannot
read them from the table.

## Storage space

The free Supabase plan has 1 GB of file storage (`config.json` → `storage` → `quota_bytes`). A figure
takes about 40–150 KB (failed attempts keep only their text in the store, not their images); a long
conversation with modifications and edits a few hundred KB. The Könyvtár shows the usage. When it
reaches 90%, the oldest conversations are deleted after the next new figure until usage is below 80%;
benchmark figures are kept (old benchmark runs can be deleted on the Benchmark page, Összesítés tab).
This needs the `bytes` column: run `supabase_setup.sql` once more (safe to repeat). The first time the
usage is shown, figures saved earlier are measured, and their failed attempts' images are removed.

## Local and online figures

The app on your computer and the online app have separate stores unless they share Supabase:
without Supabase settings, the local app keeps figures in `results/web/` on your computer, which
never goes to GitHub. To make local and online use the same store, create `.streamlit/secrets.toml`
(copy `.streamlit/secrets.toml.example`) with `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` and
`ANTHROPIC_API_KEY`; it is never uploaded. Figures already made locally (benchmark runs and scores
included) can be uploaded with `python tools/upload_local.py` (`--dry-run` lists them first).

## Applying changes later

The app follows the repository: every change pushed to GitHub is deployed automatically within a
minute or two. The secrets stay as they are; the figures stay in Supabase.

1. Unzip the new version over your local folder.
2. Test it locally: double-click `start_app.bat`. (Locally, without a `.streamlit/secrets.toml`,
   figures are kept on your computer only.)
3. In GitHub Desktop the changed files appear: write a short summary (e.g. "3D: frustum fix") →
   **Commit to main** → **Push origin**.
4. Open the online app: after a minute it runs the new version. If something is wrong, GitHub
   Desktop can revert the last commit (*History → right-click → Revert*), and pushing that brings
   the previous version back.

New packages in `requirements.txt` are installed by Community Cloud automatically.

## Good to know

- **Sleeping app**: after 12 hours without visitors the first person sees a "wake up" button; the
  app starts in about a minute. Nothing is lost: figures are in Supabase.
- **Paused Supabase**: after a week without any use, the free project pauses. The page then says
  that the shared storage cannot be reached. Restore it in the Supabase dashboard (**Restore
  project**); the figures are all still there.
- **Space**: a figure with its versions takes about 200–300 KB, so the free 1 GB holds a few
  thousand figures. The usage is shown in Supabase under **Storage**.
- **Logs**: in the online app, *Manage app* (bottom right, visible to you) shows the server log.
