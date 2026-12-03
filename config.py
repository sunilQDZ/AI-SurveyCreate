import os
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# --- OpenAI Configuration (Loaded exclusively from .env) ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

client = OpenAI(api_key=OPENAI_API_KEY)

OUTPUT_FILE = "saved_surveys.json"
RESPONSES_FILE = "responses.json"
FINALIZED_DIR = "finalized_templates"

ALLOWED_SCALE_TYPES = [
    "nps", "csat", "ces", "rating",
    "text", "radio", "mcq", "matrix", "file"
]

DEFAULT_INDUSTRIES = [
    "E-commerce & Retail",
    "Healthcare",
    "Banking & Finance",
    "IT & SaaS",
    "Education",
    "Hospitality & Travel",
    "Telecom",
    "Real Estate",
    "Manufacturing",
    "Other",
]

DEFAULT_AUDIENCES = [
    "Customers",
    "Users",
    "Employees",
    "B2B Clients",
    "Students / Learners",
    "Patients",
    "Vendors / Partners",
    "Subscribers / Members",
    "Job Candidates",
    "Other",
]

DEFAULT_PURPOSES = [
    "Overall Experience",
    "Product Quality",
    "Service & Support",
    "Pricing & Value",
    "Onboarding / First-Time Use",
    "Website & App Usability",
    "Brand Perception",
    "Other",
]

DEFAULT_TOUCHPOINTS = [
    "Website",
    "Mobile app",
    "Store visit / Branch visit",
    "Call center / Phone support",
    "Email support",
    "WhatsApp / Chat support",
    "Delivery experience",
    "Onboarding / Signup flow",
    "Billing & payments",
    "Account manager",
    "Self-service portal",
    "Other",
]
