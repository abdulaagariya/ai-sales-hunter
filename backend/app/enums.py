"""Enumerations shared by models, schemas and services."""
from enum import StrEnum


class LeadStatus(StrEnum):
    NEW = "NEW"
    RESEARCHING = "RESEARCHING"
    VERIFIED = "VERIFIED"
    QUALIFIED = "QUALIFIED"
    PERMISSION_PENDING = "PERMISSION_PENDING"
    DRAFT_READY = "DRAFT_READY"
    OPENED = "OPENED"
    SENT = "SENT"
    REPLIED = "REPLIED"
    INTERESTED = "INTERESTED"
    NOT_INTERESTED = "NOT_INTERESTED"
    OPTED_OUT = "OPTED_OUT"


class Temperature(StrEnum):
    HOT = "HOT"
    WARM = "WARM"
    COLD = "COLD"


class ContactType(StrEnum):
    PHONE = "phone"
    WHATSAPP = "whatsapp"
    EMAIL = "email"


class Channel(StrEnum):
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    PHONE = "phone"


class SuppressionChannel(StrEnum):
    ALL = "all"
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    PHONE = "phone"


class ConsentStatus(StrEnum):
    UNKNOWN = "unknown"
    PENDING = "pending"
    GRANTED = "granted"
    DENIED = "denied"
    WITHDRAWN = "withdrawn"


class SourceType(StrEnum):
    CSV_IMPORT = "csv_import"
    COMPANY_WEBSITE = "company_website"
    PUBLIC_DIRECTORY = "public_directory"
    MANUAL = "manual"
    WOOCOMMERCE = "woocommerce"


class Language(StrEnum):
    EN = "en"
    AR = "ar"
    HI = "hi"


class DraftPurpose(StrEnum):
    WHOLESALE = "wholesale_partnership"
    RETAIL = "retail_partnership"
    BULK_ORDER = "bulk_order"
    SOURCING = "product_sourcing"
    DISTRIBUTION = "distribution"
    FOLLOWUP = "followup"
    PERMISSION_REQUEST = "permission_request"


class DraftStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    DISCARDED = "discarded"


class MessageStatus(StrEnum):
    PREPARED = "prepared"
    OPENED = "opened"
    SENT_CONFIRMED = "sent_confirmed"
    REPLIED = "replied"
    CANCELLED = "cancelled"


class FollowupStatus(StrEnum):
    PENDING = "pending"
    DONE = "done"
    CANCELLED = "cancelled"


class OpportunityStage(StrEnum):
    PROSPECTING = "prospecting"
    PROPOSAL = "proposal"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"


class AgentName(StrEnum):
    BUSINESS_HUNTER = "business_hunter"
    CONTACT_INTELLIGENCE = "contact_intelligence"
    BUSINESS_ANALYST = "business_analyst"
    LEAD_QUALIFIER = "lead_qualifier"
    PROPOSAL_WRITER = "proposal_writer"
    WHATSAPP_OUTREACH = "whatsapp_outreach"
    FOLLOWUP_MANAGER = "followup_manager"
    PRODUCT_SYNC = "product_sync"
    SYSTEM = "system"


class LogLevel(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


UAE_EMIRATES = [
    "Dubai", "Abu Dhabi", "Sharjah", "Ajman",
    "Umm Al Quwain", "Ras Al Khaimah", "Fujairah",
]

# Statuses after which no further outreach may be prepared.
TERMINAL_NO_CONTACT = {LeadStatus.OPTED_OUT, LeadStatus.NOT_INTERESTED}
