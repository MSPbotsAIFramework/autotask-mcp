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
    "autotask_create_inventory_transfers": (
        "Transfers stock between two inventory locations: records an inventory transfer and moves the stocked quantities. "
        "Each call moves stock again, so do not repeat it without checking; undo it with a transfer back."
    ),
    "autotask_create_ticket_change_request_approvals_child": (
        "Records an approval vote on the change request of the ticket whose id is parent_id and can change the ticket's change approval status. "
        "Each call adds another vote, so do not repeat it without checking; deleting the approval removes the vote."
    ),
    "autotask_create_billing_item_approval_levels": (
        "Records an approval of a billing item at an approval level, which can release the item for invoicing. "
        "Each call adds another approval level record, so do not repeat it without checking."
    ),
    "autotask_create_ticket_checklist_libraries": (
        "Adds the items of a checklist library to a ticket. Each call adds the items again, so do not repeat it without checking."
    ),
    "autotask_create_ticket_checklist_libraries_child": (
        "Adds the items of a checklist library to the ticket whose id is parent_id. Each call adds the items again, so do not repeat it without checking."
    ),
    "autotask_create_document_checklist_libraries": (
        "Adds the items of a checklist library to a document. Each call adds the items again, so do not repeat it without checking."
    ),
    "autotask_create_document_checklist_libraries_child": (
        "Adds the items of a checklist library to the document whose id is parent_id. Each call adds the items again, so do not repeat it without checking."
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
        return f" Required: {fields.replace(' ', ', ')} (some conditional)."
    return " No required fields listed."


def _prefer(op: dict) -> str:
    return ""


def describe(op: dict) -> str:
    """What this change tool does, in a few sentences."""
    if op["name"] in SPECIAL:
        return SPECIAL[op["name"]]
    cls, method, name = op["cls"], op["method"], label(op)
    ent = entity(op)
    where = ""  # the parent_id parameter names the parent record
    if cls == "restricted_read":
        return op["summary"]
    extra = _CHANGE.get(ent, "")
    if method == "POST":
        return f"Creates one new {name}{where}. Not idempotent: a repeat creates another record. Returns itemId.{_required(op)} {extra}".strip()
    if method == "PUT":
        return (f"Replaces the whole {name}{where} (body needs id): omitted fields are cleared or reset to defaults; "
                f"old values are not kept.{_prefer(op)} {extra}").strip()
    if method == "PATCH":
        return (f"Updates only the fields in the body of one {name}{where} (body needs id); other fields keep their values. "
                f"Old values are not kept. {extra}").strip()
    if method == "DELETE":
        if _LINK.search(op["oid"]) or _LINK.search(op["name"]):
            undo = "Only the link is removed; create it again with the create tool (new id)."
        else:
            undo = "Permanent: no undelete, cannot be undone."
        return f"Deletes one {name}{where} by id. {undo} {_DELETE.get(ent, '')}".strip()
    return op["summary"]


def param_desc(op: dict, p: dict) -> str | None:
    """Better text for the id parameters of a change tool (they have none in the spec); ``None`` leaves the default."""
    if p["wire"] == "id" and p["loc"] == "path":  # the description of the call already says which record
        return None
    if p["wire"] == "parentId":
        return f"Id of the parent {_parent(op) or 'record'} record."
    return None


_PATH = re.compile(r"\((GET|POST|PUT|PATCH|DELETE) /ATServicesRest/v1\.0/")
_QUERY = re.compile(r"\(POST used only to carry the filter; read-only\)\. Body (\{\"Filter\":\[\{\"op\":\"gte\",\"field\":\"id\",\"value\":0\}\]\}) returns the first records by id; "
                    r"\"IncludeFields\" picks fields\. At most 50 records per call \(\"MaxRecords\", default 50\); a cut answer says how to get the next page\. "
                    r"Filter on built-in fields only; custom fields are withheld\.")
_TEXT = (
    ("(POST used only to carry the filter; read-only)", "(read-only)"),
    ("Filter on built-in fields only.", "Built-in fields only."),
    (' Body {"Filter":[{"op":"gte","field":"id","value":0}]}.', ""),
    ("[high risk: may delete or irreversibly change data]", "[high risk]"),
    ("[write: changes data]", "[write]"),
    ("[high risk: changes data; adds a record and does not delete]", "[high risk: adds a record]"),
    ("[sensitive data: may return personal, account or security-related details; secrets are withheld]", "[sensitive data; secrets withheld]"),
    (" (child of a parent record) under the parent record (path parentId).", " (child records of parent_id)."),
    (" (child of a parent record)", ""),
)


def wire_is_imp(op: dict, rest: str) -> bool:
    return rest == "Impersonation Resource Key"


def shorten(kind: str, op: dict, text: str) -> str:
    """Shorter wording for the tool list; nothing that says what a call changes, whether a delete can be undone or how to page is dropped."""
    if kind == "desc":
        text = _PATH.sub(lambda m: f"({m.group(1)} /", text)
        text = re.sub(r" \((GET|POST|PUT|PATCH|DELETE) /[^ ()]*\)", "", text)  # the method is in the annotations, the entity in the name
        text = _QUERY.sub("(read-only). A cut answer says how to page; custom fields withheld.", text)
        for a, b in _TEXT:
            text = text.replace(a, b)
        return text
    if kind == "param":
        loc, _, rest = text.partition("] ")
        loc = loc.lstrip("[")
        if wire_is_imp(op, rest):
            return ""
        if loc in ("path", "header") and rest.replace("_", "").replace(" ", "").lower() in (p["wire"].lower() for p in op["params"]):
            return ""
        rest = {"Records to return, 1-500 (default 100)": "Max records, 1-500 (default 100)",
                "Records to skip (default 0); a cut answer names the next one": "Records to skip; a cut answer names the next offset"}.get(rest, rest)
        return rest if loc in ("path", "header", "query") else text
    if kind == "body" and "Documented fields (* = required): Filter*" in text:
        return 'Query body {"Filter":[{"op":"gte","field":"id","value":0}]}; optional IncludeFields, MaxRecords<=50.' if "MaxRecords" in text else 'Query body {"Filter":[{"op":"gte","field":"id","value":0}]}.'
    if kind == "body" and len(text) > 90:
        cut = text[:90].rsplit(",", 1)[0]
        return f"{cut}, ... (all fields: autotask_get_field_info)"
    return text
