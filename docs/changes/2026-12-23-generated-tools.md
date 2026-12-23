# 2026-12-23 Spec-generated tools, writes sent once

- 361 read tools generated from the Autotask REST Swagger spec, all with `_meta.requiresExplicitGrant=true`. They are listed and
  run only for requests that carry `x-mspbots-explicit-tools: 1`. Restricted reads, writes and high-risk tools are not registered.
- Field metadata has one tool for every entity instead of three per entity: `autotask_get_field_info` (already there),
  `autotask_get_entity_information` and `autotask_list_entity_user_defined_fields`.
- Custom fields named like a secret lose their value in the generated tools.
- Nothing withheld can be worked out: costs, rates, margins, budgets, tax ids, free-text notes and all custom fields are neither
  returned nor accepted in a filter or in `IncludeFields`. A query is rebuilt from the built-in fields of its entity
  (`generated_ops/fields.py`) and anything else is refused before it reaches Autotask. An entity whose records are not served has no
  count tool either (114 of them), and company site configurations, which are mostly custom fields, are not served.
- A cut answer says how to get the rest: queries return at most 50 records and name the id to go on from, lists take `limit` and
  `offset`.
- `autotask_execute_tool` answers "Unknown tool" for a tool that is switched off.
- **Rate limits on writes**: a write refused with 429 is no longer repeated by the server (it was, up to 3 times). The answer says that
  nothing was changed and that it can be sent again. Autotask allows few parallel requests per endpoint, so a client that writes in
  parallel will see more of these than before.
- Writes are sent once: a timeout, a 5xx, a redirect or an unreadable answer is reported as an unknown result instead of being
  repeated. PATCH and DELETE used to be repeated after a 5xx or a timeout.
- The tools in use keep their names, parameters and descriptions.
