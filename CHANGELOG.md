# Changelog

All notable changes are recorded here by semantic-release from the conventional commits on
`main`. Versions stay below 1.0.0 until the public API is stable.

## [0.14.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.13.0...v0.14.0) (2026-12-16)

### Features

* daily transport for Pipecat bots that take calls in Daily rooms ([da0e9fc](https://github.com/issamYahiaoui/voice-agent-evals/commit/da0e9fcb67ca133d5c4d42d0108752dd12edac83))

## [0.13.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.12.0...v0.13.0) (2026-12-15)

### Features

* caller run --report-dir and --caller-report-dir in the pytest plugin ([6e6da65](https://github.com/issamYahiaoui/voice-agent-evals/commit/6e6da651600674afa0a08e53281c8341973f2c0d))
* write the HTML report as a folder with one WAV file per scenario ([850108f](https://github.com/issamYahiaoui/voice-agent-evals/commit/850108f79d624cfebdbd20e1f365bd797d66b019))

## [0.12.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.11.0...v0.12.0) (2026-12-14)

### Features

* caller run --baseline marks changed turns in both reports ([feb2f51](https://github.com/issamYahiaoui/voice-agent-evals/commit/feb2f5134ad6b4c5ed4dc34c3deabaf9a1f07b58))
* compare a run's turns with a baseline by latency and transcript ([479bc71](https://github.com/issamYahiaoui/voice-agent-evals/commit/479bc71bd2094bee9cd1a25d81f0342b7dcab133))
* write and read a results file of per-turn latencies and transcripts ([1cbe362](https://github.com/issamYahiaoui/voice-agent-evals/commit/1cbe36240475f27e981a2f995308febac8cbddc9))

## [0.11.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.10.0...v0.11.0) (2026-12-11)

### Features

* caller record writes a draft scenario from a LiveKit call ([6176376](https://github.com/issamYahiaoui/voice-agent-evals/commit/61763763e0966fcc388e12a3db41ce95d0328158))
* split a recorded call into caller turns with the agent's replies ([ad49c0b](https://github.com/issamYahiaoui/voice-agent-evals/commit/ad49c0be89f0867370940ceec829db3a1f17e924))

## [0.10.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.9.0...v0.10.0) (2026-12-10)

### Features

* said checks that allow a word error rate ([ef70e73](https://github.com/issamYahiaoui/voice-agent-evals/commit/ef70e73f5360d7a9c74ca441992aee7eb1399a65))
* word error rate per turn in reports, playground and telemetry ([6f3ff8e](https://github.com/issamYahiaoui/voice-agent-evals/commit/6f3ff8ec9609cd93d4bcd94a8430b4479c56557a))

## [0.9.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.8.0...v0.9.0) (2026-12-09)

### Features

* caller run -j N places several calls at once ([5d3dbad](https://github.com/issamYahiaoui/voice-agent-evals/commit/5d3dbade3a361d8a23eed41752ba539eeef2230a))
* the sample LiveKit agent takes four calls at once ([e8629e6](https://github.com/issamYahiaoui/voice-agent-evals/commit/e8629e6173474a9fdd2668b9d7021a947d5ecb0a))
* the sample Pipecat bot gives every connection its own pipeline ([ca79a19](https://github.com/issamYahiaoui/voice-agent-evals/commit/ca79a19ccf5361f7a74930d7d346dc63b7016d50))

### Bug Fixes

* room for eight calls in the sample LiveKit agent ([8d6e6de](https://github.com/issamYahiaoui/voice-agent-evals/commit/8d6e6de5746a22126bf9f034cefe227f3a193d89))
* start the span receiver once when calls connect at the same time ([5821397](https://github.com/issamYahiaoui/voice-agent-evals/commit/5821397a0e2bba9acaa735cc9a1200548d8f7a21))

## [0.8.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.7.0...v0.8.0) (2026-12-08)

### Features

* barge-in turns that expect the agent to talk through a backchannel ([165a1c2](https://github.com/issamYahiaoui/voice-agent-evals/commit/165a1c2d39acbc3ea6deb032c70eecfe2b49d2b0))

## [0.7.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.6.1...v0.7.0) (2026-12-07)

### Features

* silence turns and a no-input prompt in the scripted agent ([61fd9a5](https://github.com/issamYahiaoui/voice-agent-evals/commit/61fd9a5db2d1a15dc3130d15a3c2725182803a0d))

## [0.6.1](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.6.0...v0.6.1) (2026-12-06)

### Bug Fixes

* take the shared stylesheet with the violet accent ([0c4b1a9](https://github.com/issamYahiaoui/voice-agent-evals/commit/0c4b1a9d553fb972b3d003dad5ba819153cf864f))

## [0.6.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.5.0...v0.6.0) (2026-12-04)

### Features

* **examples:** sample LiveKit agent exports its spans and can drop the tool-call hook ([cf7905b](https://github.com/issamYahiaoui/voice-agent-evals/commit/cf7905b6243abe154273af80edfbe49d9d762913))
* read tool calls from the agent's OpenTelemetry execute_tool spans ([36e3a07](https://github.com/issamYahiaoui/voice-agent-evals/commit/36e3a07c9bba64d057d6680f979a5a1426f6ed4b))

### Bug Fixes

* **site:** refresh the vendored design stylesheet; drop the local chip border it now covers ([2e7f2a7](https://github.com/issamYahiaoui/voice-agent-evals/commit/2e7f2a7138869c59965f171545f7a4c364c08c40))

## [0.5.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.4.0...v0.5.0) (2026-12-03)

### Features

* **playground:** turns as a sortable table, result as a JSON tree, aligned columns ([3fdf15c](https://github.com/issamYahiaoui/voice-agent-evals/commit/3fdf15c40ae97b18b816cf76a64508587b67a836))
* **report:** shared table block, icon play and theme buttons, same spacing as the site ([7f89605](https://github.com/issamYahiaoui/voice-agent-evals/commit/7f896056c637ffd2c41dc948063dc9a07274df44))
* **site:** icon theme switch, shared code and table blocks, measured section rhythm ([16d9674](https://github.com/issamYahiaoui/voice-agent-evals/commit/16d9674bba85ff6e38da16dd1fdcbed10a00288d))

## [0.4.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.3.0...v0.4.0) (2026-12-03)

### Features

* **playground:** black and white restyle; states as shapes and words ([bd9ce19](https://github.com/issamYahiaoui/voice-agent-evals/commit/bd9ce19eee14a6265a25b1475fbbaa3f244cde95))
* **report:** black and white HTML report with the site stylesheet inlined ([3901e4d](https://github.com/issamYahiaoui/voice-agent-evals/commit/3901e4d0250038775dc724f76f72cb1ef95fd38e))
* **site:** black and white home and 404 pages with a theme switch ([9f066e8](https://github.com/issamYahiaoui/voice-agent-evals/commit/9f066e8191b510aca2ec5481e8b15e0c7a355d94))

## [0.3.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.2.0...v0.3.0) (2026-12-03)

### Features

* **playground:** run a scenario from YAML text and return the result as JSON ([251e2ec](https://github.com/issamYahiaoui/voice-agent-evals/commit/251e2ec70477351880b6f16acdcdf0e4368ea1ce))
* **site:** browser playground at /playground ([7f3cc71](https://github.com/issamYahiaoui/voice-agent-evals/commit/7f3cc71ef2ca8b0e49b9c55ee37840c9a35835df))

## [0.2.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.1.0...v0.2.0) (2026-12-02)

### Features

* **ops:** Grafana dashboard and obs compose profile ([fe524a5](https://github.com/issamYahiaoui/voice-agent-evals/commit/fe524a5fd643535b92b4b23fae24d24a8272dc7b))
* **telemetry:** export assertions as gen_ai.evaluation.result events ([5d369ab](https://github.com/issamYahiaoui/voice-agent-evals/commit/5d369ab28593617855199fcb075c50ff8857086e))

### Bug Fixes

* **example:** sample agent counts its calls as load, not host CPU ([c2c226c](https://github.com/issamYahiaoui/voice-agent-evals/commit/c2c226c7f4edf34fa9acec3b4ca91ddc448372c6))
* **release:** finish a release whose git note push failed ([09188ee](https://github.com/issamYahiaoui/voice-agent-evals/commit/09188ee9bd7120c4f28a79ff4b310335087b7a20))

## [0.1.0](https://github.com/issamYahiaoui/voice-agent-evals/compare/v0.0.0...v0.1.0) (2026-12-01)

### Features

* HTML report with call audio playback and an Arabic scenario (M4) ([5c4fd6e](https://github.com/issamYahiaoui/voice-agent-evals/commit/5c4fd6e361842a62a52e26b0274be3243af908b4))
* Pipecat and LiveKit transports behind the transport port (M2) ([4cea99c](https://github.com/issamYahiaoui/voice-agent-evals/commit/4cea99ce2cbd00a990f02026afedb87b994d0bdc))
* sample LiveKit Agents bot as the system under test (M3) ([4d7cdd9](https://github.com/issamYahiaoui/voice-agent-evals/commit/4d7cdd9cbd4efac3a86d63cf5aafab3244d9de39))
* scenario model, ports, loopback fake agent and core assertions (M1) ([6f44f1f](https://github.com/issamYahiaoui/voice-agent-evals/commit/6f44f1f2d929f6b11403fc90cbe238b442561c0b))

### Bug Fixes

* stamp caller and Pipecat frames where they really start ([ad0b2d8](https://github.com/issamYahiaoui/voice-agent-evals/commit/ad0b2d89725fbed55ce36c038d68ae12d5b4206b))

### Performance Improvements

* benchmark scenario run time and latency measurement error ([c8c9083](https://github.com/issamYahiaoui/voice-agent-evals/commit/c8c9083a7b35336157c65b06629ea15672110e9f))
* generated By the numbers table from scc, coverage and the benchmark ([2dbe6b5](https://github.com/issamYahiaoui/voice-agent-evals/commit/2dbe6b5fed860519acf1138c1428bd09344df94d))
