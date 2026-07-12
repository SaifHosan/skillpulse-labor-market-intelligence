# Canonical job-posting data dictionary

Schema version `1.0.0` is an additive, versioned contract. Breaking changes require
a new major version and a separate Hive partition. IDs are SHA-256 hashes of
`source:source_record_id`; they are deterministic and preserve the original ID.
Timestamps are UTC and timezone-aware. Salaries use decimal-safe values in Python
and fixed numeric Parquet values; no period conversion is inferred. Invalid source
records are written to `rejections.json` with a reason code and message.

| Name | Type | Nullable | Meaning / source mapping | Validation and limitations |
|---|---|---:|---|---|
| schema_version | string | no | Canonical contract version | Must be `1.0.0` |
| posting_id | string | no | SHA-256 canonical ID | Nonempty, deterministic |
| source | enum | no | `usajobs` or `nyc_jobs` | Supported sources only |
| source_record_id | string | no | USAJOBS PositionID/id; NYC job_id | Nonempty |
| source_url | string | yes | PositionURI/url; stable Socrata record URL | May be unavailable historically |
| title | string | no | PositionTitle/title; business_title | Nonempty |
| organization | string | yes | OrganizationName/agency | No inference |
| location_text | string | yes | PositionLocation/work_location | Source text retained |
| remote_type | string | yes | Explicit source remote designation | Currently unavailable |
| date_posted | UTC timestamp | yes | PublicationStartDate/posting_date | Parseable date only |
| date_closed | UTC timestamp | yes | ApplicationCloseDate/post_until | Must not precede posted date; posting_updated retained as a legacy fallback |
| salary_min | decimal | yes | MinimumRange/salary_range_from | Must not exceed max |
| salary_max | decimal | yes | MaximumRange/salary_range_to | Must not be below min |
| salary_currency | string | yes | USD when salary supplied | No currency conversion |
| salary_period | enum | yes | Source pay interval/frequency | hour/day/week/month/year |
| employment_type | string | yes | NYC full_time_part_time_indicator | USAJOBS may be unavailable |
| description | string | yes | JobSummary/description; job_description plus preferred_skills | Missing differs from empty |
| requirements | string | yes | requirements/minimum_qual_requirements | Source text retained |
| education_text | string | yes | Historical USAJOBS education | Often unavailable |
| experience_text | string | yes | Historical USAJOBS experience | Often unavailable |
| raw_text | string | yes | Deterministic raw JSON serialization | Traceability, not analysis |
| raw_hash | string | no | SHA-256 of raw_text | Integrity trace |
| snapshot_id | string | no | Immutable raw snapshot identifier | Nonempty |
| ingested_at | UTC timestamp | no | Transformation timestamp | Timezone-aware |

NYC mappings follow the live `kpav-sd4t` field names represented in sanitized
fixtures. `post_until` is the closing field; `posting_updated` is only a
backward-compatible fallback for older fixtures and is not treated as a closing
date when `post_until` is present. `preferred_skills` is optional and was absent
from the two-record compatibility sample. Raw snapshots and canonical Parquet are distinct:
the former preserve source responses, while the latter provide typed query data.
