# Maintain a Windows installation

## What you need

These commands work in Windows PowerShell 5.1 and PowerShell 7. Ask the
software maintainer for a managed 64-bit Python 3.13.17 interpreter with
the packages from the approved requirements list. Keep that interpreter
and its packages for routine updates and rollback.

The installation folder path can be at most 71 characters. The workspace
path can be at most 80 characters and must be on a local disk. Put the
accounts folder outside the workspace and inside your own `LOCALAPPDATA`.
Its parent folder must already exist. A second person needs their own
installation.

## Build and approve a release

The builder uses the repository's locked uv and Node.js toolchain. Run
these commands from the repository root with the chosen commit checked out.
Record the full revision and print the locked Windows package list. The
software maintainer supplies an approved wheelhouse for that list.

```powershell
$revision = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'Could not read the source revision.' }
uv run --locked python -m tools.windows_runtime --requirements
if ($LASTEXITCODE -ne 0) { throw 'Could not read the runtime requirements.' }
```

Choose the wheelhouse and verify its contents. The runtime tool writes
UTF-8 bytes with LF line endings. Use `cmd.exe` to redirect those exact
bytes into the manifest. A PowerShell text pipeline can write CRLF and
cause the packager to refuse the manifest.

```powershell
$wheelhouse = (Resolve-Path -LiteralPath (Read-Host 'Approved wheelhouse folder')).Path
$env:CREDIT_OS_WHEELHOUSE = Join-Path $wheelhouse '.'
try {
    cmd.exe --% /d /v:on /c uv run --locked python -m tools.windows_runtime --wheelhouse "!CREDIT_OS_WHEELHOUSE!" > "runtime-manifest.json"
    if ($LASTEXITCODE -ne 0) { throw 'Wheelhouse verification failed.' }
} finally {
    Remove-Item Env:CREDIT_OS_WHEELHOUSE
}
```

Pass the manifest directly to the packager. Print the ZIP's SHA-256 digest
and full source revision for review.

```powershell
$manifest = Join-Path (Get-Location) 'runtime-manifest.json'
$archive = Join-Path (Get-Location) 'delivery\credit-os2-react.zip'
uv run --locked python tools/package_react_windows.py --revision "$revision" `
    --runtime-manifest "$manifest" --output "$archive"
if ($LASTEXITCODE -ne 0) { throw 'Packaging failed.' }
Get-FileHash -LiteralPath "$archive" -Algorithm SHA256
$revision
```

The reviewer checks the rehearsal receipts and results for both revisions.
Keep the evidence for seven days. After approval, give the installer the
full revision and digest through a trusted channel separate from the ZIP.
Publish the approved ZIP separately from the rehearsal.

## Install for the first time

### Create the folders and settings

Choose the installation, workspace and accounts folders. Change the example
paths if needed. Use a new workspace and accounts folder for a fresh
installation. Enter the full path to the managed `python.exe`.

Create the folders and write the two settings files. `ConvertTo-Json`
escapes the backslashes. The launcher and bootstrap accept a UTF-8 byte
order mark. Keep `copilot_preflight` set to `false` for offline review.

```powershell
$install = Join-Path $env:LOCALAPPDATA 'Credit OS'
$workspace = Join-Path $env:LOCALAPPDATA 'Credit Data'
$accounts = Join-Path $env:LOCALAPPDATA 'Credit Accounts'
$python = (Resolve-Path -LiteralPath (Read-Host 'Managed interpreter path')).Path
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
channel. Check the digest before opening the ZIP. Keep the ZIP and its
approval details for later use.

```powershell
$archive = (Resolve-Path -LiteralPath (Read-Host 'Approved ZIP file') -ErrorAction Stop).Path
$digest = (Read-Host 'Independently approved SHA-256').Trim()
$revision = (Read-Host 'Independently approved full revision').Trim().ToLowerInvariant()
if ($digest -ine (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -or
    $revision -cnotmatch '^[0-9a-f]{40}$') {
    throw 'Check the approved digest and full revision before continuing.'
}
```

### Extract and apply

Extract the verified ZIP to a short temporary path. Run its updater to
check the archive and activate the release. If interrupted, keep the
extraction and run the same apply command again to continue.

```powershell
$stage = Join-Path $env:TEMP ([guid]::NewGuid().ToString('N').Substring(0, 8))
Expand-Archive -LiteralPath $archive -DestinationPath $stage -ErrorAction Stop

& $python -I -B "$stage\windows\update.py" --home $install apply $archive $digest $revision
if ($LASTEXITCODE -ne 0) { throw 'Apply was refused. Read the updater output.' }
```

### Create the first Admin and sign in

In an interactive terminal, run the accounts command from the verified
extraction to create the first Admin. It prints the invite on the
`Code:` line in that terminal. The code is shown once. Keep it out of
transcripts and screenshots. The command below clears `PYTHONPATH`
after the accounts command exits.

```powershell
$env:PYTHONPATH = Join-Path $stage 'src'
try {
    & $python -B -P -s -m deploy_workflow.accounts --accounts-dir $accounts accounts invite-admin `
        --name (Read-Host 'Admin full name') --email (Read-Host 'Admin email')
    if ($LASTEXITCODE -ne 0) { throw 'The Admin invite command failed.' }
} finally {
    Remove-Item Env:PYTHONPATH
}
```

Run the installed command to start Credit OS.

```powershell
& "$install\Start Credit OS.cmd"
```

Open `http://localhost:8765` in your browser. If you changed the port, use
that port. Choose **I have an invite**, enter the code and set your
passcode. To stop Credit OS, press Ctrl+C in its console and wait for it
to exit.

## Update or return to the previous release

Finish any work and stop Credit OS. Enter the installation folder to
read its managed interpreter and locate the active release's updater.
The `release_folder` in `active-pair.json` names a folder under `releases`.
During an interrupted update, `pending` can hold the still-active release.
The installed updater is ready to use for both operations.

```powershell
$install = (Resolve-Path -LiteralPath (Read-Host 'Installation folder') -ErrorAction Stop).Path
$python = (Get-Content -LiteralPath "$install\python-path.txt" -Encoding UTF8 -Raw -ErrorAction Stop).Trim()
$pair = Get-Content -LiteralPath "$install\active-pair.json" -Encoding UTF8 -Raw -ErrorAction Stop |
    ConvertFrom-Json -ErrorAction Stop
if ($pair.PSObject.Properties['pending']) { $pair = $pair.pending }
$release = Join-Path (Join-Path $install 'releases') $pair.release_folder
$updater = Join-Path $release 'windows\update.py'
```

For an update, repeat **Check the approved ZIP**. Apply the verified ZIP
directly with the installed updater. If interrupted, run the same apply
command again with the same approved ZIP, digest and revision to continue.

```powershell
& $python -I -B $updater --home $install apply $archive $digest $revision
if ($LASTEXITCODE -ne 0) { throw 'Apply was refused. Read the updater output.' }
```

To go back, ask the installed updater to activate the previous recorded
release from its retained archive.

```powershell
& $python -I -B $updater --home $install rollback
if ($LASTEXITCODE -ne 0) { throw 'Rollback was refused. Read the updater output.' }
```

`Release activated.` means the updater selected the release. `Already active.`
means it was already selected. After a successful operation, open
`Start Credit OS.cmd`, sign in and check that the workspace opens.

## Set up OCR for scanned PDFs

Poppler and Tesseract are optional. Stop Credit OS and add the `ocr`
member to `settings.json`. Replace all three example paths with absolute
paths on your machine. Use doubled backslashes in JSON. The language data
folder must contain the English OCR data.

```json
{
  "ocr": {
    "pdftoppm": "C:\\Tools\\Poppler\\bin\\pdftoppm.exe",
    "tesseract": "C:\\Tools\\Tesseract\\tesseract.exe",
    "tessdata_dir": "C:\\Tools\\Tesseract\\tessdata"
  }
}
```

Start Credit OS and sign in as Admin. Open **Account & settings** and
look at **OCR** under **Runtime diagnostics**. Refresh if the check is
pending. **Ready** means the sample passed. If the page reports a failed
component, check its path and access. A PATH-only status means the tools
were found without running the sample check.

## Move from an older copy

Find the old workspace and accounts paths in its `settings.json`, if it
has one. For a checkout launch, inspect the shortcut or launch command
for `--root` and `--accounts-dir`. If the accounts option is absent,
check `CREDIT_OS_ACCOUNTS_DIR` in the old launch environment.

Finish any work and close the old service. Back up both folders in full
while the service is stopped. Follow first install in a separate
installation folder. Use the existing workspace and accounts paths if
they meet the limits above. Otherwise copy the data to suitable folders
and use those paths. Create an Admin only if there is no usable Admin.

Sign in to the new installation and check that the expected workspace
and accounts are present. After the move, never open the old copy on
that workspace again. For recovery with the old copy, use separate
copies of the backups.

## When something goes wrong

Start messages can appear in the console or the start log. The updater
reports refusals in its console. Leave locks and the active-pair file intact.

| What you see | What it means | What to do |
| --- | --- | --- |
| **Start command** | | |
| `Credit OS may already be open. Use the open window, or close it and start again.` | The port is in use. | Use the open app if it is yours. Otherwise free the port or set a free port in `settings.json`. |
| `The configured port is not available. Ask the installation maintainer to check it.` | The service could not bind to the configured port. | Check the port in `settings.json` and retry with a free port. |
| `The application could not open its configured service. Ask the installation maintainer to check the service settings.` | Startup could not open the configured service or its data. | Check that both data folders exist and are accessible. Read the start log if they are. |
| **Updater** | | |
| `Credit OS or a run is still open. Let the run finish, then close Credit OS.` | A process still holds the installation. | Let the run finish, close Credit OS and retry. |
| `An update is in progress. Try again when it exits.` | Another updater holds the installation. | Wait for it to exit, then retry. |
| `A workflow service still holds the workspace. Close it first.` | Another service is using the workspace. | Stop that service before retrying. |
| `Work is queued, running, sealed or staged. Reopen Credit OS and resolve it first.` | Work is still pending in the workspace. | Reopen Credit OS and resolve the work. Close it before retrying. |
| `The release archive failed verification. Obtain the approved archive again.` | The ZIP failed a release check. | Get a fresh approved ZIP and confirm its digest and revision. |
| `This installation or release needs separate offline provisioning.` | The installed runtime, release or saved data needs a separate check. | Ask the software maintainer to check the runtime list and data schema against the approved release. |
| `The startup check failed. Ask the maintainer to check the release and stopped state.` | The candidate failed a startup check on copied data. | Keep the failed command output and ask the software maintainer to investigate. |
| `The installation folder's path is too long. Use a shorter path.` | The release files need a shorter path. | Choose a shorter installation path for a first install. Ask the software maintainer before relocating an existing installation. |
| **Settings** | | |
| `Installation settings are missing or invalid. Restore the external settings.` | The settings file is missing or unreadable, or a field is invalid. | Restore `settings.json`. Check the JSON and the folder paths. |
| `The managed interpreter is missing or invalid. Restore the interpreter configuration.` | The start command cannot find or use the configured interpreter path. | Restore the full path to the managed interpreter in `python-path.txt`. |
| `The interpreter differs from the active pair. Restore the managed interpreter.` | The interpreter path does not match the selected release. | Restore the approved interpreter and its path in `python-path.txt`. |
| Any other message | The console or log has the details. | Keep the console output and check `$env:TEMP\credit-os-start.log` for start failures. Give the details to the software maintainer. |
