CREATE TABLE raw_transactions (
  id BIGSERIAL PRIMARY KEY,
  location TEXT,
  purchase_date TIMESTAMPTZ,
  invoice_date TIMESTAMPTZ,
  patient_guid TEXT,
  item TEXT,
  staff_member TEXT,
  payer TEXT,
  invoice_number TEXT,
  income_category TEXT,
  details TEXT,
  status TEXT,
  subtotal NUMERIC,
  total NUMERIC,
  collected NUMERIC,
  balance NUMERIC,
  tax_fields JSONB,
  business_unit TEXT,
  source_file TEXT,
  loaded_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE clean_transactions (
  id BIGSERIAL PRIMARY KEY,
  invoice_number TEXT UNIQUE,
  location TEXT,
  purchase_date TIMESTAMPTZ,
  invoice_date TIMESTAMPTZ,
  patient_guid TEXT,
  item TEXT,
  visit_category TEXT,
  business_unit TEXT,
  is_no_show BOOLEAN,
  is_package BOOLEAN,
  counts_as_visit BOOLEAN,
  staff_member TEXT,
  payer TEXT,
  income_category TEXT,
  status TEXT,
  subtotal NUMERIC,
  total_tax NUMERIC,
  total NUMERIC,
  collected NUMERIC,
  balance NUMERIC,
  source_file TEXT
);

CREATE TABLE processed_files (
  id BIGSERIAL PRIMARY KEY,
  drive_file_id TEXT UNIQUE,
  filename TEXT,
  processed_at TIMESTAMPTZ DEFAULT now(),
  status TEXT,
  error_message TEXT
);