# GTM findings

This analysis replays the prototype’s 90-day synthetic workload. Stage probabilities, SLA targets,
and capacity settings are assumptions. The results guide a pilot design without estimating business impact.

1. **Monitor SLA pressure before using mean wait.** Nominal FIFO processed 12,000
   of 12,000 leads. At 25% capacity FIFO left 1,195 open,
   breached 5,438 assessed SLAs (45.7%) and crossed the seven-day
   alert threshold on 84 days. Use the rolling due-cohort rate with the expired-open count.
2. **Rebalance seller assignments first.** At 25% FIFO, the five largest ending queues held
   57.1% of backlog. Use Seller Capacity ranks to route the oldest eligible leads to spare
   capacity during a pilot. The 50% FIFO scenario left 9 open; the tested
   capacity settings do not model headcount, labor cost, or cross-seller routing.
3. **Protect deadlines when using intent priority.** At 25% capacity, intent priority left
   1,195 open and produced +160 modeled wins versus FIFO. Its assessed
   breach rate was 20.0%, and Enterprise had the highest segment breach rate
   (26.3%). Pair priority with an aging or deadline override. Compare outcomes across intent
   bands before promoting a queue policy.

The last cohort has fewer observation days by design. Untouched leads past their SLA are breaches;
untouched leads with a future due day are pending and excluded from assessed SLA denominators.
Wait percentiles use touched leads only. Qualifications, opportunities and wins are simulated stage flags.
