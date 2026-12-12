-- K3.13 historical metered rows (PLAN.md rev 5, T1a item 4, P3-07, P3R4-03). Hand-written.
-- Rows the new approval path refuses, inserted by named columns as if approved before C1.
-- The run row comes from `dev_ledger.py start k313 ...`.
INSERT INTO metered_policies(run, model, effort, client, provider, input_usd_per_million,
                             output_usd_per_million, max_output_tokens, max_input_tokens,
                             approved_data, admission)
VALUES ('k313', 'gpt-6.2-astra', 'medium', 'openchamber', 'openai', 2000, 10000, 4000, 64000,
        'synthetic-only', 'responses-v1');
INSERT INTO metered_policies(run, model, effort, client, provider, input_usd_per_million,
                             output_usd_per_million, max_output_tokens, max_input_tokens,
                             approved_data, admission)
VALUES ('k313', 'gpt-6.2-sol', 'high', 'openchamber', 'openai', 2000, 10000, 4000, 64000,
        'synthetic-only', 'responses-v1');
