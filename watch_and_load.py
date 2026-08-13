"""
watch_and_load.py

Watches a Google Drive folder for new Jane.app exports, downloads any file
not already processed, cleans it, and loads it into Postgres (Supabase).

Designed to be run on a schedule (cron, Windows Task Scheduler, or a

GitHub Actions scheduled workflow) — it polls the folder rather than
requiring a persistent server.

Setup required before running (see accompanying instructions):
    1. A Google Cloud service account with Drive API access
    2. The target Drive folder shared with that service account's email
    3. credentials.json (service account key) saved locally
    4. PIPELINE_DB_URL environment variable set

Requires:
    pip install pandas sqlalchemy psycopg2-binary openpyxl \
        google-api-python-client google-auth
"""

import os
import io
import json
import sys
import traceback
from datetime import datetime

import pandas as pd
from sqlalchemy import create_engine, text
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

from dotenv import load_dotenv
load_dotenv()

# CONFIGURATION

DB_URL = os.environ["PIPELINE_DB_URL"]
DRIVE_FOLDER_ID = os.environ["DRIVE_FOLDER_ID"]
SERVICE_ACCOUNT_FILE = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE", "credentials.json")
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]

ALERT_EMAIL = None  # Do later

CORE_COLUMNS = [
    "Location", "Purchase Date", "Invoice Date", "Patient Guid", "Item",
    "Staff Member", "Payer", "Invoice #", "Income Category", "Details",
    "Status", "Subtotal", "Total", "Collected", "Balance",
]

PAYER_STANDARDIZATION = {
    "[Bieganek] UMR - UnitedHealthcare": "United HealthCare",
}

BBHC_VISIT_TYPES = {"Neurofeedback", "Neurostim", "HRV", "QEEG", "Consult", "ROF"}

# GOOGLE DRIVE ACCESS

def get_drive_service():
    creds = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_FILE, scopes=SCOPES
    )
    return build("drive", "v3", credentials=creds)


def list_new_files(drive_service, engine):
    """Returns Drive file metadata for files in the folder not yet processed."""
    with engine.connect() as conn:
        already_processed = {
            row[0] for row in conn.execute(text("SELECT drive_file_id FROM processed_files"))
        }

    results = drive_service.files().list(
        q=f"'{DRIVE_FOLDER_ID}' in parents and trashed = false",
        fields="files(id, name, mimeType)",
    ).execute()

    files = results.get("files", [])
    new_files = [f for f in files if f["id"] not in already_processed]
    return new_files


def download_file(drive_service, file_id: str, local_path: str):
    request = drive_service.files().get_media(fileId=file_id)
    with io.FileIO(local_path, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()


# CLEANING LOGIC

def categorize_item(item: str) -> str:
    if not isinstance(item, str):
        return "Uncategorized"
    t = item.lower()
    if "neurofeedback" in t: return "Neurofeedback"
    if "neurostim" in t: return "Neurostim"
    if "hrv" in t: return "HRV"
    if "biofeedback" in t: return "Biofeedback"
    if "qeeg" in t: return "QEEG"
    if "consult" in t or "discovery" in t: return "Consult"
    if "report of findings" in t: return "ROF"
    if "alumni club" in t: return "Alumni Club"
    if "psychotherapy" in t: return "Psychotherapy"
    if "brain spa" in t: return "Brain Spa"
    if "facial" in t or "massage" in t or "manual therapy" in t: return "Wellness/Spa"
    if "meeting" in t: return "Internal Meeting"
    if "functional forum" in t: return "Marketing/Forum"
    if "package" in t: return "Package/Bundle"
    if any(k in t for k in [
        "rental", "rent-to-own", "helmet", "shipping", "ave", "fsm", "stim cap",
        "kit", "blade", "mouthguard", "laser", "rechargeable", "fanny pack",
        "velcro", "vitamin", "light therapy", "wk ", "inspirstar", "finance fee",
    ]):
        return "Retail/Equipment"
    return "Uncategorized"


def determine_business_unit(item: str, income_category: str) -> str:
    item_l = (item or "").lower()
    income_l = (income_category or "").lower()

    if item_l.startswith("fran:") or "psychotherapy" in item_l or "mental health" in income_l \
            or "mh insurance" in income_l or "mh private pay" in income_l:
        return "Fran's Practice"
    if "cerebralfit" in income_l or item_l.startswith("cf "):
        return "CerebralFit"
    if item_l.startswith("bl ") or "bl:" in item_l or "bhakti labs" in income_l:
        return "BWC"
    if "bwc" in income_l or "facial" in item_l or "massage" in item_l or "manual therapy" in item_l:
        return "BWC"
    return "BBHC"


def standardize_payer(payer: str) -> str:
    if not isinstance(payer, str):
        return payer
    return PAYER_STANDARDIZATION.get(payer.strip(), payer.strip())


def sum_tax(tax_json: str) -> float:
    try:
        d = json.loads(tax_json) if tax_json else {}
        return sum(float(v) for v in d.values() if v not in (None, ""))
    except (ValueError, TypeError):
        return 0.0


def process_file(local_path: str, source_file: str, engine):
    print(f"Processing {source_file} ...")
    df = pd.read_excel(local_path)
    df.columns = [c.strip() for c in df.columns]

    tax_columns = [c for c in df.columns if c not in CORE_COLUMNS]

    raw = pd.DataFrame()
    raw["location"] = df.get("Location")
    raw["purchase_date"] = df.get("Purchase Date")
    raw["invoice_date"] = df.get("Invoice Date")
    raw["patient_guid"] = df.get("Patient Guid")
    raw["item"] = df.get("Item")
    raw["staff_member"] = df.get("Staff Member")
    raw["payer"] = df.get("Payer")
    raw["invoice_number"] = df.get("Invoice #")
    raw["income_category"] = df.get("Income Category")
    raw["details"] = df.get("Details")
    raw["status"] = df.get("Status")
    raw["subtotal"] = pd.to_numeric(df.get("Subtotal"), errors="coerce")
    raw["total"] = pd.to_numeric(df.get("Total"), errors="coerce")
    raw["collected"] = pd.to_numeric(df.get("Collected"), errors="coerce")
    raw["balance"] = pd.to_numeric(df.get("Balance"), errors="coerce")
    raw["tax_fields"] = df[tax_columns].apply(
        lambda row: json.dumps({k: v for k, v in row.dropna().to_dict().items()}, default=str),
        axis=1,
    ) if tax_columns else "{}"
    raw["business_unit"] = [
        determine_business_unit(i, ic) for i, ic in zip(raw["item"], raw["income_category"])
    ]
    raw["source_file"] = source_file

    raw.to_sql("raw_transactions", engine, if_exists="append", index=False)
    print(f"  Loaded {len(raw)} rows into raw_transactions")

    clean = pd.DataFrame()
    clean["invoice_number"] = raw["invoice_number"]
    clean["location"] = raw["location"]
    clean["purchase_date"] = raw["purchase_date"]
    clean["invoice_date"] = raw["invoice_date"]
    clean["patient_guid"] = raw["patient_guid"]
    clean["item"] = raw["item"].astype(str).str.strip()
    clean["visit_category"] = raw["item"].apply(categorize_item)
    clean["business_unit"] = raw["business_unit"]
    clean["is_no_show"] = raw["item"].astype(str).str.contains("no show", case=False, na=False)
    clean["is_package"] = clean["visit_category"] == "Package/Bundle"
    clean["counts_as_visit"] = (
        (clean["business_unit"] == "BBHC")
        & clean["visit_category"].isin(BBHC_VISIT_TYPES)
        & (~clean["is_no_show"])
    )
    clean["staff_member"] = raw["staff_member"]
    clean["payer"] = raw["payer"].apply(standardize_payer)
    clean["income_category"] = raw["income_category"].astype(str).str.strip()
    clean["status"] = raw["status"]
    clean["subtotal"] = raw["subtotal"]
    clean["total_tax"] = raw["tax_fields"].apply(sum_tax)
    clean["total"] = raw["total"]
    clean["collected"] = raw["collected"]
    clean["balance"] = raw["balance"]
    clean["source_file"] = raw["source_file"]

    clean = clean.dropna(subset=["invoice_number"])

    clean.to_sql("clean_transactions_staging", engine, if_exists="replace", index=False)

    with engine.connect() as conn:
        conn.execute(text("""
            INSERT INTO clean_transactions (
                invoice_number, location, purchase_date, invoice_date, patient_guid,
                item, visit_category, business_unit, is_no_show, is_package, counts_as_visit,
                staff_member, payer, income_category, status, subtotal, total_tax,
                total, collected, balance, source_file
            )
            SELECT
                invoice_number, location,
                purchase_date::timestamptz, invoice_date::timestamptz,
                patient_guid, item, visit_category, business_unit, is_no_show, is_package,
                counts_as_visit, staff_member, payer, income_category, status,
                subtotal, total_tax, total, collected, balance, source_file
            FROM clean_transactions_staging
            ON CONFLICT (invoice_number) DO NOTHING
        """))
        conn.execute(text("DROP TABLE clean_transactions_staging"))
        conn.commit()

    print(f"  Cleaned and loaded {len(clean)} rows into clean_transactions")


def mark_processed(engine, file_id: str, filename: str, status: str, error_message: str = None):
    with engine.connect() as conn:
        conn.execute(text("""
            INSERT INTO processed_files (drive_file_id, filename, status, error_message)
            VALUES (:fid, :fname, :status, :err)
            ON CONFLICT (drive_file_id) DO NOTHING
        """), {"fid": file_id, "fname": filename, "status": status, "err": error_message})
        conn.commit()


def notify_failure(error: Exception, filename: str):
    message = (
        f"[{datetime.now().isoformat()}] Pipeline FAILED for file: {filename}\n"
        f"Error: {error}\n{traceback.format_exc()}"
    )
    print(message)
    if ALERT_EMAIL:
        # TODO: wire up real email sending (SMTP, SendGrid, etc.)
        print(f"(Would send alert email to {ALERT_EMAIL})")


# MAIN

def main():
    engine = create_engine(DB_URL)
    drive_service = get_drive_service()

    new_files = list_new_files(drive_service, engine)
    if not new_files:
        print("No new files found in Drive folder.")
        return

    for f in new_files:
        file_id, filename = f["id"], f["name"]
        local_path = f"/tmp/{filename}"
        try:
            download_file(drive_service, file_id, local_path)
            process_file(local_path, filename, engine)
            mark_processed(engine, file_id, filename, status="success")
            print(f"Done: {filename}\n")
        except Exception as e:
            notify_failure(e, filename)
            mark_processed(engine, file_id, filename, status="failed", error_message=str(e))
        finally:
            if os.path.exists(local_path):
                os.remove(local_path)


if __name__ == "__main__":
    main()