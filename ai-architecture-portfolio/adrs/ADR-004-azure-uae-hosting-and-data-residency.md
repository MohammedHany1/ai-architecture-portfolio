# ADR-004: Azure UAE North hosting; customer data stays in the UAE; PII is masked before any model call

- **Status:** Accepted, pending legal confirmation (checklist items 4 and 9)
- **Context:** Azure is mandated and has a UAE North region (Dubai), so the full system can run in-country. UAE Federal Decree-Law No. 45 of 2021 (PDPL) requires a lawful basis, minimisation and safeguards, and restricts cross-border transfers to adequate destinations or those with appropriate safeguards.
- **Decision:** Host all components, including the system of record, vector store, logs and the LLM Gateway, in UAE North. Customer data is masked before any model call and the assistant only receives minimal order-status objects through read-only tools. If a model endpoint is only available outside the UAE, it receives masked text only and the transfer is recorded in the checklist.
- **Alternatives considered:** Sending raw data to the model (breaches data minimisation); hosting in an EU region (needless transfer exposure).
- **Consequences:** No cross-border hop in the default design, which keeps the latency budget tight. Masking quality remains a release-gated control. Region and model availability limits the choice of models.
- **Assumption to verify:** The chat and embedding models we need are offered in UAE North at build time.
