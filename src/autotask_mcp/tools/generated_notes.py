"""What a generated change tool says about itself: what it changes, whether it can be repeated, whether a delete can be undone.

Used for the write, high_risk and restricted_read classes (reads keep the text they have). The facts about conditions and
side effects come from the Autotask REST API help (entity pages); anything not documented there is not claimed.
"""
import re

from .generated_ops.required import REQUIRED

# Deletes of these entities only remove a link between records: the link can be made again, with a new id.
_LINK = re.compile(
    r"Associations?|Recipient|SecondaryResources|Teams|AdditionalContacts|AdditionalConfigurationItems|ExcludedResources|"
    r"ExclusionBillingCodes|ExclusionRoles|ExcludedRoles|ExcludedWorkTypes|RelatedItems|Aliases|ContactGroups_.*Contacts|"
    r"ServiceBundles_.*Services|ServiceCall(Tasks|Tickets)",
    re.I,
)

# Effects of a delete that the REST API help documents, by entity (oid prefix without "Child").
_DELETE = {
    "Subscriptions": "Its unbilled subscription periods are deleted with it.",
    "Tags": "A non-system tag is also removed from the tickets it is on; system tags cannot be deleted.",
    "TagGroups": "Its tags stay in place and must be disabled or deleted separately; system tag groups cannot be deleted.",
    "TicketChangeRequestApprovals": "The approver's vote data is deleted too; members of the change approval board cannot be deleted.",
    "InventoryProducts": "Stock still available on the product is removed before the product is deleted.",
    "ArticleToArticleAssociations": "Both association records are deleted.",
    "ArticleToDocumentAssociations": "Both association records are deleted.",
    "DocumentToArticleAssociations": "Both association records are deleted.",
    "TimeEntries": "Allowed only for an unposted time entry on an unsubmitted timesheet that is not a Taskfire or time-off entry.",
    "ContractCharges": "Allowed only while the charge is not billed (isBilled = false).",
    "ProjectCharges": "Allowed only while the charge is not billed (isBilled = false).",
    "TicketCharges": "Allowed only while the charge is not billed (isBilled = false).",
    "ServiceBundles": "A bundle that is used on a contract or quote item cannot be deleted.",
    "ServiceBundleServices": "The last service of a bundle cannot be deleted.",
    "Documents": "Refused while a draft version of the document exists.",
    "KnowledgeBaseArticles": "Refused while a draft version of the article exists.",
}

# Conditions the help documents for create and change calls, by entity.
_CHANGE = {
    "Tasks": "Tasks of a Baseline project are read-only.",
    "Projects": "Baseline projects are read-only.",
    "Phases": "Phases of a Baseline project are read-only.",
    "ProjectNotes": "Notes of a Baseline project are read-only.",
    "ProjectCharges": "Update is allowed only while the charge is not billed.",
    "ContractCharges": "Update is allowed only while the charge is not billed.",
    "TicketCharges": "Update is allowed only while the charge is not billed.",
    "Documents": "Refused while a draft version of the document exists.",
    "KnowledgeBaseArticles": "Refused while a draft version of the article exists.",
}

# Calls that are not a plain create, replace, update or delete of a record.
SPECIAL = {
    "autotask_create_time_off_requests_approve_child": (
        "Approves the time off request whose id is parent_id. Sent as a GET but it changes the request's status in Autotask; "
        "the API has no call to take an approval back."
    ),
    "autotask_create_time_off_requests_reject_child": (
        "Rejects the time off request whose id is parent_id. Changes the request's status in Autotask; the API has no call to take a rejection back."
    ),
    "autotask_create_inventory_stocked_items_add_child": (
        "Adds stocked units to the inventory product whose id is parent_id. Changes stock quantities; each call adds again, so do not repeat it without checking."
    ),
    "autotask_create_inventory_stocked_items_remove_child": (
        "Removes stocked units from the inventory product whose id is parent_id. Changes stock quantities; each call removes again, so do not repeat it without checking."
    ),
    "autotask_create_inventory_stocked_items_transfer_child": (
        "Moves stocked units of the inventory product whose id is parent_id to another inventory location. Changes stock quantities; do not repeat it without checking."
    ),
    "autotask_create_contract_service_adjustments": (
        "Adds a unit adjustment to a contract service. Changes the units billed on the contract; each call adds another adjustment, so do not repeat it without checking."
    ),
    "autotask_create_contract_service_adjustments_child": (
        "Adds a unit adjustment to a service of the contract whose id is parent_id. Changes the units billed; each call adds another adjustment, so do not repeat it without checking."
    ),
    "autotask_create_contract_service_bundle_adjustments": (
        "Adds a unit adjustment to a contract service bundle. Changes the units billed on the contract; each call adds another adjustment, so do not repeat it without checking."
    ),
    "autotask_create_contract_service_bundle_adjustments_child": (
        "Adds a unit adjustment to a service bundle of the contract whose id is parent_id. Changes the units billed; each call adds another adjustment, so do not repeat it without checking."
    ),
    "autotask_create_purchase_order_item_receiving_child": (
        "Records the receipt of the purchase order item whose id is parent_id. Changes received quantities and inventory; each call records another receipt, so do not repeat it without checking."
    ),
    "autotask_replace_company_invoice_settings": (
        "Replaces the invoice settings of the company (invoice emailing, other emails, tax exemption, tax id, tax region). Fields left out are reset; "
        "the old values are not kept, send them again to restore them."
    ),
    "autotask_add_invoice_contact_recipients": (
        "Adds contacts to the list that gets the company's invoices by email. Repeating it with the same contacts changes nothing more; "
        "autotask_delete_invoice_contact_recipient takes one off again."
    ),
    "autotask_add_invoice_resource_recipients": (
        "Adds resources (users) to the list that gets the company's invoices by email. "
        "autotask_delete_invoice_resource_recipient takes one off again."
    ),
    "autotask_delete_invoice_contact_recipient": (
        "Takes a contact off the company's invoice email list; they stop getting invoices by email. Can be undone by adding the contact again."
    ),
    "autotask_delete_invoice_resource_recipient": (
        "Takes a resource off the company's invoice email list; they stop getting invoices by email. Can be undone by adding the resource again."
    ),
}


def entity(op: dict) -> str:
    """The Autotask entity of an operation, as the operation id spells it (without the Child suffix)."""
    name = op["oid"].rsplit("_", 1)[0]
    return name.removesuffix("Child")


def label(op: dict) -> str:
    """Singular, readable name of the record, taken from the generated summary."""
    m = re.match(r"(?:Create|Replace|Update|Delete) an? (.+?)(?: \(|\.|$)", op["summary"])
    return m.group(1) if m else re.sub(r"(?<=[a-z])(?=[A-Z])", " ", entity(op))


def _parent(op: dict) -> str | None:
    parts = op["path"].split("/")
    return parts[3] if "{parentId}" in op["path"] and len(parts) > 3 else None


def _required(op: dict) -> str:
    fields = REQUIRED.get(entity(op))
    if fields:
        return f" Fields Autotask lists as required: {fields.replace(' ', ', ')} (some only under conditions)."
    return " Autotask's entity page lists no required fields; autotask_get_field_info shows what the entity accepts."


def _prefer(op: dict) -> str:
    name = op["name"].replace("autotask_replace_", "autotask_update_")
    return f" Prefer {name} to change single fields."


def describe(op: dict) -> str:
    """What this change tool does, in a few sentences."""
    if op["name"] in SPECIAL:
        return SPECIAL[op["name"]]
    cls, method, name = op["cls"], op["method"], label(op)
    ent = entity(op)
    where = f" under the {_parent(op)} record whose id is parent_id" if _parent(op) else ""
    if cls == "restricted_read":
        return op["summary"]
    if method == "POST":
        extra = _CHANGE.get(ent, "")
        return (
            f"Creates one new {name}{where} in Autotask. Not idempotent: each call creates another record, so do not repeat it without "
            f"checking. Returns the new record's id (itemId).{_required(op)} {extra}"
        ).strip()
    if method == "PUT":
        extra = _CHANGE.get(ent, "")
        return (
            f"Replaces the whole {name}{where}; the body must include its id. Fields left out are cleared or reset to their defaults and the "
            f"old values are not kept (send them again to restore them).{_prefer(op)} {extra}"
        ).strip()
    if method == "PATCH":
        extra = _CHANGE.get(ent, "")
        return (
            f"Changes only the fields given in the body of one existing {name}{where}; the body must include its id. Other fields keep their "
            f"values. The old values are not kept: to undo, send them again. {extra}"
        ).strip()
    if method == "DELETE":
        if _LINK.search(op["oid"]) or _LINK.search(op["name"]):
            undo = "Only the link is removed: it can be created again with the matching create tool, but gets a new id."
        else:
            undo = "Permanent: the Autotask API has no undelete and this tool keeps no copy, so it cannot be undone."
        return f"Deletes one {name}{where} by id. {undo} {_DELETE.get(ent, '')}".strip()
    return op["summary"]


def param_desc(op: dict, p: dict) -> str | None:
    """Better text for the id parameters of a change tool (they have none in the spec); ``None`` leaves the default."""
    if p["wire"] == "id" and p["loc"] == "path":
        return f"Id of the {label(op)} to {'delete' if op['method'] == 'DELETE' else 'use'}."
    if p["wire"] == "parentId":
        return f"Id of the parent {_parent(op) or 'record'} record."
    return None
