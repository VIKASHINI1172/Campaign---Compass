# Campaign Compass · Data dictionary

Inventory across all dates. Counts include peer records and future snapshots.
CSV keys are logical. SQLite keys are declared. No SQL foreign keys are declared.
Repeated ID rows count nonempty occurrences after the first, normal for shared references and composite keys.
Blank means an empty string. Zero is a measured value. output.csv contains only the header.

Scored / samples / worked plans / briefs / databases: (500, 37, 37, 30, 8)

## Logical joins

| From | To | Unmatched nonempty rows |
|---|---|---:|
| requests.campaign_id | brief Campaign ID | 0 |
| sample_output.case_id | sample_marketing_requests.case_id | 0 |
| case_scopes.case_id | requests.case_id | 0 |
| ads.campaign_id | brief Campaign ID | 0 |
| ads.media_path | dataset-relative files (one per line) | 0 |
| delivery_report.scope_id | case_scopes.scope_id | 0 |
| delivery_report.ad_id | ads.ad_id | 0 |
| ad_limits.scope_id | case_scopes.scope_id | 0 |
| ad_limits.ad_id | ads.ad_id | 0 |
| outcome_reports.delivery_id | delivery_report.delivery_id | 0 |
| secondary_reports.delivery_id | delivery_report.delivery_id | 0 |
| ab_tests.delivery_id | delivery_report.delivery_id | 0 |
| video_segment_metrics.delivery_id | delivery_report.delivery_id | 0 |

Requests combine both request CSVs. A case can have several scopes. Scopes without case IDs have no client eligibility. Use ads.ad_source to distinguish peers.

A scope can have many deliveries. Check the ad campaign against the request. Match limits on both scope_id and ad_id, retaining effective and publication dates. Scope caps apply across ads. Remaining capacity is separate from USD.

Each delivery can have many outcome and secondary snapshots. Match the requested event and stage or metric and window before aggregating. Joining raw snapshots together multiplies rows. Keep reported_on separate from settles_on.

Group comparison assignments by comparison_id and arm_id, retaining every delivery. Video segment bounds are milliseconds from the original media start. Blank media paths have no linked file.

## Media

88 files by extension, 88 distinct referenced paths, 0 unreferenced files.

- .jpg · 60
- .mp4 · 28

## Briefs

- campaign_01 → ikea.md
- campaign_02 → target.md
- campaign_03 → starbucks.md
- campaign_04 → cadbury.md
- campaign_05 → postman.md
- campaign_06 → att.md
- campaign_07 → dailyobjects.md
- campaign_08 → apple.md
- campaign_09 → samsung.md
- campaign_10 → nvidia.md
- campaign_11 → barnes-and-noble.md
- campaign_12 → ramp.md
- campaign_13 → fanout.md
- campaign_14 → draftkings.md
- campaign_15 → red-bull.md
- campaign_16 → amul.md
- campaign_17 → renault.md
- campaign_18 → amazon.md
- campaign_19 → flipkart.md
- campaign_20 → nike.md
- campaign_21 → puma.md
- campaign_22 → chagee.md
- campaign_23 → stripe.md
- campaign_24 → lovable.md
- campaign_25 → jbl.md
- campaign_26 → bose.md
- campaign_27 → hersheys.md
- campaign_28 → linkedin.md
- campaign_29 → cursor.md
- campaign_30 → github.md

## Tables

### CSV · marketing_requests (500 rows)

Key: case_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| case_id | text | 0 | 0 | 0 |
| campaign_id | text | 0 | 0 | 470 |
| question | text | 0 | 0 | — |
| as_of | text | 0 | 0 | — |
| decision_deadline | text | 0 | 0 | — |
| budget_usd | text | 0 | 0 | — |
| objective | text | 0 | 0 | — |
| success_event | text | 0 | 0 | — |
| outcome_value_usd | text | 0 | 464 | — |
| incentive_cost_usd | text | 0 | 490 | — |
| secondary_metric | text | 0 | 0 | — |
| secondary_operator | text | 0 | 0 | — |
| secondary_limit_pct | text | 0 | 0 | — |

### CSV · output (0 rows)

Key: case_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| case_id | text | 0 | 0 | 0 |
| allocations_json | text | 0 | 0 | — |
| unallocated_budget_usd | text | 0 | 0 | — |
| decision_metrics_json | text | 0 | 0 | — |
| creative_recommendations_json | text | 0 | 0 | — |
| comparisons_json | text | 0 | 0 | — |
| evidence_refs_json | text | 0 | 0 | — |
| rationale | text | 0 | 0 | — |

### CSV · sample_marketing_requests (37 rows)

Key: case_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| case_id | text | 0 | 0 | 0 |
| campaign_id | text | 0 | 0 | 7 |
| question | text | 0 | 0 | — |
| as_of | text | 0 | 0 | — |
| decision_deadline | text | 0 | 0 | — |
| budget_usd | text | 0 | 0 | — |
| objective | text | 0 | 0 | — |
| success_event | text | 0 | 0 | — |
| outcome_value_usd | text | 0 | 35 | — |
| incentive_cost_usd | text | 0 | 37 | — |
| secondary_metric | text | 0 | 0 | — |
| secondary_operator | text | 0 | 0 | — |
| secondary_limit_pct | text | 0 | 0 | — |

### CSV · sample_output (37 rows)

Key: case_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| case_id | text | 0 | 0 | 0 |
| allocations_json | text | 0 | 0 | — |
| unallocated_budget_usd | text | 0 | 0 | — |
| decision_metrics_json | text | 0 | 0 | — |
| creative_recommendations_json | text | 0 | 0 | — |
| comparisons_json | text | 0 | 0 | — |
| evidence_refs_json | text | 0 | 0 | — |
| rationale | text | 0 | 0 | — |

### ab_tests.sqlite · ab_tests (210 rows)

Key: comparison_id, arm_id, delivery_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| comparison_id | TEXT | 0 | 0 | 112 |
| arm_id | TEXT | 0 | 0 | 208 |
| delivery_id | TEXT | 0 | 0 | 0 |
| assignment_method | TEXT | 0 | 0 | — |
| changed_element | TEXT | 0 | 0 | — |
| held_fixed | TEXT | 0 | 0 | — |
| reported_on | TEXT | 0 | 0 | — |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE "ab_tests" (
        comparison_id TEXT NOT NULL,
        arm_id TEXT NOT NULL,
        delivery_id TEXT NOT NULL,
        assignment_method TEXT NOT NULL,
        changed_element TEXT NOT NULL,
        held_fixed TEXT NOT NULL,
        reported_on TEXT NOT NULL,
        PRIMARY KEY (comparison_id,arm_id,delivery_id)
    )
```
</details>

### ad_limits.sqlite · ad_limits (792 rows)

Key: limit_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| limit_id | TEXT | 0 | 0 | 0 |
| scope_id | TEXT | 0 | 0 | 468 |
| ad_id | TEXT | 0 | 0 | 698 |
| max_spend_usd | REAL | 0 | 0 | — |
| remaining_capacity | INTEGER | 774 | 0 | — |
| effective_on | TEXT | 0 | 0 | — |
| reported_on | TEXT | 0 | 0 | — |
| reason | TEXT | 0 | 0 | — |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE ad_limits (
        limit_id TEXT PRIMARY KEY NOT NULL,
        scope_id TEXT NOT NULL,
        ad_id TEXT NOT NULL,
        max_spend_usd REAL CHECK (max_spend_usd >= 0),
        remaining_capacity INTEGER CHECK (remaining_capacity >= 0),
        effective_on TEXT NOT NULL,
        reported_on TEXT NOT NULL,
        reason TEXT NOT NULL,
        CHECK (max_spend_usd IS NOT NULL OR remaining_capacity IS NOT NULL)
    )
```
</details>

### ads.sqlite · ads (221 rows)

Key: ad_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| ad_id | TEXT | 0 | 0 | 0 |
| campaign_id | TEXT | 0 | 0 | 191 |
| ad_copy | TEXT | 3 | 0 | — |
| cta | TEXT | 18 | 0 | — |
| media_path | TEXT | 0 | 8 | — |
| ad_source | TEXT | 0 | 0 | — |
| brand | TEXT | 0 | 0 | — |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE "ads" (
            ad_id TEXT PRIMARY KEY NOT NULL,
            campaign_id TEXT NOT NULL,
            ad_copy TEXT,
            cta TEXT,
            media_path TEXT NOT NULL DEFAULT '',
            ad_source TEXT NOT NULL CHECK (ad_source IN ('campaign','peer')),
            brand TEXT NOT NULL,
            UNIQUE (campaign_id, ad_id)
        )
```
</details>

### case_scopes.sqlite · case_scopes (1239 rows)

Key: scope_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| scope_id | TEXT | 0 | 0 | 0 |
| case_id | TEXT | 45 | 0 | 657 |
| country | TEXT | 0 | 0 | — |
| region | TEXT | 0 | 0 | — |
| audience | TEXT | 0 | 0 | — |
| platform | TEXT | 0 | 0 | — |
| channel | TEXT | 0 | 0 | — |
| device | TEXT | 0 | 0 | — |
| os | TEXT | 0 | 0 | — |
| language | TEXT | 2 | 0 | — |
| age_band | TEXT | 0 | 0 | — |
| eligible | INTEGER | 45 | 0 | — |
| max_spend_usd | REAL | 593 | 0 | — |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE case_scopes (
        scope_id TEXT PRIMARY KEY NOT NULL,
        case_id TEXT,
        country TEXT NOT NULL,
        region TEXT,
        audience TEXT NOT NULL,
        platform TEXT NOT NULL,
        channel TEXT NOT NULL,
        device TEXT,
        os TEXT,
        language TEXT,
        age_band TEXT,
        eligible INTEGER CHECK (eligible IN (0,1)),
        max_spend_usd REAL CHECK (max_spend_usd >= 0),
        CHECK (case_id IS NOT NULL AND eligible IS NOT NULL
            OR case_id IS NULL AND eligible IS NULL AND max_spend_usd IS NULL)
    )
```
</details>

### delivery_report.sqlite · delivery_report (2155 rows)

Key: delivery_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| delivery_id | TEXT | 0 | 0 | 0 |
| scope_id | TEXT | 0 | 0 | 919 |
| delivery_date | TEXT | 0 | 0 | — |
| impressions | INTEGER | 0 | 0 | — |
| clicks | INTEGER | 0 | 0 | — |
| interactions | INTEGER | 0 | 0 | — |
| video_starts | INTEGER | 1252 | 0 | — |
| spend_usd | REAL | 0 | 0 | — |
| ad_id | TEXT | 0 | 0 | 1934 |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE delivery_report (
        delivery_id TEXT PRIMARY KEY NOT NULL,
        scope_id TEXT NOT NULL,
        delivery_date TEXT NOT NULL,
        impressions INTEGER NOT NULL CHECK (impressions >= 0),
        clicks INTEGER NOT NULL CHECK (clicks >= 0),
        interactions INTEGER CHECK (interactions >= 0),
        video_starts INTEGER CHECK (video_starts >= 0),
        spend_usd REAL NOT NULL CHECK (spend_usd >= 0),
        ad_id TEXT NOT NULL
    )
```
</details>

### outcome_reports.sqlite · outcome_reports (4571 rows)

Key: report_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| report_id | TEXT | 0 | 0 | 0 |
| delivery_id | TEXT | 0 | 0 | 2416 |
| event | TEXT | 0 | 0 | — |
| stage | TEXT | 0 | 0 | — |
| count | INTEGER | 62 | 0 | — |
| reported_on | TEXT | 0 | 0 | — |
| settles_on | TEXT | 4509 | 0 | — |
| measurement_definition | TEXT | 4049 | 0 | — |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE outcome_reports (
        report_id TEXT PRIMARY KEY NOT NULL,
        delivery_id TEXT NOT NULL,
        event TEXT NOT NULL,
        stage TEXT NOT NULL CHECK (stage IN ('funnel','outcome')),
        count INTEGER CHECK (count >= 0),
        reported_on TEXT NOT NULL,
        settles_on TEXT,
        measurement_definition TEXT,
        CHECK (settles_on IS NULL OR (count IS NULL AND settles_on >= reported_on)),
        UNIQUE (delivery_id,event,reported_on)
    )
```
</details>

### secondary_reports.sqlite · secondary_reports (2193 rows)

Key: report_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| report_id | TEXT | 0 | 0 | 0 |
| delivery_id | TEXT | 0 | 0 | 97 |
| metric | TEXT | 0 | 0 | — |
| numerator | INTEGER | 77 | 0 | — |
| denominator | INTEGER | 0 | 0 | — |
| window_days | INTEGER | 0 | 0 | — |
| reported_on | TEXT | 0 | 0 | — |
| settles_on | TEXT | 2116 | 0 | — |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE secondary_reports (
        report_id TEXT PRIMARY KEY NOT NULL,
        delivery_id TEXT NOT NULL,
        metric TEXT NOT NULL,
        numerator INTEGER CHECK (numerator BETWEEN 0 AND denominator),
        denominator INTEGER CHECK (denominator >= 0),
        window_days INTEGER NOT NULL CHECK (window_days >= 0),
        reported_on TEXT NOT NULL,
        settles_on TEXT,
        CHECK (numerator IS NULL OR denominator IS NOT NULL),
        CHECK (settles_on IS NULL OR (numerator IS NULL AND settles_on >= reported_on)),
        UNIQUE (delivery_id,metric,reported_on)
    )
```
</details>

### video_segment_metrics.sqlite · video_segment_metrics (594 rows)

Key: segment_report_id. Duplicate keys: 0.

| Column | Type | NULL | Blank | Repeated ID rows |
|---|---|---:|---:|---:|
| segment_report_id | TEXT | 0 | 0 | 0 |
| delivery_id | TEXT | 0 | 0 | 324 |
| segment_start_ms | INTEGER | 0 | 0 | — |
| segment_end_ms | INTEGER | 0 | 0 | — |
| playbacks_at_start | INTEGER | 0 | 0 | — |
| playbacks_at_end | INTEGER | 0 | 0 | — |
| cta_clicks | INTEGER | 0 | 0 | — |
| reported_on | TEXT | 0 | 0 | — |

<details><summary>Constraints and schema</summary>

```sql
CREATE TABLE video_segment_metrics (
        segment_report_id TEXT PRIMARY KEY NOT NULL,
        delivery_id TEXT NOT NULL,
        segment_start_ms INTEGER NOT NULL CHECK (segment_start_ms >= 0),
        segment_end_ms INTEGER NOT NULL CHECK (segment_end_ms > segment_start_ms),
        playbacks_at_start INTEGER NOT NULL CHECK (playbacks_at_start >= 0),
        playbacks_at_end INTEGER NOT NULL CHECK (playbacks_at_end BETWEEN 0 AND playbacks_at_start),
        cta_clicks INTEGER CHECK (cta_clicks >= 0),
        reported_on TEXT NOT NULL
    )
```
</details>
