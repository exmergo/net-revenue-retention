# Breakdowns: who expands, and what free months and resellers do to NRR

The headline, 117.0% in October 2026, is one ratio over 208 parent accounts. This page breaks
it down three ways, each with the recipe that answers it. Every table is real output of
`uv run --frozen choam-nrr question <recipe>` on the committed sources, trimmed to fit; the
definitions behind them are in [definition.md](definition.md).

## Account-level NRR: who expands, who doesn't

`choam-nrr question accounts` classes every parent in the base by its own trailing-12-month
ratio and ranks them by **$ contribution**, current minus base ARR at M−12 rates:

```text
Account classes, 2026-10 (eligible parents, T12M at M-12 rates)
Class        Parents       Base ARR    Current ARR      $ change    NRR pts
-----------  -------  -------------  -------------  ------------  ---------
expanding        149  $1,808,905.05  $2,486,045.64   $677,140.59  +28.8 pts
stable            15    $190,439.72    $192,394.32     $1,954.60   +0.1 pts
contracting       16    $111,140.40     $68,625.69   -$42,514.71   -1.8 pts
churned           28    $237,435.00          $0.00  -$237,435.00  -10.1 pts
```

The class contributions add up to NRR − 1: +28.8 + 0.1 − 1.8 − 10.1 = +17.0 pts. Expansion is
broad (149 of 208 parents grew more than 10%), and churn is concentrated: **one account, Tleilax
Biolabs, is 4.8 of the 10.1 churn points.**

```text
Top expanders by $ contribution
Parent account            Base ARR  Current ARR   Ratio  Class        $ change   NRR pts
----------------------  ----------  -----------  ------  ---------  ----------  --------
Ixian Robotics Inc.     $34,191.72   $84,301.32  246.6%  expanding  $50,109.60  +2.1 pts
Giedi Labs LLC          $45,956.96   $72,365.68  157.5%  expanding  $26,408.72  +1.1 pts
Mordan Software Inc.    $47,568.00   $69,641.20  146.4%  expanding  $22,073.20  +0.9 pts

Top detractors by $ contribution
Parent account            Base ARR  Current ARR  Ratio  Class            $ change   NRR pts
---------------------  -----------  -----------  -----  -----------  ------------  --------
Tleilax Biolabs Inc.   $112,599.96        $0.00   0.0%  churned      -$112,599.96  -4.8 pts
Mordan Systems Inc.      $9,983.88        $0.00   0.0%  churned        -$9,983.88  -0.4 pts
Hagal Fintech Corp.      $9,732.00        $0.00   0.0%  churned        -$9,732.00  -0.4 pts
```

`choam-nrr question account Ixian Robotics` shows why the top expander is the parent-rollup
story: four Stripe customers under one HubSpot parent, self-serve seats until February 2026, then
an enterprise contract from March, part subscription and part invoiced by hand (committed ARR
$35k → $80k). A billing-only view, per Stripe customer and blind to manual invoices, sees
self-serve customers shrink and leave; at the parent it is +146.6% expansion.

```text
Revenue sources, 2026-10
Source          Component  Lines  Committed ARR  Usage (month)
--------------  ---------  -----  -------------  -------------
manual_invoice  committed      1     $39,924.00          $0.00
subscription    committed      1     $43,392.00          $0.00
usage_metering  usage          1          $0.00         $66.85
```

Parents paying for under 12 months are not in the headline; `accounts` lists them separately
with their net expansion since first paid, labelled `not_in_headline`.

## Design partners and free trials

`choam-nrr question motions` slices the same ratio by how each parent was acquired:

```text
Retention by acquisition motion, 2026-10
Motion             NRR    GRR  Committed   Logos  Base  Retained  ARR (reported)
--------------  ------  -----  ---------  ------  ----  --------  --------------
design_partner  140.6%  98.9%     116.9%  100.0%    18        18     $616,031.36
free_trial       95.6%  73.8%      83.5%   73.8%    61        45     $461,041.66
direct          115.6%  88.0%     105.4%   91.1%   101        92   $1,742,470.99
reseller        105.6%  83.7%      92.9%   89.3%    28        25     $272,146.55
```

- **Design partners retain everyone and expand the most** (140.6%, 18 of 18 logos). They were
  chosen for fit and built the product with the team; that is the motion working, and also a
  reason not to extrapolate it to the next 18 customers.
- **Free-trial customers lose a quarter of their logos** (73.8%) and contract on committed ARR
  (83.5%). Usage keeps the motion's NRR near 96%. A low-touch funnel converts customers who were
  never a strong fit, and they leave in their first paid year.

**Why free months are 0 ARR, and what the other choice would do.** A design partner's first
months are on a 100%-off coupon. The locked policy counts them as 0 and starts the parent's
clock at its first paid month. `motions` re-derives design-partner NRR with those months at list
price instead:

```text
Sensitivity: design partners' free months at list price instead of 0
Month    DP NRR  at list     Effect  DP base  at list  All NRR  at list
-------  ------  -------  ---------  -------  -------  -------  -------
2025-11  116.9%   133.1%  +16.2 pts        5       16   120.0%   124.8%
2026-01  122.1%   139.8%  +17.7 pts       11       18   115.0%   121.0%
2026-03  141.9%   144.4%   +2.4 pts       17       18   119.0%   119.8%
2026-05  139.1%   139.1%   +0.0 pts       18       18   114.6%   114.6%
2026-10  140.6%   140.6%   +0.0 pts       18       18   117.0%   117.0%
```

At list price, partners enter the base early with a base they never paid, and the company-wide
NRR would have read up to 7 points higher around the turn of 2026 (December 2025: 113.5% →
120.5%). Every free period ended within six months of a June–December 2024 start, so by May 2026
the two definitions agree. The policy matters most
exactly when a young company would be tempted to quote it.

## Resellers

`choam-nrr question resellers` counts reseller revenue at the end customer, net of margin:

```text
Retention by reseller, 2026-10 (end customers, net of margin)
Reseller     NRR     GRR   Logos  Base  Reseller ARR  Unmapped  Margin T12M
--------  ------  ------  ------  ----  ------------  --------  -----------
fremen    109.0%   89.5%   93.8%    16   $118,815.74      8.8%        20.0%
guild     124.5%  100.0%  100.0%     8    $80,702.09      7.9%        25.0%
spacing    88.7%   67.6%   75.0%     8    $75,266.44      2.1%            -
```

- **Net of margin.** Fremen keeps 20% and Guild 25% of what their customers pay. Counting gross
  would overstate reseller ARR by that much and inflate the expansion of every reseller account.
  Spacing reports net only.
- **Unmapped names count.** 8.8% of Fremen's ARR comes from end customers whose names nobody has
  mapped to a parent yet. They sit in a placeholder parent per reseller, counted in ARR and NRR,
  and the data test that counts them warns in every build until the reviewed seed maps them.
- **Channel moves are not churn.** Twelve parents moved between a reseller and a direct contract
  (eight left a reseller for a direct contract, four the other way). Because revenue rolls up to
  the end customer, each keeps one history:

```text
Channel moves (12 parents; NRR 2026-10: 97.4%)
Parent account         From      To        Reseller
---------------------  --------  --------  --------
Salusa Dynamics GmbH   direct    reseller  fremen
Faldor Media GmbH      reseller  direct    fremen
Richese Systems Corp.  reseller  direct    spacing
...
```

Counted per channel, Richese Systems would read as a lost Spacing Partners customer and a new
direct logo in January 2026. At the end customer it is one parent, retained.

## By cohort

`choam-nrr question cohorts` groups parents by the quarter of their first paid month:

```text
NRR by first-paid-quarter cohort, 2026-10
Cohort      NRR     GRR   Logos  Base  Paying now  ARR (reported)
-------  ------  ------  ------  ----  ----------  --------------
2024-Q2  121.0%   93.5%   80.0%    10           8     $131,140.26
2024-Q3   94.5%   63.6%   78.8%    33          26     $379,511.55
2024-Q4  118.3%   90.8%   87.8%    41          36     $484,854.36
2025-Q1  123.9%   93.9%   90.9%    44          40     $708,286.16
2025-Q2  113.8%   87.3%   80.0%    25          20     $311,322.15
2025-Q3  121.6%   94.5%   86.5%    37          32     $481,559.71
2025-Q4  136.1%  100.0%  100.0%    18          37     $405,553.75
2026-Q1       -       -       -     0          14      $75,520.60
```

2024-Q3 is the weak cohort (GRR 63.6%). Cohorts from 2026 have no base yet: they join the
headline 12 months after their first paid month.

## Ask your own

Each of these is a governed metric sliced by a dimension of the `parent_account` entity, so any
other cut is one query through Dex:

```bash
uv run --frozen dex explore semantic query nrr,grr,logo_retention,eligible_parents \
  --group-by parent_account__segment \
  --where "{{ TimeDimension('metric_time', 'month') }} = '2026-10-01'"
```

Dimensions: `parent_account__motion`, `__channel`, `__reseller`, `__segment`,
`__first_paid_cohort`, `__first_paid_quarter`, `__is_unmapped_placeholder`, and
`nrr_account_month__account_class`, `__nrr_scope`.
