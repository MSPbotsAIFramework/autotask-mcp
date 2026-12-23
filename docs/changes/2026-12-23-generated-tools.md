# 2026-12-23 Spec-generated tools, writes sent once

- 480 read tools generated from the Autotask REST Swagger spec, all with `_meta.requiresExplicitGrant=true`. They are listed and
  run only for requests that carry `x-mspbots-explicit-tools: 1`. Restricted reads, writes and high-risk tools are not registered.
- Field metadata has one tool for every entity instead of three per entity: `autotask_get_field_info` (already there),
  `autotask_get_entity_information` and `autotask_list_entity_user_defined_fields`.
- Custom fields named like a secret lose their value in the generated tools.
- Writes are sent once: a timeout, a 5xx, a redirect or an unreadable answer is reported as an unknown result instead of being
  repeated. PATCH and DELETE used to be repeated after a 5xx or a timeout.
- The tools in use keep their names, parameters and descriptions.
