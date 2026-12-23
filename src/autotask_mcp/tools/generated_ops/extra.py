"""Operations the table generator skipped: the sign-in token call, the invoice PDF and the generic field list."""
_IMP = {"py": "impersonation_resource_id", "wire": "ImpersonationResourceId", "loc": "header", "req": False, "type": "string",
        "item": None, "enum": None, "csv": False, "desc": "Impersonation Resource Key"}
OPS = [
    {"name": "autotask_authenticate_api_user", "method": "GET", "path": "/ATServicesRest/v1.0/Authenticate", "cls": "restricted_read",
     "summary": "Signs in the API user of this request and returns its short-lived auth token (authToken) and expiry. "
                "The token gives access as that user until it expires; handle it like a password.",
     "params": [_IMP], "body": None, "oid": "AuthenticateApiIntegration_QueryAuthenticate"},
    {"name": "autotask_get_invoice_pdf", "method": "GET", "path": "/ATServicesRest/v1.0/Invoices/{id}/InvoicePdf", "cls": "restricted_read",
     "summary": "Get the PDF of one invoice by id (file name and base64 content). Invoices hold billing and customer details; "
                "a file longer than the size limit is reported as not returned.",
     "params": [{"py": "id", "wire": "id", "loc": "path", "req": True, "type": "integer", "item": None, "enum": None, "csv": False,
                 "desc": "Invoice id."}, _IMP],
     "body": None, "oid": "InvoiceMarkupApiIntegration_QueryInvoicePdf"},
    {"name": "autotask_list_entity_fields", "method": "GET", "path": "/ATServicesRest/v1.0/{entity}/entityInformation/fields", "cls": "read",
     "summary": "Built-in field definitions of an Autotask entity (name, type, length, required, read-only, picklist values).",
     "params": [{"py": "entity", "wire": "entity", "loc": "path", "req": True, "type": "string", "item": None, "enum": None, "csv": False,
                 "desc": "Entity name in the plural, e.g. Tickets, Companies, ConfigurationItems, ContractServices"}],
     "body": None, "oid": ""},
]
