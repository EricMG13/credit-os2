# Maintain a Windows installation

## What you need

Use Windows Command Prompt (CMD). Ask the software maintainer for managed
64-bit Python 3.13.17 with the packages from the approved requirements
list. Keep that interpreter and its packages for routine updates and rollback.

The installation path can be at most 71 characters and must be outside
both the workspace and accounts folders. The resolved workspace path can
be at most 80 characters and must be on a local disk. Put the accounts
folder outside the workspace and inside your own `LOCALAPPDATA`. Its
parent must already exist. Anyone running a separate service needs their
own installation. Colleagues using the shared host only need its address.

For shared access, arrange an HTTPS front on the host with a certificate
colleagues' browsers trust for the address. It must pass the browser's
`Host` header, including any port, and any `Origin` header unchanged.
It must also limit connections per client, close idle connections and
forward replies without caching.
Set `CREDIT_OS_HTTPS_ORIGIN` in the host's launch environment to the
address colleagues open. The host uses that same address. Use a dedicated
hostname or IPv4 address, such as
`https://10.20.30.40` or `https://10.20.30.40:8443`. Only the IPv4 form
accepts an explicit port. Omit the port for 443.
Browsers send the session cookie to every HTTPS port on that host, so
colleagues should have no other HTTPS service at that address. Leave the
setting unset for use on the host alone.

Run each command at the prompt and continue only after it succeeds.
Replace example paths and values with yours. Keep the quotes shown and
enter folder paths without a trailing backslash. Use the same CMD window
for each procedure because its variables are local to that window. Use
`cmd.exe /v:off` if delayed expansion is enabled in your terminal.

## Build and approve a release

Use the repository's locked uv and Node.js toolchain. From the repository
root with the chosen commit checked out, print the full revision and
write the locked Windows package list to `requirements.txt`. Send the
list to the software maintainer for an approved wheelhouse. Record the
lowercase SHA-256 digest printed for the list.

```bat
git rev-parse HEAD
uv run --locked python -m tools.windows_runtime --requirements > "requirements.txt" && uv run --locked python -I -B -c "import hashlib; print(hashlib.file_digest(open('requirements.txt','rb'),'sha256').hexdigest())"
```

Set `REVISION` to the full revision printed above. Set `WHEELHOUSE` to the
approved wheelhouse. Redirect the runtime tool's output straight into the
manifest to preserve the exact bytes the packager expects.

```bat
set "REVISION=FULL_SOURCE_REVISION"
set "WHEELHOUSE=C:\Path\To\Approved Wheelhouse"
uv run --locked python -m tools.windows_runtime --wheelhouse "%WHEELHOUSE%" > "runtime-manifest.json"
```

Pass the manifest to the packager and print the ZIP's lowercase digest.

```bat
uv run --locked python tools/package_react_windows.py --revision "%REVISION%" --runtime-manifest "runtime-manifest.json" --output "delivery\credit-os2-react.zip" && uv run --locked python -I -B -c "import hashlib; from pathlib import Path; print(hashlib.file_digest(Path('delivery','credit-os2-react.zip').open('rb'),'sha256').hexdigest())"
```

Send the installer the approved full revision and lowercase SHA-256 digests
for the ZIP and `requirements.txt` through a separate trusted channel. Also
supply the checked wheelhouse and the generated requirements file.
Keep the packager's `.zip.sha256` file out of the ZIP delivery.

## Install for the first time

### Prepare the managed Python offline

If you already have the approved managed interpreter, go to **Create the
folders and settings**. Otherwise, have uv on PATH and use a 64-bit Python
3.13.17 installation as the base. Use the approved wheelhouse and
requirements file from **Build and approve a release**.

Set `REQUIREMENTS_DIGEST` to the independently approved lowercase SHA-256.
Use an unused temporary folder and an unused managed Python folder. The
commands copy and check the requirements before creating the interpreter or
installing packages. If the digest check fails, stop and obtain the approved
file or digest.

```bat
set "BASE=C:\Path\To\Python313\python.exe"
set "WHEELHOUSE=C:\Path\To\Approved Wheelhouse"
set "REQUIREMENTS=C:\Path\To\requirements.txt"
set "REQUIREMENTS_DIGEST=APPROVED_LOWERCASE_SHA256"
set "SETUP=%TEMP%\co-python-1"
set "MANAGED=%LOCALAPPDATA%\Credit OS Python"
mkdir "%SETUP%" && copy /b "%REQUIREMENTS%" "%SETUP%\requirements.txt"
"%BASE%" -I -B -c "import hashlib, sys; actual=hashlib.file_digest(open(sys.argv[1],'rb'),'sha256').hexdigest(); sys.exit(None if actual == sys.argv[2] else 'Requirements SHA-256 mismatch')" "%SETUP%\requirements.txt" "%REQUIREMENTS_DIGEST%" && mkdir "%MANAGED%" && "%BASE%" -I -B -m venv --without-pip "%MANAGED%" && uv --no-config pip install --python "%MANAGED%\Scripts\python.exe" --offline --no-index --no-deps --link-mode copy --require-hashes --find-links "%WHEELHOUSE%" -r "%SETUP%\requirements.txt"
```

After installation succeeds, the managed interpreter is
`%MANAGED%\Scripts\python.exe`. The temporary folder contains only the
requirements copy and can be deleted.

### Create the folders and settings

Set `PYTHON` to the approved managed interpreter. Adjust the example
folders first. Use new folders for a fresh install. Stop if creating any
of them fails. Keep `copilot_preflight` set to `false` until Copilot is
set up for the Windows account that starts Credit OS. While it is
`false`, Signal shows its saved items with background updates paused.

```bat
set "PYTHON=C:\Path\To\Credit OS Python\Scripts\python.exe"
set "INSTALL=%LOCALAPPDATA%\Credit OS"
set "WORKSPACE=%LOCALAPPDATA%\Credit Data"
set "ACCOUNTS=%LOCALAPPDATA%\Credit Accounts"
mkdir "%INSTALL%"
mkdir "%WORKSPACE%"
mkdir "%ACCOUNTS%"
"%PYTHON%" -I -B -c "import json, os, sys; settings=dict(version=1, workspace_root=os.environ['WORKSPACE'], accounts_directory=os.environ['ACCOUNTS'], port=8765, copilot_preflight=False); json.dump(settings,open(sys.argv[1],'x',encoding='utf-8'),indent=2)" "%INSTALL%\settings.json"
"%PYTHON%" -I -B -c "import os, sys; open(sys.argv[1],'x',encoding='utf-8').write(os.environ['PYTHON']+'\n')" "%INSTALL%\python-path.txt"
```

### Check the approved ZIP

Set the ZIP path, lowercase SHA-256 and full source revision from the
approval channel. Use an unused, short staging folder on your local disk.
Copy the ZIP there so later changes to the delivered ZIP do not affect the
archive you extract or apply. Keep the delivered ZIP and approval details
for later use. Continue only when CMD prints `Approved ZIP verified.`.

```bat
set "DELIVERED_ZIP=C:\Path\To\credit-os2-react.zip"
set "DIGEST=APPROVED_LOWERCASE_SHA256"
set "REVISION=APPROVED_FULL_SOURCE_REVISION"
set "STAGE=%TEMP%\co-release-1"
set "ZIP_COPY=%STAGE%\approved.zip"
set "ARCHIVE="
set "EXTRACTED="
mkdir "%STAGE%" && copy /b "%DELIVERED_ZIP%" "%ZIP_COPY%" && "%PYTHON%" -I -B -c "import hashlib, re, sys; actual=hashlib.file_digest(open(sys.argv[1],'rb'),'sha256').hexdigest(); sys.exit(None if actual == sys.argv[2] and re.fullmatch('[0-9a-f]{40}',sys.argv[3]) else 'Check the approved ZIP digest and full revision.')" "%ZIP_COPY%" "%DIGEST%" "%REVISION%" && set "ARCHIVE=%ZIP_COPY%" && echo Approved ZIP verified.
```

### Extract and apply

Extract the verified copy into its own new folder, then run the updater
from that folder. The updater checks the source revision and verifies the
archive before activating the release.

```bat
set "EXTRACTED="
if not defined ARCHIVE echo Complete the approved ZIP check first.
if defined ARCHIVE (mkdir "%STAGE%\release" && "%PYTHON%" -I -B -m zipfile -e "%ARCHIVE%" "%STAGE%\release" && set "EXTRACTED=%STAGE%\release")
if defined ARCHIVE if defined EXTRACTED "%PYTHON%" -I -B "%EXTRACTED%\windows\update.py" --home "%INSTALL%" apply "%ARCHIVE%" "%DIGEST%" "%REVISION%"
```

You can delete the staging folder after apply succeeds and you have
created the first Admin.

### Resume an interrupted first install

If extraction and verification succeeded, rerun the last line under
**Extract and apply** in the same window. If the staging folder is gone
or extraction failed, repeat **Check the approved ZIP** with an unused
staging folder, then run the block under **Extract and apply**. In a new
CMD window, first follow **Read the installation settings** and then use
a fresh staging folder.

### Create an Admin and sign in

After first apply, set `ADMIN_SOURCE` to the extracted release.

```bat
set "ADMIN_SOURCE=%EXTRACTED%"
```

To create an Admin later, stop Credit OS, follow **Read the installation
settings** and **Find the active release**, then set
`ADMIN_SOURCE` to `%RELEASE%`.

Enter the Admin's name and email and run the invite command in CMD.
It reads the accounts folder from this installation's settings.
If the email belongs to an existing account, read the confirmation
carefully. Typing `yes` makes it an enabled Admin, ends its sessions
and resets its passcode.

```bat
set "ADMIN_NAME=First Last"
set "ADMIN_EMAIL=first.last@example.com"
"%PYTHON%" -I -B -c "import json, runpy, sys; source,path=sys.argv[1:3]; sys.path.insert(0,source); settings=json.load(open(path,encoding='utf-8-sig')); sys.argv[1:3]=['--accounts-dir',settings['accounts_directory']]; runpy.run_module('deploy_workflow.accounts',run_name='__main__',alter_sys=True)" "%ADMIN_SOURCE%\src" "%INSTALL%\settings.json" accounts invite-admin --name "%ADMIN_NAME%" --email "%ADMIN_EMAIL%"
```

The command shows the invite once on the `Code:` line. Keep it out of
transcripts and screenshots.

### Start and stop Credit OS

Run the installed start command directly from CMD.

```bat
"%INSTALL%\Start Credit OS.cmd"
```

For shared access, open the HTTPS address you set in `CREDIT_OS_HTTPS_ORIGIN`.
For use on the host alone, leave it unset and open `http://localhost:8765`,
using your configured port if it differs.
Choose **I have an invite**, enter the code and set your passcode.

To stop Credit OS, press Ctrl+C in its console and wait for it to exit.
If the console asks `Terminate batch job (Y/N)?`, answer `Y`. When the
start command refuses startup, it waits for a key press before closing.

## Read the installation settings

In a new CMD window, set `INSTALL` to the existing installation folder.
Open `python-path.txt` to find the managed interpreter.

```bat
set "INSTALL=%LOCALAPPDATA%\Credit OS"
notepad "%INSTALL%\python-path.txt"
```

Copy the path from `python-path.txt` into `PYTHON`.

```bat
set "PYTHON=C:\Path\To\Credit OS Python\Scripts\python.exe"
```

## Update or return to the previous release

A release with another data layout cannot take existing data until the
software maintainer supplies a checked migration. An update compares
database layouts and runs a quick database integrity check. Before the
switch, the release you are entering reads the run records. An update
does not verify every stored row.

Finish any work and stop Credit OS. Follow **Read the installation
settings**, then **Find the active release**.

### Find the active release

Read the active `release_folder` from `active-pair.json`. During an
interrupted update, use the `release_folder` inside `pending` because
that is the release still in use. The first command prints the right
folder name. Paste it in place of `ACTIVE_FOLDER` in the second command.

```bat
"%PYTHON%" -I -B -c "import json, sys; p=json.load(open(sys.argv[1],encoding='utf-8-sig')); print(p.get('pending',p)['release_folder'])" "%INSTALL%\active-pair.json"
set "RELEASE=%INSTALL%\releases\ACTIVE_FOLDER"
set "UPDATER=%RELEASE%\windows\update.py"
```

For an update, repeat **Check the approved ZIP**, then apply it with the
installed updater. After an interruption, rerun the apply command with
the same approved ZIP, digest and revision. In a new window, first repeat
**Read the installation settings**, **Find the active release** and
**Check the approved ZIP**.

```bat
if not defined ARCHIVE echo Complete the approved ZIP check first.
if defined ARCHIVE "%PYTHON%" -I -B "%UPDATER%" --home "%INSTALL%" apply "%ARCHIVE%" "%DIGEST%" "%REVISION%"
```

To go back, activate the previous recorded release from its retained archive.
The updater starts that release on a copy of the databases before switching.
Run **Find the active release** again before running the rollback command.

```bat
"%PYTHON%" -I -B "%UPDATER%" --home "%INSTALL%" rollback
```

`Release activated.` means the updater selected the release. `Already active.`
means it was already selected. After a successful operation, follow
**Start and stop Credit OS**, sign in and check that the workspace opens.

## Turn on paid Submit

If the Review step says "Ask the person running Credit OS to start the
service with --copilot-preflight.", use `copilot_preflight` in `settings.json`.
The installed start command takes no options. Offline review works without
Copilot.

Set up the approved Copilot runtime and authentication for the Windows
account that starts Credit OS. The service reads the runtime path and
authentication settings from the launch environment. For the existing
GitHub CLI sign-in, confirm `gh auth status` shows the intended account.
Set the runtime path and opt in from the same CMD window used to start
the service. Stop Credit OS before opening its settings. See the
[Copilot deployment seat](COPILOT.md#set-up-the-deployment-seat).

```bat
gh auth status
set "COPILOT_CLI_PATH=C:\Path\To\copilot-runtime.exe"
set "COPILOT_USE_GH_LOGIN=1"
notepad "%INSTALL%\settings.json"
```

Change `"copilot_preflight"` to `true` and save. Keep secrets in the
launch environment. An existing Copilot token takes priority over the
GitHub CLI sign-in. The `set` commands apply to this window. Repeat them
before starting Credit OS from a new CMD window.

Start Credit OS from that CMD window. Startup queries the seat's model and
effort catalogue. Submit offers supported choices from the catalogue. As
Admin, open **Account & settings** and look at **Copilot** under **Runtime
diagnostics**. It shows **Not available** if the package did not load,
**Not checked** when the check is off, and **Ready** or **Could not be
verified** after a check. The card does not test a live run.
To turn the startup check off, set
`"copilot_preflight"` back to `false` and restart.

Live runs keep Copilot working folders in `.copilot-home` in the installation
folder. Leave it there.

## Set up OCR for scanned PDFs

Poppler and Tesseract are optional. Stop Credit OS, then open the existing
settings from CMD.

```bat
notepad "%INSTALL%\settings.json"
```

Add the following `ocr` member to the settings object, keeping its other
members. Separate it from the preceding member with a comma. Replace the
three example paths with absolute paths, keeping the doubled backslashes
in the JSON. The data folder must contain English (`eng`) language data.
Save the file.

```json
"ocr": {
  "pdftoppm": "C:\\Tools\\Poppler\\bin\\pdftoppm.exe",
  "tesseract": "C:\\Tools\\Tesseract\\tesseract.exe",
  "tessdata_dir": "C:\\Tools\\Tesseract\\tessdata"
}
```

Start Credit OS and sign in as Admin. Open **Account & settings** and
look at **OCR** under **Runtime diagnostics**. Refresh if the check is
pending. **Ready** means the sample passed. If the check names a failed
component, check its path and access. An installed Credit OS uses only the OCR
tools named in its settings. Without `ocr`, it does not look for tools on
PATH. Scanned pages are marked as not configured and **OCR** shows
**Poppler is not configured**.

## Move from an older copy

Find the old workspace and accounts paths in its `settings.json`, if it
has one. For a checkout launch, inspect its shortcut or launch command
for `--root` and `--accounts-dir`. If the accounts option is absent,
check `CREDIT_OS_ACCOUNTS_DIR` in the old launch environment. For shared
access, set `CREDIT_OS_HTTPS_ORIGIN` to the HTTPS address colleagues will
open. For use on the host alone, remove it from **User variables** in
**Edit environment variables for your account** and from **System variables**
if set there (administrator rights required for system changes). Changes
made in those settings take effect in windows opened afterwards.

Finish work and stop the old service, then back up both data folders in
full. Remove or rename the old copy's shortcuts and saved launch command
so you do not start it against the same data by mistake. The updater can
miss an old service that starts during the first install if it does not
already hold the workspace lock when the updater checks it.

Follow **Install for the first time** in a separate installation folder.
Reuse the data paths if they meet **What you need**, or copy the data to
suitable folders and use those paths. A release with another data layout
cannot take existing data until the software maintainer supplies a checked
migration. A mismatch stops apply with
`This installation or release needs separate offline provisioning.`
Keep the backups and give the message to the software maintainer. Do
not open the data with a newer checkout to upgrade it yourself.

Create an Admin only if there is no usable Admin. Sign in and check that
the expected workspace and accounts are present. For recovery with the old
copy, use separate copies of the backups.

## When something goes wrong

Files you save inside a release folder can stop an update, so move them
out of the `releases` folder and run the command again.

Check the console and, for startup failures, `%TEMP%\credit-os-start.log`.
Leave locks and the active-pair file intact. In the table, braces mark
details that vary by failure.

| What you see | What it means | What to do |
| --- | --- | --- |
| **Start command** | | |
| `Credit OS may already be open. Use the open window, or close it and start again.` | Another Credit OS console for this Windows account may hold the start log, or the configured port is in use. | Use the open console or press Ctrl+C there and wait for it to exit. If none is open, set a free `port` in `settings.json` and start again. |
| `The configured port is not available. Ask the installation maintainer to check it.` | The service could not bind to the configured port. | Check `port` in `settings.json` and retry with a free port. |
| `The application could not open its configured service. Ask the installation maintainer to check the service settings.` | Startup could not open the configured service or its data. | Check that both data folders exist and are accessible. Read the start log. If it names `CREDIT_OS_ENTRA_TENANT` or `CREDIT_OS_ENTRA_CLIENT`, remove those user environment variables and start again. If the log names `CREDIT_OS_HTTPS_ORIGIN`, correct the address or remove the setting after returning to a release that accepts only hostnames. |
| `Credit OS could not start. See credit-os-start.log in your temporary folder for details.` | The launcher could not start Credit OS or Python stopped unexpectedly. | Keep the start log if present and give it to the software maintainer. |
| `Copilot could not be verified. Offline review is available without Submit.` | The enabled startup check found no verified Copilot choices. Review stays available. | Check the runtime path, authentication for this Windows account and the network. Restart Credit OS and check the start log if needed. |
| Offline preflight refused {capability}. Restore the verified runtime. | An interpreter, package or SQLite check failed before startup. | Restore the managed interpreter and approved packages. Give the full message to the software maintainer if it recurs. |
| `this address is not the one the service was started on` | The request failed the `Host` check (HTTP 403). If the correct address is already open, the HTTPS front may have changed `Host` or its port. | For shared access, open the HTTPS address from `CREDIT_OS_HTTPS_ORIGIN` on both the host and colleague PCs. Check that the HTTPS front passes `Host` and `Origin` unchanged. For use on the host alone, leave the variable unset and use the configured localhost URL. If you change the setting, stop Credit OS and start again from a fresh window. |
| **Updater** | | |
| `Credit OS or a run is still open. Let the run finish, then close Credit OS.` | A process still holds the installation. | Let the run finish, close Credit OS and retry. |
| `An update is in progress. Try again when it exits.` | Another updater holds the installation. | Wait for it to exit, then retry. |
| `A workflow service still holds the workspace. Close it first.` | Another service holds the workspace lock. | Stop that service before retrying. |
| `Work is queued, running, sealed or staged. Reopen Credit OS and resolve it first.` | Work is still pending in the workspace. | Reopen Credit OS and resolve the work. Close it before retrying. |
| `The release archive failed verification. Obtain the approved archive again.` | The supplied ZIP or a retained ZIP failed verification. | For a supplied ZIP, repeat **Check the approved ZIP** with the approved digest and revision. Try a fresh approved ZIP if needed. If only the previous ZIP is missing, apply that release's approved ZIP using the update steps. If a retained ZIP is damaged or the refusal recurs, ask the software maintainer to inspect the retained archives. |
| `A release tree failed verification. Ask the maintainer to restore it.` | A release folder failed its check against the approved archive. A file may have been added, changed or removed. | Move files you saved there out of `releases` and retry. Otherwise give the message to the software maintainer. If you have a previous release and its approved archive, you can still try rollback. |
| No previous release is recorded. Select an approved archive to apply. | The installation has no recorded rollback target. | To install another release, use the update steps with its approved ZIP. |
| `This installation or release needs separate offline provisioning.` | The installed runtime, release or saved data needs a separate check. | Ask the software maintainer to check runtime compatibility and the data schema against the approved release. |
| `The startup check failed. Ask the maintainer to check the release and stopped state.` | The release could not start on a copy of your data or could not read the run records. A common cause of startup failure is a different interpreter version or package set. | Check that `python-path.txt` points to managed Python 3.13.17 with the approved packages. If it does, give the message, revision and digest to the software maintainer. The updater omits the check's own output. |
| `The installation folder's path is too long. Use a shorter path.` | The release needs a shorter installation path. | Choose a shorter path for a first install. Ask the software maintainer before moving an existing installation. |
| `Installation or state storage is redirected. Ask the maintainer.` | A required directory or lock failed the storage checks. Links, junctions, reparse points and short (8.3) paths can cause this. | Use plain local folders and full long paths. Check the workspace and accounts paths in `settings.json`. |
| `State could not be classified. Ask the maintainer to inspect it before updating.` | The updater could not classify the run records or state files. | Keep the backups and files intact. Give the message to the software maintainer. |
| `Unknown database or unsupported SQLite sidecar. Ask the maintainer before updating.` | A data folder holds a database or sidecar the updater cannot use, such as a copied database or a `-journal` file. | Leave it in place and give the message to the software maintainer. |
| Update stopped ({error type}). Check the installation and try again. | Possible causes include a missing folder, a folder under `releases` that the updater cannot read, a workspace path over 80 characters or on a network, or an accounts path outside your `LOCALAPPDATA`. | Check the folders and settings, then retry. If the error persists, give the full message to the software maintainer. |
| **Settings** | | |
| `Installation settings are missing or invalid. Restore the external settings.` | The settings file is missing or unreadable, or a field is invalid. | Restore `settings.json`. Check the JSON and folder paths. |
| The managed interpreter is missing or invalid. Restore the interpreter configuration. | The launcher cannot use the configured interpreter path. | Restore the full path to the managed interpreter in `python-path.txt`. |
| `The interpreter differs from the active pair. Restore the managed interpreter.` | The interpreter path does not match the selected release. | Restore the approved interpreter and its path in `python-path.txt`. |
| Any other message | The console or log has the details. | Keep the console output and the start log for the software maintainer. |
