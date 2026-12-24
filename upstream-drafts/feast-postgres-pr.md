<!-- Branch from feast master, then: git am --signoff feast-postgres-all-null.patch -->
# fix: Report correct null rate for all-null categorical features in Postgres monitoring

## What this PR does / why we need it

A categorical feature whose values are all null is reported by the Postgres offline store as `row_count=0, null_rate=0.0`, so a completely broken feature looks healthy.

The counts are read from a query grouped by non-null values. With no non-null values it returns no rows, and the code falls back to the empty metric. This computes the counts separately and left-joins the top values to them, the same approach as #7459 for DuckDB.

## Testing

Against PostgreSQL 16, the new `test_categorical_all_nulls` fails on master (`assert 0 == 2`) and passes here. A second test covers a window with no rows. The other Postgres monitoring tests still pass.

## Notes

The Redshift, Snowflake, BigQuery and Oracle stores use the same query shape, so from reading the code they should have the same problem. I haven't changed them here because I can't run them. Would you like them in this PR or separately?
