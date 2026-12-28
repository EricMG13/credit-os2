---
name: security-review
description: Review a patch or diff for security defects before it counts as done. Use on any change touching money, ordering, security, auth, secrets or a trust boundary, when no built-in security-review command exists (for example VS Code Copilot with no git).
---

# Security review

Review the change as a hostile reader. Read the changed files and their callers. Report only what the code shows.

1. Name the trust boundaries the change touches: network egress, user or provider input, files, sign-in and roles, keys and settings read from the environment, money and spend bounds.
2. For each boundary, look for:
   - input reaching a request, path, query or shell without validation (HTTPS-only URLs, allow-lists, parameterised queries);
   - server-side request forgery, path traversal and injection through text a model or a web page can write;
   - a secret, token, key, passcode or user name written to a file, log, patch or report;
   - a key read from anywhere but the launching environment;
   - a role, session or sign-in check missing or weakened;
   - a spend, cap, search-count or timeout bound removed, raised or bypassed;
   - an error swallowed so a failure looks like success.
3. Report each finding as High, Medium or Low with `file:line`, the input that triggers it and the fix. High means a trust boundary or a bound fails today. Medium means it fails under a plausible input. Low is hardening.
4. A finding with no triggering input you can state is not a finding. If nothing qualifies, say so and name the most fragile assumption.
5. Write the report to the path the caller names. Put no secret in it. Never edit the code under review: the author fixes High and Medium findings, with a test that fails first.
