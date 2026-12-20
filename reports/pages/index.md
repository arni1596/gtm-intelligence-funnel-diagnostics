---
title: Funnel SLA
---

These records are generated. They are not a Salesforce extract. None of the totals below are actual revenue, quota, bookings, or headcount results.

A RevOps review of this file starts with one operating question. New leads arrive faster than the modeled team can pick them up. How many first responses miss a business-hours clock, and how much synthetic pipeline sits on those late leads?

The clock counts Monday to Friday, 9:00 AM to 5:00 PM. Nights and weekends do not count. Friday 4:30 PM to Monday 9:30 AM is 1.0 business hour.

Each modeled rep can take 8 new leads a day. A lead is offered a slot on the day it is created and on the next business day. A miss means the lead is still unassigned after that second day, or the wait is longer than the selected target. The dollar figure is the sum of those leads' synthetic amounts. It is pipeline exposure, not expected cash loss, and it is not a forecast of closed revenue.

Amount is stored once per lead. Summing the 50,000-event file instead would count the same amount again on every later stage. That event sum is about $737 million and is not used anywhere on this page.

## Generated file

This block is the observed baseline in the generated file. It ignores the staffing dropdowns. It scores the assignments already stored in the 50,000 events, at a 4-hour target.

```sql file_summary
select
  count(*) as leads,
  count(*) filter (where ever_assigned) as assigned_leads,
  count(*) filter (where not ever_assigned) as unassigned_leads,
  avg(case when breached then 1.0 else 0.0 end) as breach_rate,
  sum(case when is_open and breached then amount else 0 end) as open_exposure,
  sum(amount) as pipeline,
  median(business_response_hours) filter (where ever_assigned) as median_response_hours
from funnel.lead_sla
```

<BigValue data={file_summary} value=breach_rate fmt=pct1 title="File breach rate"/>
<BigValue data={file_summary} value=open_exposure fmt=usd0 title="Open exposure in the file"/>
<BigValue data={file_summary} value=median_response_hours fmt=num2 title="File median response hours"/>
<BigValue data={file_summary} value=unassigned_leads fmt=num0 title="Leads never assigned"/>

{file_summary[0].leads} leads, {file_summary[0].assigned_leads} of them assigned in the file. Open exposure is {fmt(file_summary[0].open_exposure, 'usd0')} of {fmt(file_summary[0].pipeline, 'usd0')} synthetic pipeline. Closed leads are left out of that exposure even when their first response was late.

On this file the breach rate is high because most assigned leads waited overnight or longer, and 7,402 leads never received a rep. That is a property of the generator's 12-rep, 8-slot rule. It is not a measured Salesforce SLA.

## Staffing scenario

The dropdowns replay assignment. They do not change the stage history. This is a modeled scenario, not a second extract. Baseline for the deltas is 100% of the leads, 12 reps, and 4 business hours.

The scenario breach count includes every late or unassigned lead. The file exposure above counts only leads that are still open. Those two dollar figures answer different questions, so they will not match.

```sql volumes
select distinct volume_pct
from funnel.scenarios
order by volume_pct
```

```sql reps
select distinct active_reps
from funnel.scenarios
order by active_reps
```

```sql slas
select distinct sla_hours
from funnel.scenarios
order by sla_hours
```

```sql scenario
select
  s.volume_pct,
  s.active_reps,
  s.sla_hours,
  s.lead_count,
  s.breach_rate,
  s.pipeline_exposure,
  s.median_response_hours,
  round(s.backlog_hours, 1) as backlog_hours,
  s.breach_rate - b.breach_rate as breach_delta,
  s.pipeline_exposure - b.pipeline_exposure as exposure_delta,
  s.median_response_hours - b.median_response_hours as response_delta,
  s.active_reps * 8 as daily_slots
from funnel.scenarios s
cross join funnel.scenarios b
where b.volume_pct = 100
  and b.active_reps = 12
  and b.sla_hours = 4
  and s.volume_pct = ${inputs.volume.value}
  and s.active_reps = ${inputs.reps.value}
  and s.sla_hours = ${inputs.sla.value}
```

<Dropdown data={volumes} name=volume value=volume_pct title="Inbound lead volume (%)" defaultValue=100>
  <DropdownOption value=100 valueLabel="100"/>
</Dropdown>

<Dropdown data={reps} name=reps value=active_reps title="Active sales reps" defaultValue=12>
  <DropdownOption value=12 valueLabel="12"/>
</Dropdown>

<Dropdown data={slas} name=sla value=sla_hours title="SLA target (business hours)" defaultValue=4>
  <DropdownOption value=4 valueLabel="4"/>
</Dropdown>

<BigValue data={scenario} value=breach_rate fmt=pct1 title="Scenario breach rate"/>
<BigValue data={scenario} value=breach_delta fmt=pct1 title="Breach rate vs 12-rep baseline"/>
<BigValue data={scenario} value=pipeline_exposure fmt=usd0 title="Scenario pipeline exposure"/>
<BigValue data={scenario} value=exposure_delta fmt=usd0 title="Exposure vs 12-rep baseline"/>
<BigValue data={scenario} value=median_response_hours fmt=num2 title="Scenario median response hours"/>
<BigValue data={scenario} value=response_delta fmt=num2 title="Median response vs baseline"/>

{scenario[0].active_reps} reps provide {scenario[0].daily_slots} new-lead slots a day. This scenario covers {scenario[0].lead_count} leads. Backlog is {scenario[0].backlog_hours} business hours.

The bottleneck in the baseline scenario is the daily slot count. Twelve reps provide 96 new-lead slots. Across the 92 business days in the file, the median day has 180 new leads, and 91 of those days have more than 96. At 100% volume, 12 reps, and 4 hours, 15,208 of 16,258 leads miss the clock. Their synthetic amounts sum to $224,388,405. The full synthetic pipeline on those leads is $239,072,142. Deal sizes in the generator run from about $2,311 to $62,695, with Enterprise amounts larger than SMB amounts. The exposure total is large because almost every lead misses, not because one opportunity was counted twice.

Raising the team from 12 reps to 25 drops the modeled 4-hour breach rate from 93.5% to 0%. That result follows the slot math. Twenty-five reps provide 200 slots a day. Twenty days still have more than 200 arrivals, but a lead that misses the creation day can be taken the next morning. At 25 reps the longest assigned wait in this replay is under 1 business hour, so a 4-hour target records no misses. The same replay first reaches a 0% breach rate at 23 reps. Median response of 0.00 hours means at least half of the leads are assigned at the timestamp they were created. This is a hypothetical staffing outcome inside the model. It is not evidence that a 25-person team would clear a live queue.

Volume below 100% keeps the earliest leads in arrival order. Volume above 100% repeats the same leads with new ids. Because the kept slice changes, the breach rate can dip slightly between nearby volume steps even while lead count and exposure rise.

```sql sensitivity
select
  active_reps,
  breach_rate,
  median_response_hours,
  pipeline_exposure
from funnel.scenarios
where volume_pct = ${inputs.volume.value}
  and sla_hours = ${inputs.sla.value}
order by active_reps
```

## Capacity sensitivity

Same volume and SLA target as the dropdowns. Each point is a full reassignment of the selected volume, not a sample of the baseline table.

<LineChart
  data={sensitivity}
  x=active_reps
  y=breach_rate
  yFmt=pct0
  xAxisTitle="Active reps"
  title="Breach rate by staffing"
/>

<LineChart
  data={sensitivity}
  x=active_reps
  y=median_response_hours
  yFmt=num2
  xAxisTitle="Active reps"
  title="Median response hours by staffing"
/>

<LineChart
  data={sensitivity}
  x=active_reps
  y=pipeline_exposure
  yFmt=usd1m
  xAxisTitle="Active reps"
  leftPadding=56
  title="Pipeline exposure by staffing"
/>

## Leads in the selected scenario

This table uses the same assignment pass as the scenario totals. A row is included when the lead is unassigned or its business-hour wait is longer than the SLA dropdown. The segment dropdown narrows the table only. The headline totals above stay on all segments. When the segment dropdown is All segments, the row count and exposure below match the scenario headlines.

```sql segments
select distinct segment
from model.scenario_leads
where volume_pct = ${inputs.volume.value}
  and active_reps = ${inputs.reps.value}
order by segment
```

```sql scenario_rows
select
  lead_id,
  segment,
  amount,
  business_response_hours,
  assigned,
  case
    when not assigned then 'Unassigned'
    else 'Late'
  end as outcome
from model.scenario_leads
where volume_pct = ${inputs.volume.value}
  and active_reps = ${inputs.reps.value}
  and (
    not assigned
    or business_response_hours > ${inputs.sla.value}
  )
  and (
    '${inputs.segment.value}' in ('%', '', 'undefined')
    or segment = '${inputs.segment.value}'
  )
order by business_response_hours desc, lead_id
```

```sql filtered_exposure
select
  count(*) as leads,
  coalesce(sum(amount), 0) as pipeline_exposure
from model.scenario_leads
where volume_pct = ${inputs.volume.value}
  and active_reps = ${inputs.reps.value}
  and (
    not assigned
    or business_response_hours > ${inputs.sla.value}
  )
  and (
    '${inputs.segment.value}' in ('%', '', 'undefined')
    or segment = '${inputs.segment.value}'
  )
```

<Dropdown data={segments} name=segment value=segment title="Segment" defaultValue="%">
  <DropdownOption value="%" valueLabel="All segments"/>
</Dropdown>

<BigValue data={filtered_exposure} value=leads fmt=num0 title="Rows in this table"/>
<BigValue data={filtered_exposure} value=pipeline_exposure fmt=usd0 title="Exposure in this table"/>

<DataTable data={scenario_rows} search=true rows=20 compact=true>
  <Column id=lead_id title="Lead"/>
  <Column id=segment title="Segment"/>
  <Column id=amount title="Amount" fmt=usd0/>
  <Column id=business_response_hours title="Hours" fmt=num2/>
  <Column id=outcome title="Outcome"/>
</DataTable>

## What to do with this

Read the charts as a staffing comparison on generated rows.

1. Start with the file baseline. Most leads in the stored assignments miss a 4-hour clock, and thousands never get a rep.
2. Move the rep dropdown and watch the sensitivity charts. On this file, breach rate and pipeline exposure stay high until the daily slot count approaches the arrival rate.
3. Compare 12 reps with the point where the 4-hour breach rate first reaches zero. Treat that point as a model threshold, then check whether a live team really has 8 new-lead slots per rep and a next-morning pickup rule.
4. Use the lead table to see which synthetic amounts sit on late or unassigned leads for the selected volume, reps, and SLA. Filter by segment only after the headline totals are clear.

A practical next step, still hypothetical, is to measure the same three quantities on a real extract: daily new leads, first-response time in business hours, and open pipeline on late leads. Until that extract exists, these figures stay inside the generator.

The stage chart below is the generated path, including skips from New to Demo and returns from Proposal to Discovery. The staffing dropdowns do not rebuild those stages.

```sql stages
select
  stage,
  median_business_hours,
  completed_spans
from funnel.stage_time
order by
  case stage
    when 'New' then 1
    when 'Discovery' then 2
    when 'Demo' then 3
    when 'Proposal' then 4
    when 'Closed Won' then 5
    when 'Closed Lost' then 6
    else 7
  end
```

<BarChart
  data={stages}
  x=stage
  y=median_business_hours
  yFmt=num1
  swapXY=true
  title="Median business hours in stage"
/>
