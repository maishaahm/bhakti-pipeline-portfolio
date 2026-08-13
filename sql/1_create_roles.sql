-- Creating role 'pipeline_writer' for the ETL process (read/write access).
CREATE ROLE pipeline_writer
WITH LOGIN 
-- PASSWORD 'OMITTED';

GRANT USAGE ON SCHEMA public TO pipeline_writer;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO pipeline_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO pipeline_writer;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO pipeline_writer;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO pipeline_writer;
GRANT CREATE ON SCHEMA public TO pipeline_writer;

-- Creating role 'dashboard_reader' for the dashboard tool (read-only access).
CREATE ROLE dashboard_reader
WITH LOGIN 
-- PASSWORD 'OMITTED';

GRANT USAGE ON SCHEMA public TO dashboard_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO dashboard_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO dashboard_reader;