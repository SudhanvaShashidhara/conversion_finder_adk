"""Data models for the Conversion Finder agent."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel


class GoogleAdsConversionCategory(str, Enum):
    PURCHASE = "PURCHASE"
    SIGNUP = "SIGNUP"
    SUBSCRIBE_PAID = "SUBSCRIBE_PAID"
    SUBMIT_LEAD_FORM = "SUBMIT_LEAD_FORM"
    BOOK_APPOINTMENT = "BOOK_APPOINTMENT"
    REQUEST_QUOTE = "REQUEST_QUOTE"
    CONTACT = "CONTACT"
    ADD_TO_CART = "ADD_TO_CART"
    BEGIN_CHECKOUT = "BEGIN_CHECKOUT"
    GET_DIRECTIONS = "GET_DIRECTIONS"
    PAGE_VIEW = "PAGE_VIEW"
    OUTBOUND_CLICK = "OUTBOUND_CLICK"


class WebsiteArchetype(str, Enum):
    ECOMMERCE = "e-commerce"
    SAAS = "saas"
    BLOG = "blog"
    PORTFOLIO = "portfolio"
    LEAD_GEN = "lead-generation"
    NONPROFIT = "nonprofit"
    MARKETPLACE = "marketplace"
    MEDIA = "media"
    DIRECTORY = "directory"
    OTHER = "other"


class InteractionLog(BaseModel):
    timestamp: str
    action: str  # page_load, click, form_found, navigation, redirect, error
    url: str
    selector: Optional[str] = None
    element_type: Optional[str] = None
    element_text: Optional[str] = None
    details: Optional[dict] = None


class FormField(BaseModel):
    name: Optional[str] = None
    field_type: str
    label: Optional[str] = None
    placeholder: Optional[str] = None
    required: bool = False


class FormInfo(BaseModel):
    action: Optional[str] = None
    method: Optional[str] = None
    fields: list[FormField] = []
    submit_button_text: Optional[str] = None
    page_url: str = ""
    form_id: Optional[str] = None
    form_name: Optional[str] = None
    form_selector: Optional[str] = None


class CTAInfo(BaseModel):
    text: str
    href: Optional[str] = None
    selector: str
    element_tag: str
    page_url: str
    is_button: bool = False
    is_external: bool = False


class ContactInfo(BaseModel):
    emails: list[str] = []
    phone_numbers: list[str] = []
    social_links: list[dict] = []
    address_found: bool = False


class PageData(BaseModel):
    url: str
    title: str
    status_code: Optional[int] = None
    meta_description: Optional[str] = None
    forms: list[FormInfo] = []
    ctas: list[CTAInfo] = []
    contact_info: ContactInfo = ContactInfo()
    has_pricing: bool = False
    has_cart: bool = False
    has_checkout: bool = False
    outbound_links: list[str] = []
    internal_links: list[str] = []


class CrawlResult(BaseModel):
    base_url: str
    pages_crawled: int
    pages: list[PageData]
    interaction_log: list[InteractionLog]
    replay_script: str = ""
    errors: list[str] = []
    crawl_duration_seconds: float = 0.0
