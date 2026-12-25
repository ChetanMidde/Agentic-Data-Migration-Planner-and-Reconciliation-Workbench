SOURCE_SCHEMA = {
    "name": "legacy_customers",
    "table": "source_customers",
    "description": "Customer export from the legacy CRM. Mostly untyped text columns.",
    "record_id": "source_record_id",
    "fields": [
        {"name": "cust_id", "type": "string", "description": "Legacy customer number, stored as text"},
        {"name": "full_name", "type": "string", "description": "First and last name in one column"},
        {"name": "email_addr", "type": "string", "description": "Contact email, mixed case"},
        {"name": "phone_no", "type": "string", "description": "Phone number, free format"},
        {"name": "age", "type": "string", "description": "Age in years, stored as text"},
        {"name": "signup_dt", "type": "string", "description": "Signup date as MM/DD/YYYY text"},
        {"name": "country_cd", "type": "string", "description": "Two-letter country code, mixed case"},
        {"name": "zip", "type": "integer", "description": "Postal code stored as a number (leading zeros already lost)"},
        {"name": "acct_status", "type": "string", "description": "Account status, mixed case"},
        {"name": "loyalty_pts", "type": "string", "description": "Loyalty points, stored as text, often blank"},
        {"name": "notes", "type": "string", "description": "Free-text agent notes"},
    ],
}

TARGET_SCHEMA = {
    "name": "customers",
    "table": "target_customers",
    "description": "Customer master in the new platform. Strictly typed and constrained.",
    "fields": [
        {"name": "customer_id", "type": "integer", "required": True, "unique": True, "min": 1,
         "description": "Business key"},
        {"name": "first_name", "type": "string", "required": True, "max_length": 80, "description": "Given name"},
        {"name": "last_name", "type": "string", "required": True, "max_length": 80, "description": "Family name"},
        {"name": "email", "type": "string", "required": True, "unique": True, "format": "email",
         "description": "Lowercase login email"},
        {"name": "phone", "type": "string", "required": False, "max_length": 40, "description": "Phone number"},
        {"name": "age", "type": "integer", "required": False, "min": 0, "max": 130, "description": "Age in years"},
        {"name": "signup_date", "type": "date", "required": True, "description": "ISO date, YYYY-MM-DD"},
        {"name": "country_code", "type": "string", "required": True, "format": "country",
         "description": "Two uppercase letters"},
        {"name": "postal_code", "type": "string", "required": False, "max_length": 12, "description": "Postal code"},
        {"name": "status", "type": "string", "required": True, "enum": ["active", "inactive", "pending"],
         "description": "Lowercase account status"},
        {"name": "loyalty_points", "type": "integer", "required": False, "min": 0, "description": "Points balance"},
        {"name": "customer_segment", "type": "string", "required": True,
         "enum": ["standard", "premium", "enterprise"],
         "description": "Commercial segment. Has no legacy equivalent"},
    ],
}

SOURCE_FIELDS = {f["name"]: f for f in SOURCE_SCHEMA["fields"]}
TARGET_FIELDS = {f["name"]: f for f in TARGET_SCHEMA["fields"]}
UNIQUE_TARGET_FIELDS = [f["name"] for f in TARGET_SCHEMA["fields"] if f.get("unique")]
