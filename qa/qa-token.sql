-- API token for the QA agent's load and API checks, in the QA stack only (compose project casemgr-qa).
-- Scopes alerts:write, cases:read and cases:write; expires after one day. Run as the schema owner:
--   docker compose -p casemgr-qa -f deploy/compose.yaml exec -T postgres \
--     psql -U casemgr -d casemgr -v token=<secret> -v tenant=detect-respond -f - < qa/qa-token.sql
\set ON_ERROR_STOP on

INSERT INTO users (subject, username, display_name) VALUES ('qa-agent', 'qa-agent', 'QA agent')
ON CONFLICT (subject) DO NOTHING;

INSERT INTO api_tokens (tenant_id, name, prefix, token_hash, scopes, created_by, expires_at)
SELECT t.id, 'qa agent', left(:'token', 8), encode(sha256(convert_to(:'token', 'UTF8')), 'hex'),
       '{alerts:write,cases:read,cases:write}', (SELECT id FROM users WHERE subject = 'qa-agent'),
       now() + interval '1 day'
FROM tenants t
WHERE t.slug = :'tenant';
