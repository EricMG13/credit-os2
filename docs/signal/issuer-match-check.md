# Signal issuer-match check

Signal can flag an existing issuer match when an approved public phrase may refer to
something else. The mark does not remove the story, change its rank or alter its watchlist
links, followers' feeds or digest coverage. An issuer's Settings count is over checked
matches only. A missing or malformed verdict does not count as a doubt.

The default remains off. This change uses the existing `copilot-luna-xhigh` story batch
through GitHub Copilot CLI, with the same call count, cost holds and monthly cap. It adds
no OpenAI or OpenRouter runtime, does not send filing or market stories for enrichment,
and does not grant permission to use live issuer data.

Activation requires both `CREDIT_OS_SIGNAL_ISSUER_CHECK=1` and an owner-approved
`issuer_check_public:` line in the accepted Signal AI ruling's machine-readable header.
Its value is one JSON object from public issuer names to lists of permitted phrases, for
example `{"Next plc":["Next"]}`. Names and phrases must match the watchlist as configured;
a phrase must appear in the exact title or summary being sent. The additional payload
contains only the public name, the matched words and a batch-local ID. The existing hosted
AI switch and provider gates still apply. Do not add the header or set the switch in a
live environment without the separate owner approval.

Editing issuer matching rules clears their previous verdicts. Old stories are not sent
again just because their verdicts were cleared. Live activation and relevance measurement
are not covered by synthetic fixture proofs.
