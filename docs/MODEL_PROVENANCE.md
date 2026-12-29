# Local voice model provenance

- Runtime: sherpa-onnx 2.0.4 (Apache-2.0), https://github.com/k2-fsa/sherpa-onnx.
- Model: WeSpeaker English VoxCeleb ResNet34 ONNX export, official sherpa-onnx release: https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models.
- Asset: https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34.onnx
- Expected size: 26,534,404 bytes. SHA-256 reported by GitHub Releases API and independently verified locally: 6928c40c3b5c695352998c261cb6f2250c4e52a991e324c0f63c2e10fe7c31f8.
- WeSpeaker model attribution/license notes: https://github.com/wenet-e2e/wespeaker/blob/master/docs/pretrained.md (VoxCeleb model CC BY 4.0). Publication of this course application itself remains unapproved.
- Storage: .local/models/wespeaker_en_voxceleb_resnet34.onnx, never committed. File is verified before enabling the feature; no pickle loader. 256-dimensional unit-normalized embeddings, separate opt-in and encrypted templates include exact model ID. Old unversioned templates cannot be compared.
- Local speech quality gate uses duration, energy, resampling and WebRTC VAD. A fictional OS-synthesized WAV was processed locally and returned a normalized 256-dimensional embedding. No real voice records were collected. This verifies the runtime, not accuracy, accent robustness, age/demographic fairness, spoof resistance or real-person recognition.
- Decision threshold is an experimental hint only, not calibrated. Never use for login, mass identification or automatic attendance. Teacher verifies the selected consenting rostered person and manually records attendance. Manual option always available.

To reproduce, install the pinned packages in requirements-local.lock and download the specific official ONNX asset to the indicated ignored local model path. Check SHA-256 with Get-FileHash before use. Missing or changed asset disables inference.

Local setup and evaluation are not a public release. Before pilot use, obtain appropriate consent, assess representative language/accents and FAR/FRR, presentation attacks/replay, privacy and retention. Keep credentials and templates private.

Private hosted self-test face model: official dlib public-domain 5-point landmark + ResNet face model files (https://github.com/davisking/dlib-models), SHA-256 and exact sizes pinned in fetch_lab_models.py. The legacy 68-point landmark model has a non-commercial dataset restriction and is deliberately not distributed/downloaded by the hosted lab. WeSpeaker source/attribution above preserved. Installer downloads official public weights at image build, not from the course source; model binaries are not committed. Inference uses isolated, bounded subprocesses with no database credentials in the worker environment.
