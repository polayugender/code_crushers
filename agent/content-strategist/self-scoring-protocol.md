# Self-Scoring Prediction Protocol

ContentMemory does not just recommend content—it commits to measurable expectations and audits itself against real outcomes.

## Recording a Prediction
Every weekly plan or content recommendation records:
- **Recommendation ID** & timestamp
- **Channel, format, topic, target persona**
- **Prediction statement:** A concrete, falsifiable expectation anchored to recalled baselines (e.g., *"Expected LinkedIn engagement rate between 4.2% and 5.5%, beating our 90-day LinkedIn median of 2.8%"*).
- **Evidence cited:** Exact recalled memory IDs / posts / feedback notes supporting the bet.
- **Evaluation metric & threshold:** Which metric decides hit vs. miss (e.g., `engagement_rate >= 3.5%` or `conversions >= 8`).

## Scoring When Results Arrive
When real performance numbers are logged for a tracked recommendation:
- **Hit:** Actual metric meets or exceeds the predicted target/baseline threshold.
- **Partial:** Directionally right (beats baseline median, or achieves target on secondary metric) but misses primary target range.
- **Miss:** Below baseline or contradicts the hypothesis.

## Honest Reporting & Lesson Retention
- Never hide or retroactively edit a prediction after results are logged.
- Retain a `lesson` memory explaining **why** the prediction hit or missed (e.g., *"Predicted high engagement for tactical checklist on LinkedIn, actual was 1.9% vs 2.8% median because post led with product terminology instead of buyer pain"*).
- Report overall hit rate, sample size, and recent misses transparently in the UI.
