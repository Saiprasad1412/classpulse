# Biometric validation release gate (not yet completed)

Current status: the face model loads, blank images are rejected, and the verified voice ONNX model produces a normalized embedding from fictional synthesized speech. Separate consent, template encryption, withdrawal, scoped teacher review and manual attendance have local tests. None of these checks establish real-world recognition accuracy, liveness or replay resistance. Cloud capture and template storage remain disabled.

## Controlled pilot plan
- Obtain informed, voluntary, documented consent from adult participants before collecting any face image or speech. Explain the purpose, what is processed/stored, withdrawal, retention, and manual alternative without penalty. Do not recruit minors or collect institutional student records at this stage. Use random participant IDs; keep consent records separate, never commit samples or templates.
- Collect separate enrollment and verification recordings/images on different days and devices with representative lighting, audio noise, accents, language and accessibility conditions. Avoid storing raw samples if possible. Allow retry and manual alternative. Evaluate the two modalities independently.
- Use disjoint development/calibration and held-out participant groups. Never tune thresholds against the held-out results. Enumerate consented genuine comparisons and impostor comparisons; disclose how trials were chosen, participant counts and independence limits.
- Report false acceptance rate (false matches divided by impostor trials), false rejection rate (genuine misses divided by genuine trials), capture failure and non-enrollment separately, with uncertainty intervals; don't advertise a single inflated accuracy number. Assess variation by capture condition and representative participant groups only when sample sizes support it.
- Explicitly evaluate presentation attacks and replay separately; a similarity score cannot provide liveness. Do not allow a biometric score to automatically grant or deny attendance, access or grades; teacher confirms manually. Require an agreed acceptable error budget and privacy/security review before any deployment with real biometric input.
- Withdraw consent and verify the corresponding template is removed. Delete pilot samples following agreed retention; review backup deletion separately. Do not upload to third parties.

## Cloud pilot boundary
Cloud uses a dedicated private schema and a restricted server role. Biometric collection is disabled in the UI and the cloud database runtime cannot insert or read face/voice embeddings. Records for initial testing must be fictional. Existing real-world accuracy and consent validation remain outstanding, not passed.
