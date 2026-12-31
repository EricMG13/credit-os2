# Work PC init checklist and HTTPS IP access

Owner decisions, 25 December 2026.

- The owner confirmed managed Python with the pinned packages and Copilot sign-in with a live run.
- A fresh installation uses new data folders. The older copy and its data stay intact.
- One host runs one service. The installed release, workspace and accounts stay on that host's own disk. The shared drive carries the release ZIP, issuer documents and exports.
- **D1649.** Colleagues and the host use HTTPS at the host's IPv4 address. A port other than the HTTPS default is part of the address. Encryption ends in front of the app, which listens only on the host. The address is dedicated to Credit OS for colleague HTTPS access.
- Poppler and Tesseract with English language data are optional at startup. Having them before first use makes scanned PDFs readable.
- Tavily remains the sole web search provider. The owner dropped the search replacement and the Copilot Fusion change, including former items W2 and P8. [Tavily-only ruling](2026-12-21-tavily-only-web-search.md)
- **D1654.** The owner allows Signal briefings under the existing Signal AI cap. AI issuer matching needs its own ruling naming the approved public issuers and phrases. [Signal AI ruling](2026-12-25-signal-ai-pass.md)
- Scheduled whole-book Bloomberg refresh and per-run refresh of Loans-layout workbooks with Bloomberg formulas need later release support.

The [init checklist](../work-pc/WORK-PC-GO-LIVE-PROMPT.md) replaces the staged go-live prompt and the five surface checklists. It lists the owner's inputs and what people can do when each function is live. The work PC can use what is available to reach those outcomes. The staged approval gates, shared-drive launch and hostname-only setup are superseded. A person still reviews and submits each paid run. Installed release updates follow the [Windows release guide](../windows-release.md).
