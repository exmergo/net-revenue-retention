"""The Scope probes of Phase 2: aggregate-only SQL, one question per statement.

Every statement runs through ``dex explore query`` (the PII firewall and the exploration cache)
and directly on DuckDB in the tests. They return counts, rates and category tallies only, never a
row of a source table. The joins follow the normalization rules of
``docs/requests/001-raw-sources.md``, which is why Dex's name- and overlap-based inference finds
none of them: every cross-source key needs a rule before it matches.

Dex refuses recursive CTEs and ``unnest(string_split(...))``, so the parent chain is walked to a
fixed depth and comma lists are split by position; a probe in each group proves the depth and
width are enough.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Probe:
    name: str
    question: str
    sql: str


@dataclass(frozen=True)
class ProbeGroup:
    slug: str
    title: str
    probes: tuple[Probe, ...]


def norm_domain(expr: str) -> str:
    """``policy.normalize_domain``: lowercase; strip scheme, ``www.`` and any path."""
    return (
        "nullif(trim(split_part(regexp_replace(regexp_replace(lower(trim("
        + expr
        + ")), '^https?://', ''), '^www\\.', ''), '/', 1)), '')"
    )


LEGAL = "inc|incorporated|ltd|limited|llc|gmbh|ag|corp|corporation|co|plc|sa|sas|bv"


def norm_name(expr: str) -> str:
    """``names.normalize_company_name``: the documented company-name rule."""
    return (
        "regexp_replace(regexp_replace(trim(regexp_replace(replace(lower("
        + expr
        + "), '&', ' and '), '[^a-z0-9]+', ' ', 'g')), '\\bb v\\b', 'bv', 'g'), "
        f"'( ({LEGAL}))+$', '')"
    )


def digits(expr: str) -> str:
    return (
        f"try_cast(nullif(regexp_replace(CAST({expr} AS VARCHAR), '\\D', '', 'g'), '') AS BIGINT)"
    )


IS_TEST = "(lower(trim(c.email)) LIKE '%@choam.ai' OR lower(trim(c.email)) LIKE 'test+%')"

# The parent chain is walked this many hops; `hubspot_chain_depth` proves it is enough.
DEPTH = 4

HUBSPOT = f"""
hs AS (
    SELECT CAST("Record ID" AS BIGINT) AS id,
           CAST(nullif(trim("Parent Company ID"), '') AS BIGINT) AS parent_id,
           {norm_domain('"Company Domain Name"')} AS domain,
           {norm_name('"Company name"')} AS nname,
           lower(trim("Lifecycle Stage")) AS lifecycle
    FROM raw.hubspot_companies
),
hs_fold AS (
    SELECT CAST(source_key AS BIGINT) AS id, CAST(hubspot_company_id AS BIGINT) AS cid
    FROM seeds.account_overrides WHERE source = 'hubspot_company'
),
canon AS (
    SELECT hs.id, coalesce(hs_fold.cid, hs.id) AS cid FROM hs LEFT JOIN hs_fold USING (id)
),
hs_step AS (
    SELECT canon.cid AS id, p.cid AS up
    FROM canon JOIN hs ON hs.id = canon.cid LEFT JOIN canon p ON p.id = hs.parent_id
    WHERE canon.id = canon.cid
),
hs_top AS (
    SELECT c.id,
           coalesce(s{DEPTH}.up, s3.up, s2.up, s1.up, s0.up, c.cid) AS parent,
           (s0.up IS NOT NULL)::INT + (s1.up IS NOT NULL)::INT + (s2.up IS NOT NULL)::INT
             + (s3.up IS NOT NULL)::INT + (s{DEPTH}.up IS NOT NULL)::INT AS depth
    FROM canon c
    JOIN hs_step s0 ON s0.id = c.cid
    LEFT JOIN hs_step s1 ON s1.id = s0.up
    LEFT JOIN hs_step s2 ON s2.id = s1.up
    LEFT JOIN hs_step s3 ON s3.id = s2.up
    LEFT JOIN hs_step s{DEPTH} ON s{DEPTH}.id = s3.up
)"""

SPINE = f"""
WITH {HUBSPOT},
dom AS (SELECT domain, any_value(id) AS id FROM hs WHERE domain IS NOT NULL
        GROUP BY domain HAVING count(*) = 1),
dom_multi AS (SELECT domain FROM hs WHERE domain IS NOT NULL GROUP BY domain HAVING count(*) > 1),
ovr AS (SELECT source_key, CAST(hubspot_company_id AS BIGINT) AS cid
        FROM seeds.account_overrides WHERE source = 'stripe_customer'),
cust AS (
    SELECT c.id, {IS_TEST} AS is_test,
           {digits("struct_extract(c.metadata, 'hubspot_id')")} AS k1, {digits("struct_extract(c.metadata, 'hs_company')")} AS k2,
           {digits("struct_extract(c.metadata, 'crm_id')")} AS k3,
           split_part(lower(trim(c.email)), '@', 2) AS edomain
    FROM raw.stripe_customers c
),
resolved AS (
    SELECT cust.*, coalesce(h1.id, h2.id, h3.id) AS by_meta, dom.id AS by_domain,
           ovr.cid AS by_override,
           (k1 IS NOT NULL OR k2 IS NOT NULL OR k3 IS NOT NULL) AS has_key,
           dm.domain IS NOT NULL AS domain_ambiguous
    FROM cust
    LEFT JOIN dom_multi dm ON dm.domain = cust.edomain
    LEFT JOIN hs h1 ON h1.id = cust.k1
    LEFT JOIN hs h2 ON h2.id = cust.k2
    LEFT JOIN hs h3 ON h3.id = cust.k3
    LEFT JOIN dom ON dom.domain = cust.edomain
    LEFT JOIN ovr ON ovr.source_key = cust.id
),
spine AS (
    SELECT r.*, CASE WHEN by_meta IS NOT NULL THEN 'metadata'
                     WHEN by_domain IS NOT NULL THEN 'domain'
                     WHEN by_override IS NOT NULL THEN 'override' END AS rule,
           canon.cid AS company, hs_top.parent
    FROM resolved r
    LEFT JOIN canon ON canon.id = coalesce(r.by_meta, r.by_domain, r.by_override)
    LEFT JOIN hs_top ON hs_top.id = canon.cid
    WHERE NOT r.is_test
)"""

WORKSPACES = """
WITH meta AS (
    SELECT c.id, struct_extract(c.metadata, 'workspace_id') AS raw_ws FROM raw.stripe_customers c
    WHERE struct_extract(c.metadata, 'workspace_id') IS NOT NULL
),
ws AS (
    SELECT id AS customer, lower(replace(trim(split_part(raw_ws, ',', 1)), '-', '_')) AS ws FROM meta
    UNION ALL SELECT id, lower(replace(trim(split_part(raw_ws, ',', 2)), '-', '_')) FROM meta
    UNION ALL SELECT id, lower(replace(trim(split_part(raw_ws, ',', 3)), '-', '_')) FROM meta
    UNION ALL SELECT id, lower(replace(trim(split_part(raw_ws, ',', 4)), '-', '_')) FROM meta
),
ws_map AS (SELECT DISTINCT customer, ws FROM ws WHERE ws <> ''),
usage AS (
    SELECT u.workspace_id AS ws, u.credit_type, CAST(u.credits AS BIGINT) AS credits
    FROM raw.usage_daily u
)"""

RESELLER_NAMES = f"""
WITH {HUBSPOT},
by_name AS (
    SELECT hs.nname, count(DISTINCT hs_top.parent) AS parents
    FROM hs JOIN hs_top ON hs_top.id = hs.id WHERE hs.lifecycle <> 'partner' GROUP BY hs.nname
),
lines AS (
    SELECT 'fremen' AS reseller, "Endkunde" AS raw_name FROM raw.reseller_fremen
    UNION ALL SELECT 'guild', "Customer" FROM raw.reseller_guild
    UNION ALL SELECT 'spacing', end_customer FROM raw.reseller_spacing
),
names AS (
    SELECT reseller, raw_name, {norm_name("raw_name")} AS nname, count(*) AS line_count
    FROM lines WHERE raw_name IS NOT NULL GROUP BY ALL
),
mapped AS (
    SELECT n.*, coalesce(b.parents, 0) AS parents, o.source_key IS NOT NULL AS has_override,
           CASE WHEN b.parents = 1 THEN 'name'
                WHEN o.source_key IS NOT NULL THEN 'override'
                ELSE 'placeholder' END AS rule
    FROM names n
    LEFT JOIN by_name b USING (nname)
    LEFT JOIN seeds.account_overrides o
           ON o.source = 'reseller_customer' AND o.source_key = n.reseller || '|' || n.raw_name
)"""

MONTH_OF_FILE = "regexp_extract(_source_file, '(\\d{4}-\\d{2})', 1)"

GROUPS: tuple[ProbeGroup, ...] = (
    ProbeGroup(
        "stripe-to-hubspot",
        "Stripe customer → HubSpot company → parent account",
        (
            Probe(
                "spine_rule_coverage",
                "Which spine rule resolves each non-test Stripe customer (metadata key, email "
                "domain, reviewed override), and how many stay unresolved?",
                SPINE
                + """
SELECT count(*) AS customers,
       count(*) FILTER (WHERE rule = 'metadata') AS by_metadata,
       count(*) FILTER (WHERE rule = 'domain') AS by_domain,
       count(*) FILTER (WHERE rule = 'override') AS by_override,
       count(*) FILTER (WHERE rule IS NULL) AS unresolved,
       round(count(*) FILTER (WHERE rule IS NULL) / count(*), 4) AS unresolved_rate
FROM spine""",
            ),
            Probe(
                "metadata_key_orphans",
                "How many non-test customers carry a HubSpot id in metadata, and how many of "
                "those ids are not a HubSpot Record ID (orphans)?",
                SPINE
                + """
SELECT count(*) FILTER (WHERE has_key) AS with_metadata_key,
       count(*) FILTER (WHERE has_key AND by_meta IS NULL) AS orphan_metadata_key,
       round(count(*) FILTER (WHERE has_key AND by_meta IS NULL)
             / count(*) FILTER (WHERE has_key), 4) AS orphan_rate,
       count(*) FILTER (WHERE NOT has_key) AS without_metadata_key
FROM spine""",
            ),
            Probe(
                "metadata_key_spelling",
                "Which metadata key carries the HubSpot id, and how often is it prefixed or "
                "otherwise not plain digits?",
                """
SELECT count(struct_extract(c.metadata, 'hubspot_id')) AS hubspot_id,
       count(struct_extract(c.metadata, 'hs_company')) AS hs_company,
       count(struct_extract(c.metadata, 'crm_id')) AS crm_id,
       count(*) FILTER (WHERE regexp_matches(coalesce(CAST(struct_extract(c.metadata, 'hubspot_id') AS VARCHAR),
           CAST(struct_extract(c.metadata, 'hs_company') AS VARCHAR), CAST(struct_extract(c.metadata, 'crm_id') AS VARCHAR)), '\\D'))
           AS not_plain_digits,
       count(*) FILTER (WHERE struct_extract(c.metadata, 'hubspot_id') IS NULL AND struct_extract(c.metadata, 'hs_company') IS NULL
           AND struct_extract(c.metadata, 'crm_id') IS NULL) AS no_key
FROM raw.stripe_customers c""",
            ),
            Probe(
                "email_domain_match",
                "Among non-test customers the metadata keys leave unresolved, how many email "
                "domains match exactly one HubSpot domain, several, or none?",
                SPINE
                + """
SELECT count(*) AS left_after_metadata,
       count(*) FILTER (WHERE by_domain IS NOT NULL) AS unique_domain_match,
       count(*) FILTER (WHERE domain_ambiguous) AS ambiguous_domain,
       count(*) FILTER (WHERE by_domain IS NULL AND NOT domain_ambiguous) AS no_domain_match
FROM spine WHERE by_meta IS NULL""",
            ),
            Probe(
                "paying_customers",
                "How many non-test customers ever paid an invoice, and how many only ever "
                "trialled (never in any ARR)?",
                SPINE
                + """,
paid AS (SELECT DISTINCT customer FROM raw.stripe_invoices WHERE status = 'paid' AND total > 0)
SELECT count(*) AS customers, count(paid.customer) AS paying,
       count(*) - count(paid.customer) AS never_paid,
       count(DISTINCT spine.parent) FILTER (WHERE paid.customer IS NOT NULL) AS paying_parents
FROM spine LEFT JOIN paid ON paid.customer = spine.id""",
            ),
            Probe(
                "duplicate_customers",
                "How many canonical HubSpot companies have more than one non-test Stripe "
                "customer (duplicate customers to merge)?",
                SPINE
                + """
SELECT count(*) FILTER (WHERE n > 1) AS companies_with_multiple_customers,
       count(*) AS companies
FROM (SELECT company, count(*) AS n FROM spine WHERE company IS NOT NULL GROUP BY company)""",
            ),
            Probe(
                "parent_rollup",
                "How many parent accounts do the non-test Stripe customers roll up to, and how "
                "many parents hold several customers (consolidations, subsidiaries)?",
                SPINE
                + """
SELECT count(*) FILTER (WHERE n > 1) AS parents_with_multiple_customers,
       count(*) AS parents, sum(n) AS customers
FROM (SELECT parent, count(*) AS n FROM spine WHERE parent IS NOT NULL GROUP BY parent)""",
            ),
        ),
    ),
    ProbeGroup(
        "hubspot-records",
        "HubSpot companies, the parent chain and deals",
        (
            Probe(
                "hubspot_duplicate_records",
                "How many HubSpot company records share a normalized domain or name with "
                "another record, and how many does the reviewed seed hs_fold?",
                f"WITH {HUBSPOT},"
                + """
by_domain AS (SELECT domain, count(*) AS n FROM hs WHERE domain IS NOT NULL GROUP BY domain),
by_nname AS (SELECT nname, count(*) AS n FROM hs GROUP BY nname),
folded AS (SELECT count(*) AS folded_by_override FROM hs_fold),
recs AS (
    SELECT count(*) AS companies,
           count(*) FILTER (WHERE d.n > 1) AS records_sharing_domain,
           count(*) FILTER (WHERE nm.n > 1) AS records_sharing_name,
           count(*) FILTER (WHERE hs.domain IS NULL) AS without_domain
    FROM hs LEFT JOIN by_domain d USING (domain) LEFT JOIN by_nname nm USING (nname)
)
SELECT companies, records_sharing_domain, records_sharing_name, folded_by_override,
       without_domain
FROM recs CROSS JOIN folded""",
            ),
            Probe(
                "hubspot_domain_spelling",
                "How are HubSpot domains spelled before normalization?",
                """
SELECT count(*) FILTER (WHERE regexp_matches("Company Domain Name", '^https?://'))
           AS with_scheme,
       count(*) FILTER (WHERE regexp_matches(lower("Company Domain Name"), '^(https?://)?www\\.'))
           AS with_www,
       count(*) FILTER (WHERE regexp_matches("Company Domain Name", '[A-Z]')) AS upper_case,
       count(*) FILTER (WHERE regexp_matches("Company Domain Name", '/$')) AS trailing_slash
FROM raw.hubspot_companies""",
            ),
            Probe(
                "hubspot_chain_depth",
                f"How deep is the canonical Parent Company ID chain (walked {DEPTH} hops), "
                "and how many parent ids point at no record?",
                f"WITH {HUBSPOT},"
                + """
links AS (
    SELECT count(*) FILTER (WHERE c.parent_id IS NOT NULL) AS with_parent_id,
           count(*) FILTER (WHERE c.parent_id IS NOT NULL AND p.id IS NULL) AS orphan_parent_id
    FROM hs c LEFT JOIN hs p ON p.id = c.parent_id
),
walk AS (
    SELECT max(t.depth) AS max_depth,
           count(*) FILTER (WHERE s.up IS NOT NULL) AS chain_deeper_than_walk,
           count(DISTINCT t.parent) AS parent_accounts_in_hubspot
    FROM hs_top t LEFT JOIN hs_step s ON s.id = t.parent
)
SELECT * FROM links CROSS JOIN walk""",
            ),
            Probe(
                "hubspot_segment_spelling",
                "How many raw spellings does the free-text Segment have, per normalized bucket?",
                """
WITH s AS (SELECT lower(trim("Segment")) AS v, "Segment" AS raw FROM raw.hubspot_companies)
SELECT CASE WHEN v IS NULL OR v = '' THEN 'Unknown'
            WHEN v LIKE 'ent%' THEN 'Enterprise'
            WHEN v IN ('mm', 'mid-market', 'mid market', 'midmarket') THEN 'Mid-Market'
            WHEN v IN ('smb', 'small business') THEN 'SMB'
            WHEN v = 'partner' THEN 'Partner' ELSE 'Unknown' END AS bucket,
       count(DISTINCT raw) AS raw_spellings, count(*) AS companies
FROM s GROUP BY bucket ORDER BY bucket""",
            ),
            Probe(
                "hubspot_deal_flags",
                "How completely are the deal flags filled, and do deals point at known companies?",
                """
SELECT count(*) AS deals,
       count(*) FILTER (WHERE "Deal Stage" ILIKE '%lost%') AS lost,
       count(*) FILTER (WHERE nullif(trim("Is design partner"), '') IS NULL) AS design_partner_blank,
       count(*) FILTER (WHERE nullif(trim("Pilot"), '') IS NULL) AS pilot_blank,
       count(*) FILTER (WHERE nullif(trim("Reseller"), '') IS NULL) AS reseller_blank,
       count(*) FILTER (WHERE CAST("Associated Company IDs" AS BIGINT) NOT IN
           (SELECT CAST("Record ID" AS BIGINT) FROM raw.hubspot_companies)) AS orphan_company
FROM raw.hubspot_deals""",
            ),
        ),
    ),
    ProbeGroup(
        "usage-to-stripe",
        "Usage workspace → Stripe customer, and the late rows",
        (
            Probe(
                "workspace_list_width",
                "How are workspace ids spelled in Stripe metadata (prefix, case, comma lists), "
                "and is a 4-way split wide enough?",
                """
SELECT count(struct_extract(c.metadata, 'workspace_id')) AS customers_with_workspace,
       count(*) FILTER (WHERE struct_extract(c.metadata, 'workspace_id') LIKE '%,%') AS comma_lists,
       count(*) FILTER (WHERE struct_extract(c.metadata, 'workspace_id') LIKE '%WS-%') AS upper_dash_form,
       max(length(struct_extract(c.metadata, 'workspace_id')) - length(replace(struct_extract(c.metadata, 'workspace_id'), ',', '')))
           + 1 AS max_workspaces_per_customer
FROM raw.stripe_customers c""",
            ),
            Probe(
                "workspace_join",
                "How many metered workspaces, rows and billable credits match a Stripe customer?",
                WORKSPACES
                + """
SELECT count(DISTINCT u.ws) AS workspaces,
       count(DISTINCT u.ws) FILTER (WHERE m.customer IS NOT NULL) AS matched_workspaces,
       count(DISTINCT u.ws) FILTER (WHERE m.customer IS NULL) AS unmatched_workspaces,
       round(count(*) FILTER (WHERE m.customer IS NULL) / count(*), 4) AS unmatched_row_rate,
       round(sum(u.credits) FILTER (WHERE m.customer IS NULL AND u.credit_type = 'billable')
             / sum(u.credits) FILTER (WHERE u.credit_type = 'billable'), 4)
           AS unmatched_billable_credit_share
FROM usage u LEFT JOIN ws_map m ON m.ws = u.ws""",
            ),
            Probe(
                "workspace_fanout",
                "Does any workspace map to more than one Stripe customer, and how many "
                "metadata workspaces never meter?",
                WORKSPACES
                + """
,
per_ws AS (SELECT ws, count(*) AS customers FROM ws_map GROUP BY ws),
metered AS (SELECT DISTINCT ws FROM usage)
SELECT count(*) FILTER (WHERE p.customers > 1) AS workspaces_on_several_customers,
       count(*) FILTER (WHERE m.ws IS NULL) AS silent_workspaces,
       count(*) AS mapped_workspaces
FROM per_ws p LEFT JOIN metered m USING (ws)""",
            ),
            Probe(
                "usage_late_rows",
                "How many metering rows land in a later month's file than their event date, "
                "and how late?",
                f"""
SELECT count(*) AS rows,
       count(*) FILTER (WHERE strftime(CAST(event_date AS DATE), '%Y-%m') < {MONTH_OF_FILE})
           AS late_rows,
       round(count(*) FILTER (WHERE strftime(CAST(event_date AS DATE), '%Y-%m')
             < {MONTH_OF_FILE}) / count(*), 4) AS late_row_rate,
       count(*) FILTER (WHERE strftime(CAST(event_date AS DATE), '%Y-%m') > {MONTH_OF_FILE})
           AS early_rows,
       max(date_diff('day', CAST(event_date AS DATE), CAST(ingested_at AS TIMESTAMP)))
           AS max_days_late
FROM raw.usage_daily""",
            ),
            Probe(
                "usage_grain",
                "Is usage one row per workspace × event date × credit type?",
                """
SELECT count(*) AS rows,
       count(DISTINCT (workspace_id, event_date, credit_type)) AS distinct_keys,
       count(*) - count(DISTINCT (workspace_id, event_date, credit_type)) AS duplicate_rows
FROM raw.usage_daily""",
            ),
            Probe(
                "usage_credit_types",
                "What share of metered credits is promo (excluded from usage ARR)?",
                """
SELECT credit_type, count(*) AS rows, sum(CAST(credits AS BIGINT)) AS credits,
       round(sum(CAST(credits AS BIGINT)) / sum(sum(CAST(credits AS BIGINT))) OVER (), 4)
           AS credit_share
FROM raw.usage_daily GROUP BY credit_type ORDER BY credit_type""",
            ),
        ),
    ),
    ProbeGroup(
        "resellers",
        "Reseller end customer → HubSpot company, restatements and grain",
        (
            Probe(
                "reseller_name_mapping",
                "Per reseller, how many distinct end-customer names map by normalized name, by "
                "reviewed override, or fall to the placeholder parent?",
                RESELLER_NAMES
                + """
SELECT reseller, count(*) AS names,
       count(*) FILTER (WHERE rule = 'name') AS by_name,
       count(*) FILTER (WHERE parents > 1) AS ambiguous_name,
       count(*) FILTER (WHERE rule = 'override') AS by_override,
       count(*) FILTER (WHERE rule = 'placeholder') AS unmapped,
       sum(line_count) FILTER (WHERE rule = 'placeholder') AS unmapped_lines
FROM mapped GROUP BY reseller ORDER BY reseller""",
            ),
            Probe(
                "reseller_name_match_rate",
                "Across resellers, how weak is a plain name match before the reviewed seed?",
                RESELLER_NAMES
                + """
SELECT count(*) AS names, count(*) FILTER (WHERE rule = 'name') AS by_name,
       round(count(*) FILTER (WHERE rule = 'name') / count(*), 4) AS name_match_rate,
       count(*) FILTER (WHERE rule = 'placeholder') AS unmapped
FROM mapped""",
            ),
            Probe(
                "reseller_restatements",
                "Which Spacing periods are restated, and how many lines does each version hold?",
                """
SELECT period, statement_version, count(*) AS lines
FROM raw.reseller_spacing
WHERE period IN (SELECT period FROM raw.reseller_spacing WHERE statement_version <> '1')
GROUP BY ALL ORDER BY period, statement_version""",
            ),
            Probe(
                "reseller_grain",
                "After keeping the latest statement version, is each statement one row per "
                "period × end customer × product?",
                """
WITH f AS (SELECT "Abrechnungsmonat" AS p, "Endkunde" AS c, "Produkt" AS s FROM raw.reseller_fremen),
g AS (SELECT "Statement Period" AS p, "Customer" AS c, "Product" AS s FROM raw.reseller_guild),
sp AS (SELECT period AS p, end_customer AS c, sku AS s FROM raw.reseller_spacing r
       WHERE statement_version = (SELECT max(statement_version) FROM raw.reseller_spacing x
                                  WHERE x.period = r.period))
SELECT 'fremen' AS reseller, count(*) AS lines, count(DISTINCT (p, c, s)) AS distinct_keys FROM f
UNION ALL SELECT 'guild', count(*), count(DISTINCT (p, c, s)) FROM g
UNION ALL SELECT 'spacing', count(*), count(DISTINCT (p, c, s)) FROM sp
ORDER BY reseller""",
            ),
            Probe(
                "reseller_number_formats",
                "How are amounts and periods written in each statement?",
                """
SELECT (SELECT count(*) FROM raw.reseller_fremen WHERE "Betrag brutto (EUR)" LIKE '%,%')
           AS fremen_decimal_comma,
       (SELECT count(*) FROM raw.reseller_fremen WHERE "Betrag brutto (EUR)" LIKE '%.%,%')
           AS fremen_thousands_dot,
       (SELECT count(*) FROM raw.reseller_guild WHERE "Gross (GBP)" LIKE '%,%')
           AS guild_thousands_comma,
       (SELECT count(*) FROM raw.reseller_guild
        WHERE NOT regexp_matches("Statement Period", '^[A-Z][a-z]{2} \\d{4}$'))
           AS guild_period_not_mon_yyyy,
       (SELECT count(*) FROM raw.reseller_fremen
        WHERE NOT regexp_matches("Abrechnungsmonat", '^\\d{2}/\\d{4}$')) AS fremen_period_not_mm_yyyy""",
            ),
        ),
    ),
    ProbeGroup(
        "stripe-grain",
        "Stripe billing grain: invoice lines, subscription items, dunning",
        (
            Probe(
                "stripe_internal_keys",
                "Do Stripe's own foreign keys (named without _id, so Dex infers none of them) "
                "all resolve?",
                """
SELECT (SELECT count(*) FROM raw.stripe_subscriptions
        WHERE customer NOT IN (SELECT id FROM raw.stripe_customers)) AS subscription_customer,
       (SELECT count(*) FROM raw.stripe_subscription_items
        WHERE subscription NOT IN (SELECT id FROM raw.stripe_subscriptions)) AS item_subscription,
       (SELECT count(*) FROM raw.stripe_subscription_items
        WHERE price NOT IN (SELECT id FROM raw.stripe_prices)) AS item_price,
       (SELECT count(*) FROM raw.stripe_invoices
        WHERE customer NOT IN (SELECT id FROM raw.stripe_customers)) AS invoice_customer,
       (SELECT count(*) FROM raw.stripe_invoice_lines
        WHERE invoice NOT IN (SELECT id FROM raw.stripe_invoices)) AS line_invoice,
       (SELECT count(*) FROM raw.stripe_invoice_lines
        WHERE subscription IS NOT NULL
          AND subscription NOT IN (SELECT id FROM raw.stripe_subscriptions)) AS line_subscription,
       (SELECT count(*) FROM raw.stripe_credit_notes
        WHERE invoice NOT IN (SELECT id FROM raw.stripe_invoices)) AS credit_note_invoice""",
            ),
            Probe(
                "invoice_line_kinds",
                "What kinds of invoice lines are there, on which invoice statuses?",
                """
SELECT CASE WHEN l.subscription IS NOT NULL THEN 'subscription'
            WHEN l.price IS NULL THEN 'manual'
            ELSE 'metered_overage' END AS kind,
       i.status, count(*) AS lines, count(DISTINCT l.invoice) AS invoices,
       count(*) FILTER (WHERE l.proration) AS prorations
FROM raw.stripe_invoice_lines l JOIN raw.stripe_invoices i ON i.id = l.invoice
GROUP BY ALL ORDER BY kind, i.status""",
            ),
            Probe(
                "invoice_line_grain",
                "Is invoice_lines unique on id, and how many lines does an invoice carry?",
                """
SELECT count(*) AS lines, count(DISTINCT id) AS distinct_ids,
       count(*) FILTER (WHERE invoice NOT IN (SELECT id FROM raw.stripe_invoices))
           AS orphan_lines,
       max(n) AS max_lines_per_invoice, round(avg(n), 2) AS avg_lines_per_invoice
FROM raw.stripe_invoice_lines
JOIN (SELECT invoice, count(*) AS n FROM raw.stripe_invoice_lines GROUP BY invoice) USING (invoice)""",
            ),
            Probe(
                "manual_invoices",
                "How many sales-led manual invoice lines are there, how many voided, and how "
                "many voided ones were re-issued?",
                """
WITH m AS (
    SELECT l.id, l.amount, struct_extract(l.period, 'start') AS ps, struct_extract(l.period, 'end') AS pe, i.customer, i.status
    FROM raw.stripe_invoice_lines l JOIN raw.stripe_invoices i ON i.id = l.invoice
    WHERE l.subscription IS NULL AND l.price IS NULL
)
SELECT count(*) AS manual_lines,
       count(*) FILTER (WHERE status = 'void') AS void_lines,
       count(*) FILTER (WHERE status = 'void' AND EXISTS (
           SELECT 1 FROM m r WHERE r.customer = m.customer AND r.status <> 'void'
             AND r.ps = m.ps AND r.pe = m.pe)) AS void_then_reissued,
       count(DISTINCT customer) AS customers
FROM m""",
            ),
            Probe(
                "subscription_item_grain",
                "How many items does a subscription carry over its life, and how many overlap "
                "on the same price?",
                """
SELECT count(*) AS items, count(DISTINCT subscription) AS subscriptions,
       max(n) AS max_items_per_subscription,
       count(*) FILTER (WHERE ended_at IS NOT NULL) AS ended_items,
       (SELECT count(*) FROM raw.stripe_subscription_items a JOIN raw.stripe_subscription_items b
          ON a.subscription = b.subscription AND a.price = b.price AND a.id < b.id
         AND a.created < coalesce(b.ended_at, 9999999999)
         AND b.created < coalesce(a.ended_at, 9999999999)) AS overlapping_same_price
FROM raw.stripe_subscription_items
JOIN (SELECT subscription, count(*) AS n FROM raw.stripe_subscription_items GROUP BY 1)
  USING (subscription)""",
            ),
            Probe(
                "subscription_states",
                "How many subscriptions are trials, discounted (100%-off coupons), annual, or "
                "cancelled for failed payment?",
                """
SELECT count(*) AS subscriptions,
       count(*) FILTER (WHERE trial_end IS NOT NULL) AS with_trial,
       count(*) FILTER (WHERE discount IS NOT NULL) AS with_discount,
       count(*) FILTER (WHERE struct_extract(struct_extract(discount, 'coupon'), 'percent_off') = 100) AS full_discount,
       count(*) FILTER (WHERE status = 'canceled') AS canceled,
       count(*) FILTER (WHERE struct_extract(cancellation_details, 'reason') = 'payment_failed') AS payment_failed
FROM raw.stripe_subscriptions""",
            ),
            Probe(
                "dunning_gaps",
                "How many cancellations are followed by a new subscription of the same customer "
                "within 30 days (dunning continuity)?",
                """
SELECT count(*) AS dunning_gaps,
       round(avg(gap_days), 1) AS avg_gap_days, max(gap_days) AS max_gap_days
FROM (
    SELECT a.id, min(b.created - a.ended_at) / 86400.0 AS gap_days
    FROM raw.stripe_subscriptions a JOIN raw.stripe_subscriptions b
      ON a.customer = b.customer AND b.id <> a.id
     AND b.created > a.ended_at AND b.created <= a.ended_at + 30 * 86400
    GROUP BY a.id
)""",
            ),
            Probe(
                "price_intervals",
                "How are prices billed (monthly, annual, one-time overage), per currency?",
                """
SELECT coalesce(struct_extract(recurring, 'interval'), 'one_time') AS interval, currency, count(*) AS prices
FROM raw.stripe_prices GROUP BY ALL ORDER BY interval, currency""",
            ),
            Probe(
                "credit_notes",
                "Which invoices do credit notes reduce, why, and how large are they against "
                "paid invoices in the same currency?",
                """
WITH kind AS (
    SELECT invoice,
           max(CASE WHEN subscription IS NOT NULL THEN 'subscription'
                    WHEN price IS NULL THEN 'manual' ELSE 'metered_overage' END) AS kind
    FROM raw.stripe_invoice_lines GROUP BY invoice
),
paid AS (SELECT currency, sum(total) AS paid FROM raw.stripe_invoices WHERE status = 'paid'
         GROUP BY currency)
SELECT k.kind, cn.reason, cn.currency, count(*) AS credit_notes,
       round(sum(cn.amount) / any_value(p.paid), 5) AS share_of_paid
FROM raw.stripe_credit_notes cn
JOIN kind k ON k.invoice = cn.invoice
JOIN paid p ON p.currency = cn.currency
GROUP BY ALL ORDER BY k.kind, cn.reason, cn.currency""",
            ),
        ),
    ),
    ProbeGroup(
        "currency-fx",
        "Currency mix and FX coverage",
        (
            Probe(
                "currency_mix",
                "How are customers, subscriptions and paid invoice amounts split by currency?",
                """
SELECT c.currency, count(DISTINCT c.id) AS customers,
       (SELECT count(*) FROM raw.stripe_subscriptions s WHERE s.currency = c.currency)
           AS subscriptions,
       (SELECT sum(total) FROM raw.stripe_invoices i
        WHERE i.currency = c.currency AND i.status = 'paid') AS paid_minor_units
FROM raw.stripe_customers c GROUP BY c.currency ORDER BY c.currency""",
            ),
            Probe(
                "currency_consistency",
                "Does every subscription and invoice use its customer's currency?",
                """
SELECT (SELECT count(*) FROM raw.stripe_subscriptions s JOIN raw.stripe_customers c
          ON c.id = s.customer WHERE s.currency <> c.currency) AS subscriptions_off_currency,
       (SELECT count(*) FROM raw.stripe_invoices i JOIN raw.stripe_customers c
          ON c.id = i.customer WHERE i.currency <> c.currency) AS invoices_off_currency,
       (SELECT count(*) FROM raw.stripe_invoices
        WHERE customer NOT IN (SELECT id FROM raw.stripe_customers)) AS orphan_invoices""",
            ),
            Probe(
                "fx_coverage",
                "Which pairs does the FX file cover, and how many weekdays have no rate? "
                "(Calendar: every metered day, Jun 2024 to Oct 2026; its span proves it is whole.)",
                """
WITH f AS (SELECT CAST(date AS DATE) AS d, currency_pair FROM raw.fx_rates),
cal AS (SELECT DISTINCT CAST(event_date AS DATE) AS d FROM raw.usage_daily),
pairs AS (SELECT DISTINCT currency_pair FROM f)
SELECT p.currency_pair,
       (SELECT count(*) FROM cal) AS calendar_days,
       (SELECT date_diff('day', min(d), max(d)) + 1 FROM cal) AS calendar_span_days,
       count(f.d) AS days_published,
       count(*) FILTER (WHERE f.d IS NULL AND dayofweek(cal.d) BETWEEN 1 AND 5) AS weekdays_missing,
       count(f.d) FILTER (WHERE dayofweek(cal.d) IN (0, 6)) AS weekend_rates
FROM pairs p CROSS JOIN cal
LEFT JOIN f ON f.d = cal.d AND f.currency_pair = p.currency_pair
GROUP BY p.currency_pair ORDER BY p.currency_pair""",
            ),
            Probe(
                "fx_month_end_gap",
                "How many month-ends have no rate on their last calendar day, so the rule falls "
                "back to an earlier published rate?",
                """
WITH f AS (SELECT CAST(date AS DATE) AS d, currency_pair FROM raw.fx_rates),
me AS (SELECT DISTINCT last_day(CAST(event_date AS DATE)) AS d FROM raw.usage_daily)
SELECT count(*) AS month_ends,
       count(*) FILTER (WHERE me.d NOT IN (SELECT d FROM f WHERE currency_pair = 'EURUSD'))
           AS eur_fallback,
       count(*) FILTER (WHERE me.d NOT IN (SELECT d FROM f WHERE currency_pair = 'GBPUSD'))
           AS gbp_fallback
FROM me""",
            ),
        ),
    ),
    ProbeGroup(
        "test-accounts",
        "Test and internal accounts",
        (
            Probe(
                "test_account_share",
                "How many Stripe customers are test or internal accounts, and how much billing "
                "do they carry?",
                f"""
SELECT count(*) AS customers, count(*) FILTER (WHERE {IS_TEST}) AS test_customers,
       round(count(*) FILTER (WHERE {IS_TEST}) / count(*), 4) AS test_customer_rate,
       (SELECT count(*) FROM raw.stripe_subscriptions s JOIN raw.stripe_customers c
          ON c.id = s.customer WHERE {IS_TEST}) AS test_subscriptions,
       (SELECT count(*) FROM raw.stripe_invoices i JOIN raw.stripe_customers c
          ON c.id = i.customer WHERE {IS_TEST}) AS test_invoices
FROM raw.stripe_customers c""",
            ),
            Probe(
                "test_account_kinds",
                "Which rule marks them: the internal domain or the test+ prefix?",
                """
SELECT count(*) FILTER (WHERE lower(trim(c.email)) LIKE '%@choam.ai') AS internal_domain,
       count(*) FILTER (WHERE lower(trim(c.email)) LIKE 'test+%') AS test_prefix,
       count(*) FILTER (WHERE lower(trim(c.email)) LIKE 'test+%@choam.ai') AS both
FROM raw.stripe_customers c""",
            ),
        ),
    ),
    ProbeGroup(
        "design-partners",
        "Design-partner agreements sheet",
        (
            Probe(
                "agreement_rows",
                "How many sheet rows are agreements, blank rows or note rows?",
                """
SELECT count(*) AS rows,
       count(*) FILTER (WHERE nullif(trim("Company"), '') IS NOT NULL
           AND nullif(trim("Start date"), '') IS NOT NULL) AS agreements,
       count(*) FILTER (WHERE nullif(trim("Company"), '') IS NULL
           AND nullif(trim("Notes"), '') IS NULL) AS blank_rows,
       count(*) FILTER (WHERE nullif(trim("Start date"), '') IS NULL
           AND (nullif(trim("Company"), '') IS NOT NULL OR nullif(trim("Notes"), '') IS NOT NULL))
           AS note_rows
FROM raw.design_partner_agreements""",
            ),
            Probe(
                "agreement_date_shapes",
                "Which date spellings does the sheet use (digits shown as 9, words as Aa), and "
                "which numeric part can exceed 12 (so is the day)?",
                """
WITH d AS (
    SELECT regexp_replace(regexp_replace(trim("Start date"), '[0-9]', '9', 'g'), '[A-Za-z]+',
               'Aa', 'g') AS date_shape,
           try_cast(regexp_extract(trim("Start date"), '^(\\d+)[/.]', 1) AS INT) AS first_part,
           try_cast(regexp_extract(trim("Start date"), '^\\d+[/.](\\d+)', 1) AS INT) AS second_part
    FROM raw.design_partner_agreements WHERE nullif(trim("Start date"), '') IS NOT NULL
)
SELECT date_shape, count(*) AS agreements,
       count(*) FILTER (WHERE first_part > 12) AS first_part_over_12,
       count(*) FILTER (WHERE second_part > 12) AS second_part_over_12
FROM d GROUP BY date_shape ORDER BY date_shape""",
            ),
            Probe(
                "agreement_free_period_shapes",
                "Which free-period spellings does the sheet use (numbers shown as N)?",
                """
SELECT regexp_replace(lower(trim("Free period")), '[0-9]+', 'N', 'g') AS free_period_shape,
       count(*) AS agreements
FROM raw.design_partner_agreements WHERE nullif(trim("Start date"), '') IS NOT NULL
GROUP BY free_period_shape ORDER BY free_period_shape""",
            ),
            Probe(
                "agreement_name_match",
                "How many agreements match exactly one HubSpot parent by normalized name?",
                f"WITH {HUBSPOT},"
                + f"""
by_name AS (SELECT hs.nname, count(DISTINCT hs_top.parent) AS parents
            FROM hs JOIN hs_top ON hs_top.id = hs.id WHERE hs.lifecycle <> 'partner' GROUP BY 1),
a AS (SELECT {norm_name('"Company"')} AS nname FROM raw.design_partner_agreements
      WHERE nullif(trim("Start date"), '') IS NOT NULL)
SELECT count(*) AS agreements,
       count(*) FILTER (WHERE b.parents = 1) AS matched_one_parent,
       count(*) FILTER (WHERE b.parents > 1) AS ambiguous,
       count(*) FILTER (WHERE b.parents IS NULL) AS unmatched
FROM a LEFT JOIN by_name b USING (nname)""",
            ),
        ),
    ),
    ProbeGroup(
        "seeds",
        "Reviewed seeds: account overrides and the plan catalogue",
        (
            Probe(
                "override_targets",
                "Per override source, how many rows are there, and do their keys and targets "
                "exist in the raw sources?",
                """
WITH o AS (SELECT source, source_key, CAST(hubspot_company_id AS BIGINT) AS target
           FROM seeds.account_overrides),
names AS (SELECT 'fremen|' || "Endkunde" AS k FROM raw.reseller_fremen
          UNION SELECT 'guild|' || "Customer" FROM raw.reseller_guild
          UNION SELECT 'spacing|' || end_customer FROM raw.reseller_spacing)
SELECT source, count(*) AS overrides,
       count(*) FILTER (WHERE target NOT IN
           (SELECT CAST("Record ID" AS BIGINT) FROM raw.hubspot_companies)) AS missing_target,
       count(*) FILTER (WHERE CASE source
           WHEN 'stripe_customer' THEN source_key NOT IN (SELECT id FROM raw.stripe_customers)
           WHEN 'hubspot_company' THEN source_key NOT IN (SELECT "Record ID" FROM raw.hubspot_companies)
           WHEN 'reseller_customer' THEN source_key NOT IN (SELECT k FROM names)
           END) AS stale_key,
       count(*) - count(DISTINCT source_key) AS duplicate_key
FROM o GROUP BY source ORDER BY source""",
            ),
            Probe(
                "plan_catalog_coverage",
                "Does the plan catalogue price every Stripe price, and only those?",
                """
SELECT (SELECT count(*) FROM raw.stripe_prices) AS stripe_prices,
       (SELECT count(*) FROM seeds.plan_catalog) AS catalog_rows,
       (SELECT count(*) FROM raw.stripe_prices
        WHERE id NOT IN (SELECT price_id FROM seeds.plan_catalog)) AS prices_not_in_catalog,
       (SELECT count(*) FROM seeds.plan_catalog
        WHERE price_id NOT IN (SELECT id FROM raw.stripe_prices)) AS catalog_not_in_stripe,
       (SELECT count(*) FROM raw.stripe_subscription_items
        WHERE price NOT IN (SELECT id FROM raw.stripe_prices)) AS items_with_unknown_price""",
            ),
        ),
    ),
)


def all_probes() -> list[tuple[ProbeGroup, Probe]]:
    return [(g, p) for g in GROUPS for p in g.probes]
