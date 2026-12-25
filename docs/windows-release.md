# Maintain a Windows installation

## What you need

Use Windows PowerShell 5.1 or PowerShell 7. Ask the software maintainer
for managed 64-bit Python 3.13.17 with the packages from the approved
requirements list. Keep that interpreter and its packages for routine
updates and rollback.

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

Paste one PowerShell block at a time. If a block stops with an error,
resolve it and rerun the block before continuing.

## Build and approve a release

Use the repository's locked uv and Node.js toolchain. From the repository
root with the chosen commit checked out, record the full revision and
write the locked Windows package list to `requirements.txt`. The software
maintainer supplies an approved wheelhouse for that list. Record the
lowercase SHA-256 digest printed for `requirements.txt`.

```powershell
. {
    $revision = git rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the source revision.' }
    $global:LASTEXITCODE = $null
    cmd.exe --% /d /c uv run --locked python -m tools.windows_runtime --requirements > "requirements.txt"
    if ($LASTEXITCODE -ne 0) {
        throw 'Could not write the runtime requirements.'
    } else {
        (Get-FileHash -LiteralPath 'requirements.txt' -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
    }
}
```

Choose the wheelhouse and verify its contents. Use `cmd.exe` to redirect
the runtime tool's exact UTF-8 bytes into the manifest. A PowerShell
text pipeline can write CRLF and cause the packager to refuse it.

```powershell
. {
    $wheelhouse = (Resolve-Path -LiteralPath (Read-Host 'Approved wheelhouse folder').Trim().Trim('"') `
        -ErrorAction Stop).Path
    $env:CREDIT_OS_WHEELHOUSE = Join-Path $wheelhouse '.'
    try {
        cmd.exe --% /d /v:on /c uv run --locked python -m tools.windows_runtime --wheelhouse "!CREDIT_OS_WHEELHOUSE!" > "runtime-manifest.json"
        if ($LASTEXITCODE -ne 0) { throw 'Wheelhouse verification failed.' }
    } finally {
        Remove-Item Env:CREDIT_OS_WHEELHOUSE
    }
}
```

Pass the manifest directly to the packager. Print the ZIP's lowercase
SHA-256 digest and the full source revision for review. The updater
requires a lowercase digest.

```powershell
$manifest = Join-Path (Get-Location) 'runtime-manifest.json'
$archive = Join-Path (Get-Location) 'delivery\credit-os2-react.zip'
uv run --locked python tools/package_react_windows.py --revision "$revision" `
    --runtime-manifest "$manifest" --output "$archive"
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
(Get-FileHash -LiteralPath "$archive" -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
$revision
```

Send the installer the approved full revision and lowercase SHA-256 digests
for the ZIP and `requirements.txt` through a separate trusted channel. Also
supply the checked wheelhouse and the generated requirements file.
Keep the packager's `.zip.sha256` file out of the ZIP delivery.

## Install for the first time

### Prepare the managed Python offline

If you already have the approved managed interpreter, use its path in
the next step. Otherwise, have uv on PATH and use a 64-bit Python 3.13.17
installation as the base. Use the approved wheelhouse checked in **Build
and approve a release** and the requirements file generated there.

The block checks a temporary copy of the requirements file against the
trusted digest before creating managed Python under your local app data.
If the folder exists, use a different unused name in the block.

```powershell
. {
    $base = (Resolve-Path -LiteralPath (Read-Host 'Python executable (3.13.17 x64)').Trim().Trim('"') `
        -ErrorAction Stop).Path
    $wheelhouse = (Resolve-Path -LiteralPath (Read-Host 'Approved wheelhouse folder').Trim().Trim('"') `
        -ErrorAction Stop).Path
    $requirements = (Resolve-Path -LiteralPath (Read-Host 'Requirements file (requirements.txt)').Trim().Trim('"') `
        -ErrorAction Stop).Path
    $managed = Join-Path $env:LOCALAPPDATA 'Credit OS Python' -ErrorAction Stop
    if (Test-Path -LiteralPath $managed -ErrorAction Stop) {
        throw 'Choose an unused folder name for managed Python.'
    }

    $requirementsDigest = (Read-Host 'Independently approved requirements SHA-256').Trim().ToLowerInvariant()
    $requirementsCopy = Join-Path $env:TEMP "$([guid]::NewGuid().ToString('N')).txt" -ErrorAction Stop
    try {
        Copy-Item -LiteralPath $requirements -Destination $requirementsCopy -ErrorAction Stop
        $requirementsHash = (Get-FileHash -LiteralPath $requirementsCopy -Algorithm SHA256 -ErrorAction Stop).Hash
        $requirementsHash = ([string]$requirementsHash).ToLowerInvariant()
        if ($requirementsDigest -cnotmatch '^[0-9a-f]{64}$' -or $requirementsDigest -cne $requirementsHash) {
            throw 'Check the approved requirements file and its SHA-256 digest before continuing.'
        }

        $global:LASTEXITCODE = $null
        & $base -I -B -m venv --without-pip $managed
        if ($LASTEXITCODE -ne 0) { throw 'Could not create managed Python.' }

        $global:LASTEXITCODE = $null
        uv --no-config pip install --python "$managed\Scripts\python.exe" --offline --no-index --no-deps `
            --link-mode copy --require-hashes --find-links $wheelhouse -r $requirementsCopy
        if ($LASTEXITCODE -ne 0) { throw 'Could not install the approved packages.' }
        "$managed\Scripts\python.exe"
    } finally {
        Remove-Item -LiteralPath $requirementsCopy -Force -ErrorAction SilentlyContinue
    }
}
```

### Create the folders and settings

Enter the full path to the managed `python.exe` printed above, or the path
to the approved managed interpreter you already have. You can paste a path
copied with **Copy as path**. The prompts remove the surrounding quotes.

```powershell
. {
    $python = (Resolve-Path -LiteralPath (Read-Host 'Managed interpreter path').Trim().Trim('"') `
        -ErrorAction Stop).Path
    if ($python -notlike '*\python.exe' -or
        !(Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'Enter the full path to the managed python.exe.'
    }
}
```

Edit the example paths if needed. Use new workspace and accounts folders
for a fresh installation. The launcher and bootstrap accept a UTF-8 byte
order mark. Leave `copilot_preflight` set to `false` until Copilot is set
up for the Windows account that starts Credit OS. While it is `false`,
Signal shows its saved items but runs no background updates. See **Turn
on paid Submit**.

```powershell
$install = Join-Path $env:LOCALAPPDATA 'Credit OS'
$workspace = Join-Path $env:LOCALAPPDATA 'Credit Data'
$accounts = Join-Path $env:LOCALAPPDATA 'Credit Accounts'
New-Item -ItemType Directory -Path $install, $workspace, $accounts -Force -ErrorAction Stop |
    Out-Null
@{
    version = 1
    workspace_root = $workspace
    accounts_directory = $accounts
    port = 8765
    copilot_preflight = $false
} | ConvertTo-Json | Set-Content -LiteralPath "$install\settings.json" -Encoding UTF8 -ErrorAction Stop
Set-Content -LiteralPath "$install\python-path.txt" -Value $python -Encoding UTF8 -ErrorAction Stop
```

### Check the approved ZIP

Enter the ZIP path and the digest and full revision from the approval
channel. Copying the ZIP to your own temporary folder keeps changes to the
delivered ZIP from affecting what you extract or apply. Keep the delivered
ZIP and approval details for later use. You can delete the temporary ZIP
at `$archive` after apply succeeds.

```powershell
. {
    $archive = $null
    $stage = $null
    $sourceArchive = (Resolve-Path -LiteralPath (Read-Host 'Approved ZIP file').Trim().Trim('"') `
        -ErrorAction Stop).Path
    $digest = (Read-Host 'Independently approved SHA-256').Trim().ToLowerInvariant()
    $revision = (Read-Host 'Independently approved full revision').Trim().ToLowerInvariant()
    $archiveCopy = Join-Path $env:TEMP "$([guid]::NewGuid().ToString('N')).zip" -ErrorAction Stop
    Copy-Item -LiteralPath $sourceArchive -Destination $archiveCopy -ErrorAction Stop
    $archiveHash = (Get-FileHash -LiteralPath $archiveCopy -Algorithm SHA256 -ErrorAction Stop).Hash
    $archiveHash = ([string]$archiveHash).ToLowerInvariant()
    if ($digest -cnotmatch '^[0-9a-f]{64}$' -or $digest -cne $archiveHash -or
        $revision -cnotmatch '^[0-9a-f]{40}$') {
        throw 'Check the approved digest and full revision before continuing.'
    }
    $archive = $archiveCopy
}
```

### Extract and apply

Extract the verified copy to a short temporary path and note the folder
it prints.

```powershell
. {
    if (-not $archive) { throw 'Complete the approved ZIP check in this window first.' }
    $stage = $null
    $stagePath = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N').Substring(0, 8)) -ErrorAction Stop
    Expand-Archive -LiteralPath $archive -DestinationPath $stagePath -ErrorAction Stop
    $stage = $stagePath
    "Extraction folder: $stage"
}
```

Run the extracted updater to verify the archive and activate the release.

```powershell
. {
    if (-not $archive) { throw 'Complete the approved ZIP check in this window first.' }
    if (-not $stage) { throw 'Extract the approved ZIP in this window before continuing.' }
    & $python -I -B "$stage\windows\update.py" --home $install apply $archive $digest $revision
    if ($LASTEXITCODE -ne 0) { throw 'Apply was refused. Read the updater output.' }
}
```

### Resume an interrupted first install

In the same window, rerun the apply block under **Extract and apply**.
If the extraction is gone, rerun the extraction block first. In a new
window, run **Read the installation settings** and **Check the approved ZIP**,
then run both blocks under **Extract and apply**.

### Create an Admin and sign in

After first apply, run `$adminSource = $stage` in the same window. To
create an Admin later, stop Credit OS, run **Read the installation
settings** and **Find the active release**, then run `$adminSource = $release`.

Run the invite block in an interactive terminal. If the email belongs
to an existing account, read the confirmation carefully. Typing `yes`
makes it an enabled Admin, ends its sessions and resets its passcode.

```powershell
. {
    $adminName = Read-Host 'Admin full name'
    $adminEmail = Read-Host 'Admin email'
    $previousPythonPath = $env:PYTHONPATH
    try {
        $env:PYTHONPATH = Join-Path $adminSource 'src'
        & $python -B -P -s -m deploy_workflow.accounts --accounts-dir $accounts accounts invite-admin `
            --name $adminName --email $adminEmail
        if ($LASTEXITCODE -ne 0) { throw 'The Admin invite command failed.' }
    } finally {
        $env:PYTHONPATH = $previousPythonPath
    }
}
```

The command restores the earlier `PYTHONPATH` and shows the invite once
on the `Code:` line. Keep the code out of transcripts and screenshots.

### Start and stop Credit OS

Run the installed start command.

```powershell
& "$install\Start Credit OS.cmd"
```

For shared access, open the HTTPS address you set in `CREDIT_OS_HTTPS_ORIGIN`.
For use on the host alone, leave it unset and open `http://localhost:8765`,
using your configured port if it differs.
Choose **I have an invite**, enter the code and set your passcode.

To stop Credit OS, press Ctrl+C in its console and wait for it to exit.
If the console asks `Terminate batch job (Y/N)?`, answer `Y`. When the
start command refuses startup, it waits for a key press before closing.

## Read the installation settings

Use this block to recover the installation variables in a new window
or before changing settings. It also reads the accounts directory for
the Admin invite.

```powershell
. {
    $install = (Resolve-Path -LiteralPath (Read-Host 'Installation folder').Trim().Trim('"') `
        -ErrorAction Stop).Path.TrimEnd('\')
    $python = (Get-Content -LiteralPath "$install\python-path.txt" -Encoding UTF8 -Raw -ErrorAction Stop).Trim()
    $settingsPath = Join-Path $install 'settings.json'
    $settings = Get-Content -LiteralPath $settingsPath -Encoding UTF8 -Raw -ErrorAction Stop |
        ConvertFrom-Json -ErrorAction Stop
    $accounts = $settings.accounts_directory.TrimEnd('\')
}
```

## Update or return to the previous release

A release with another data layout cannot take existing data until the
software maintainer supplies a checked migration. An update compares
database layouts and runs a quick database integrity check. Before the
switch, the release you are entering reads the run records. The update
does not verify the contents of every stored row.

Finish any work and stop Credit OS. Run **Read the installation
settings**, then **Find the active release**.

### Find the active release

`release_folder` in `active-pair.json` names a folder under `releases`.
During an interrupted update, `pending` can hold the still-active release.

```powershell
$pair = Get-Content -LiteralPath "$install\active-pair.json" -Encoding UTF8 -Raw -ErrorAction Stop |
    ConvertFrom-Json -ErrorAction Stop
if ($pair.PSObject.Properties['pending']) { $pair = $pair.pending }
$release = Join-Path (Join-Path $install 'releases') $pair.release_folder
$updater = Join-Path $release 'windows\update.py'
```

For an update, repeat **Check the approved ZIP**, then apply it with the
installed updater. After an interruption, rerun this apply block with the
same approved ZIP, digest and revision. In a new window, first repeat
**Read the installation settings**, **Find the active release** and
**Check the approved ZIP**.

```powershell
. {
    if (-not $archive) { throw 'Complete the approved ZIP check in this window first.' }
    & $python -I -B $updater --home $install apply $archive $digest $revision
    if ($LASTEXITCODE -ne 0) { throw 'Apply was refused. Read the updater output.' }
}
```

To go back, activate the previous recorded release from its retained archive.
The updater starts that release on a copy of the databases before switching.
Run **Find the active release** again before running the rollback block.

```powershell
& $python -I -B $updater --home $install rollback
if ($LASTEXITCODE -ne 0) { throw 'Rollback was refused. Read the updater output.' }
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
account that starts Credit OS. Make the runtime path and authentication
settings available in the launching environment. See the deployment seat
setup in [`docs/COPILOT.md`](COPILOT.md).

Stop Credit OS, run **Read the installation settings** and set this member.

```powershell
$settings | Add-Member -NotePropertyName copilot_preflight -NotePropertyValue $true -Force
```

### Save the installation settings

```powershell
$settings | ConvertTo-Json -Depth 4 |
    Set-Content -LiteralPath $settingsPath -Encoding UTF8 -ErrorAction Stop
```

Start Credit OS. Startup queries the seat's model and effort catalogue.
Submit offers supported choices from that catalogue. As Admin, open
**Account & settings** and look at **Copilot** under **Runtime diagnostics**.
It shows **Not available** if the Copilot package did not load, **Not checked**
when the check is off, and **Ready** or **Could not be verified** after a
check. The card does not test live runs. To turn the startup check off,
repeat these steps with `$false` and restart.

Live runs keep Copilot working folders in `.copilot-home` in the installation
folder. Leave it there.

## Set up OCR for scanned PDFs

Poppler and Tesseract are optional. Stop Credit OS and run **Read the
installation settings**. Add `ocr` to the existing settings object,
keeping its other members. Replace all three paths below with absolute
paths on your machine. The data folder must contain English (`eng`)
language data. Then run **Save the installation settings**.

```powershell
$settings | Add-Member -NotePropertyName ocr -NotePropertyValue ([ordered]@{
    pdftoppm = 'C:\Tools\Poppler\bin\pdftoppm.exe'
    tesseract = 'C:\Tools\Tesseract\tesseract.exe'
    tessdata_dir = 'C:\Tools\Tesseract\tessdata'
}) -Force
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

Check the console and, for startup failures, `$env:TEMP\credit-os-start.log`.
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
