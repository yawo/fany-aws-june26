-- Enable pgvector and pgvectorscale extensions for the fany database.
-- pgvectorscale ships inside timescale/timescaledb-ha (BUILD_VECTOR_EXTENSION).
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS vectorscale CASCADE;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
