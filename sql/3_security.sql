-- Table-level grants for the new processed_files table
GRANT SELECT, INSERT, UPDATE, DELETE ON processed_files TO pipeline_writer;

-- Enable Row-Level Security
ALTER TABLE raw_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE clean_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE processed_files ENABLE ROW LEVEL SECURITY;

-- pipeline_writer: full access on all three tables
CREATE POLICY pipeline_writer_all ON raw_transactions
  FOR ALL TO pipeline_writer USING (true) WITH CHECK (true);
CREATE POLICY pipeline_writer_all ON clean_transactions
  FOR ALL TO pipeline_writer USING (true) WITH CHECK (true);
CREATE POLICY pipeline_writer_all ON processed_files
  FOR ALL TO pipeline_writer USING (true) WITH CHECK (true);

-- dashboard_reader: read-only, clean_transactions only
CREATE POLICY dashboard_reader_select ON clean_transactions
  FOR SELECT TO dashboard_reader USING (true);