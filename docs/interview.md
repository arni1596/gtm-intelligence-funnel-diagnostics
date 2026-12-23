# Explain the sales queue

**Thirty seconds.** Which seller queues miss first-touch deadlines when coverage drops? The original replay runs both FIFO and intent priority over 12,000 fictional leads. A separate business-hours experiment tests whether conclusions depend on when leads arrive and how long they take to handle.

**Two minutes.** Start with the 25%-capacity SQL report. Five sellers held 57.1% of the open FIFO queue. Intent priority helped the aggregate SLA while hurting the lowest intent segment. Then open the staffing explorer and move the available-effort control. Each policy sees the same workload and availability draw within each seed, so policy comparisons are paired. An assessed SLA denominator includes touched leads and untouched leads whose deadlines passed. Compare the open count, miss share and response time together.

**Questions.** Why add seeds? One workload draw can give a misleading point estimate. Why use fixed assignments? It isolates the policy and coverage mechanisms; reassignment would need its own rule and validation. Where is actual revenue impact? This fictional roster has no credible counterfactual purchase behavior. What would validate the model? Fit time distributions, check real schedules and reasoning behind routing and deadlines, then compare holdout predictions to observed queue history.

**Reproduce.** Run the PostgreSQL commands in the README, run the Python regression tests, regenerate the business-hours export, and open the Streamlit app. Keep the calendar-day cohort analysis distinct from the business-hours sensitivity experiment.
