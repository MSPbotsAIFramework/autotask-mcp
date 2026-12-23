# 2026-12-23 All four generated classes registered, secret-returning tools included

- `SERVED = (read, restricted_read, write, high_risk)`; `NEVER_SERVED` is empty. Every generated tool still carries
  `_meta.requiresExplicitGrant=true` and is neither listed nor callable without `x-mspbots-explicit-tools: 1`.
- `generated.py` is the common template; Autotask specifics are hooks in `generated_ops/__init__.py` and `generated_notes.py`
  (`FILE_BODY_KEYS`, `ACK_KEY`, `describe`, `param_desc`, `EXCLUDED`, `ACK_ID`, `SECRET_TOOLS`).
- 17 tools return a password / secret in plain text (webhook secret keys, client portal user password, integration vendor
  insight/widget secret, the sign-in token). Their description starts with "Returns a password / secret in plain text.", they are
  restricted reads, and only their own answer carries the listed field. Every other tool, filter, `IncludeFields` and count still
  withholds those fields.
- Added `autotask_authenticate_api_user`, `autotask_get_invoice_pdf`, `autotask_list_entity_fields`. The per-entity GET duplicates of the
  POST query and the per-entity entityInformation calls stay covered by the query tools and the generic entity tools.
