-- One row per Stripe customer (test and internal ones included, flagged). Email and name are
-- personal data: only the derived test flag and the normalized email domain leave this model.
with source as (
    select * from {{ source('raw', 'stripe_customers') }}
),

keys as (
    select
        *,
        lower(trim(email)) as email_clean,
        -- metadata HubSpot keys, digits only (the `HS-` prefix and stray characters dropped)
        nullif(regexp_replace(cast(metadata.hubspot_id as varchar), '[^0-9]', '', 'g'), '')
            as hubspot_id_digits,
        nullif(regexp_replace(cast(metadata.hs_company as varchar), '[^0-9]', '', 'g'), '')
            as hs_company_digits,
        nullif(regexp_replace(cast(metadata.crm_id as varchar), '[^0-9]', '', 'g'), '')
            as crm_id_digits
    from source
)

select
    id as stripe_customer_id,
    make_timestamp(created * 1000000) as created_at,
    lower(currency) as currency,
    (email_clean like '%@choam.ai' or email_clean like 'test+%') as is_test,
    string_split(email_clean, '@')[-1] as email_domain,
    -- leading zeros dropped so the keys compare with HubSpot Record IDs as numbers do
    cast(try_cast(hubspot_id_digits as hugeint) as varchar) as metadata_hubspot_id,
    cast(try_cast(hs_company_digits as hugeint) as varchar) as metadata_hs_company,
    cast(try_cast(crm_id_digits as hugeint) as varchar) as metadata_crm_id,
    metadata.signup_source as signup_source,
    -- workspace ids: split on ',', trimmed, lowercased, '-' -> '_'
    list_transform(
        list_filter(string_split(coalesce(metadata.workspace_id, ''), ','), lambda w: trim(w) <> ''),
        lambda w: replace(lower(trim(w)), '-', '_')
    ) as workspace_ids,
    livemode as is_livemode,
    delinquent as is_delinquent
from keys
