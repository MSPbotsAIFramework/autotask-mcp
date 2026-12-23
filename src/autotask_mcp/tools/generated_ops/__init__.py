"""Generated tool table, split by resource family."""
SPEC_VERSION = 'v1 (Swagger 2.0, 2026-12)'
# Response keys (and the value of {name, value} pairs so named) that are never returned.
DROP_PATTERN = (
    r"pass(word|wd|phrase|code)|pwd|secret|token|api_?key|credential|(private|public|integration|activation|webhook|encryption|licen[cs]e)_?key"
)
# Tools no live account has called yet: True for all, or a set of names.
UNTESTED = True
from . import companies_contacts, configuration_items, contracts, documents_kb, finance, inventory_products, meta, projects_tasks, resources_hr, tickets, webhooks
OPS = [
    *companies_contacts.OPS,
    *configuration_items.OPS,
    *contracts.OPS,
    *documents_kb.OPS,
    *finance.OPS,
    *inventory_products.OPS,
    *meta.OPS,
    *projects_tasks.OPS,
    *resources_hr.OPS,
    *tickets.OPS,
    *webhooks.OPS,
]
