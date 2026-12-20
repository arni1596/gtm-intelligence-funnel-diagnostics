---
title: Funnel SLA
---

Synthetic CRM stage events. The SLA clock counts Monday to Friday, 9:00 AM to 5:00 PM. Weekend hours do not count. These rows are generated, not pulled from a live CRM.

The dropdowns reassign leads in arrival order. Each rep can take 8 new leads a day, and a lead is tried on its creation day and the next business day. The stage chart stays on the generated events, because the what-if only changes assignment.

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
  s.at_risk_pipeline,
  s.median_response_hours,
  round(s.backlog_hours, 1) as backlog_hours,
  s.breach_rate - b.breach_rate as breach_delta,
  s.at_risk_pipeline - b.at_risk_pipeline as pipeline_delta,
  s.median_response_hours - b.median_response_hours as response_delta
from funnel.scenarios s
cross join funnel.scenarios b
where b.volume_pct = 100
  and b.active_reps = 12
  and b.sla_hours = 4
  and s.volume_pct = ${inputs.volume.value}
  and s.active_reps = ${inputs.reps.value}
  and s.sla_hours = ${inputs.sla.value}
```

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

```sql segments
select distinct segment
from funnel.lead_sla
order by segment
```

```sql breached
select
  lead_id,
  segment,
  rep_id,
  current_stage,
  amount,
  created_ts,
  first_response_ts,
  raw_response_hours,
  business_response_hours,
  ever_assigned
from funnel.lead_sla
where (
    business_response_hours > ${inputs.sla.value}
    or not ever_assigned
  )
  and (
    '${inputs.segment.value}' in ('%', '', 'undefined')
    or segment = '${inputs.segment.value}'
  )
order by business_response_hours desc, lead_id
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

<BigValue data={scenario} value=breach_rate fmt=pct1 title="Breach rate"/>
<BigValue data={scenario} value=breach_delta fmt=pct1 title="Breach rate vs baseline"/>
<BigValue data={scenario} value=at_risk_pipeline fmt=usd0 title="At-risk pipeline"/>
<BigValue data={scenario} value=pipeline_delta fmt=usd0 title="At-risk pipeline vs baseline"/>
<BigValue data={scenario} value=median_response_hours fmt=num2 title="Median response hours"/>
<BigValue data={scenario} value=response_delta fmt=num2 title="Median response vs baseline"/>

Baseline is 100% volume, 12 reps, and 4 business hours. The selected scenario covers {scenario[0].lead_count} leads. Projected backlog is {scenario[0].backlog_hours} business hours.

## Stage bottlenecks

Median business hours from entering a stage until the next event.

<BarChart
  data={stages}
  x=stage
  y=median_business_hours
  yFmt=num1
  swapXY=true
/>

## Breached leads in the generated file

This table uses the rep assignments already stored in the event file. A lead appears when its business-hour wait is longer than the SLA dropdown, or when it never received a rep. Changing volume or reps does not rewrite these rows.

<Dropdown data={segments} name=segment value=segment title="Segment">
  <DropdownOption value="%" valueLabel="All segments"/>
</Dropdown>

<DataTable data={breached} search=true rows=20 compact=true>
  <Column id=lead_id title="Lead"/>
  <Column id=segment title="Segment"/>
  <Column id=rep_id title="Rep"/>
  <Column id=current_stage title="Stage"/>
  <Column id=amount title="Amount" fmt=usd0/>
  <Column id=business_response_hours title="Business hours" fmt=num2/>
  <Column id=raw_response_hours title="Raw hours" fmt=num1/>
  <Column id=ever_assigned title="Assigned"/>
</DataTable>
