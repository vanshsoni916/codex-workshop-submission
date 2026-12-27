# SaaS Radar

Local foundation for Python 3.14 on Windows. From the repository root in PowerShell

~~~powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install --no-build-isolation -e ".[dev]"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\radar.exe
.\.venv\Scripts\python.exe -m pytest -q
~~~

The existing installation only needs the last two commands for diagnostics. SQLite lives under %LOCALAPPDATA%\SaaSRadar by default. Override RADAR_DB before migrations if needed. The migration seeds 15 categories and disables scheduling and delivery. The diagnostic command shows the current IST slot. Collection, web API and email delivery are future work. Tests isolate migration rollbacks in temporary files.
 
## Phase 2 | Manual collection

From the project root after upgrading the database, run these commands in PowerShell.

~~~powershell
.\.venv\Scripts\python.exe -m radar.collect
.\.venv\Scripts\python.exe -m radar.collect --list
~~~

The first command scans 26 configured publishers and prints current articles. The second reads only SQLite. Both display publisher times in IST. The static NEWS_SNAPSHOT.md is a one-time export. Collection does not trigger email or schedule tasks.

Only bundled feeds are scanned. Set sources.enabled to 0 to skip a publisher. The feed URL identifies each source. Each run records counts and errors in runs and fetches. Feed publication must be within the last 86400 seconds, have an explicit timezone, and be no later than the system clock. A headline keyword filter is approximate. The collector checks new HTTPS links for a publisher HTML response, strips tracking parameters and skips existing canonical URLs. Historical articles remain stored. Different publishers may cover the same story. Link checks cannot guarantee free access or continuing availability.

## Phase 3 | Ranked report

Run .\.venv\Scripts\python.exe -m radar.rank after collection from the project root. Open RANKED_NEWS.md. This processes only current validated, non-excluded articles. The report selects up to 25 stories scoring at least 50 and shows remaining items separately. The score is a heuristic, not a probability. Source credibility defaults to 70/100 until configured. Category and event rules use headlines. Normalized words, numeric checks and RapidFuzz group similar reports, preserving alternate links. Widely paraphrased headlines may be missed.

The initial batch uses ChatGPT summaries of stored feed text. Future uncached revisions use local Ollama qwen3:1.7b at 127.0.0.1:11434. If unavailable or output fails basic checks, the report labels a source fallback and retries on the next run. Summaries are not fact-checked against full articles. The report is a snapshot and scores change with age. No scheduler or email is activated.

## Phase 4 | Windows Task Scheduler

SaaS Radar - Two Hour Digest runs at even hours IST while the registered Windows user is signed in. Windows can run missed work when available. It does not wake a sleeping laptop. The task runs run-radar.ps1 with the project working directory. Start a manual run with Start-ScheduledTask -TaskName 'SaaS Radar - Two Hour Digest'. Disable or resume using Disable-ScheduledTask or Enable-ScheduledTask with the same name. Use install-task.ps1 only for first registration.

TOP5.txt contains the latest preview. See scheduler.log for collection counts and delivery state. The job sends up to five AI summaries scoring at least 50 within the rolling 24-hour window. Empty digests are skipped. Already handled articles are suppressed. A new digest is limited to one per recipient per slot. The SQLite mail_runs table holds accepted or uncertain attempts. Provider acceptance does not prove inbox delivery. Investigate unknown or interrupted sending records before retrying manually.

Configure a local sender by running powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\setup-mail.ps1 in the project directory. The recipient comes from %LOCALAPPDATA%\SaaSRadar\recipient.txt. The wizard stores the settings in mail.xml beside it, with a Windows user-protected SecureString for the credential. Gmail uses an app password, Resend requires an authorized sender and send-capable key. Delete mail.xml to return to preview mode. Do not commit credentials.

## Phase 5 | In-app delivery

The Windows worker generates APP_DIGEST.md at even hours IST. The ChatGPT task reads this UTF-8 report ten minutes later. Keep the Windows user signed in and this workspace accessible. SQLite app_bulletins records generated snapshots by IST slot, not read receipts. A repeat run returns the same nonempty snapshot. The next slot excludes previously selected article IDs for 24 hours. Up to five fresh stories with AI summaries are eligible. If fewer qualify, no filler articles are added. The app checks freshness again at posting time. The email preview and its delivery history are independent.
