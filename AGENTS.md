# Contributor rules

These rules are permanent for all work in this repository.

1. Put reusable code under `src/skillpulse/`.
2. Add tests for meaningful behavior.
3. Do not put business logic only in notebooks.
4. Never commit credentials, API keys, résumé text, or sensitive personal data.
5. Never fabricate data, metrics, model scores, or research findings.
6. Store future analytical data as Parquet and query it with DuckDB.
7. Treat future raw source data as immutable.
8. Include source, retrieval time, schema version, row count, and checksum metadata with generated datasets.
9. Use deterministic random seeds where relevant.
10. Add types to public functions and useful docstrings.
11. Ensure analytical outputs identify their source snapshot.
12. Ensure career recommendations include evidence, confidence, and limitations.
13. Update `PROJECT_STATE.md` after every session.
