# Changelog

## [0.6.0](https://github.com/Snoopy989/doc_extract/compare/v0.5.0...v0.6.0) (2026-12-15)


### Features

* page score tool, merged retried pages, and opt-in picture descriptions ([#42](https://github.com/Snoopy989/doc_extract/issues/42)) ([fd10080](https://github.com/Snoopy989/doc_extract/commit/fd100808f0e87ab13d13b4dcf1fa714d05de506f))

## [0.5.0](https://github.com/Snoopy989/doc_extract/compare/v0.4.0...v0.5.0) (2026-12-14)


### Features

* read web pages (HTML) with Docling, after removing menus, footers and ads ([#37](https://github.com/Snoopy989/doc_extract/issues/37)) ([0b8901d](https://github.com/Snoopy989/doc_extract/commit/0b8901db685f90d111519084f01e47628b41b82e))
* support AMD GPUs through a ROCm build of PyTorch, and name the wrong GPU kind ([#36](https://github.com/Snoopy989/doc_extract/issues/36)) ([1e71888](https://github.com/Snoopy989/doc_extract/commit/1e718882a72c46158ee8c2c866db94ff3d69efa5))


### Documentation

* branching, build triggers and batched merges ([#39](https://github.com/Snoopy989/doc_extract/issues/39)) ([1b495b5](https://github.com/Snoopy989/doc_extract/commit/1b495b5577d51d101a9f8740ff939e1f82cfa1fb))

## [0.4.0](https://github.com/Snoopy989/doc_extract/compare/v0.3.0...v0.4.0) (2026-12-06)


### Features

* retry poor pages with stronger OCR and record every attempt ([#33](https://github.com/Snoopy989/doc_extract/issues/33)) ([574e366](https://github.com/Snoopy989/doc_extract/commit/574e366dfcdf533f719fd8e224c84b993358cfe4)), closes [#29](https://github.com/Snoopy989/doc_extract/issues/29)

## [0.3.0](https://github.com/Snoopy989/doc_extract/compare/v0.2.2...v0.3.0) (2026-12-06)


### ⚠ BREAKING CHANGES

* the old extractor, its Block and Issue types and its quality rating are removed. extract now returns an ExtractionResult with Docling's structured document and per page grades.

### Features

* use Docling as the only extractor, with a GPU or CPU device setting ([#31](https://github.com/Snoopy989/doc_extract/issues/31)) ([319de4c](https://github.com/Snoopy989/doc_extract/commit/319de4c5010a6b6a6869f4f15a0ac8b3718dd38c)), closes [#28](https://github.com/Snoopy989/doc_extract/issues/28)

## [0.2.2](https://github.com/Snoopy989/doc_extract/compare/v0.2.1...v0.2.2) (2026-12-06)


### Documentation

* add instructions for coding agents ([#27](https://github.com/Snoopy989/doc_extract/issues/27)) ([f6aead1](https://github.com/Snoopy989/doc_extract/commit/f6aead1b0a7ebddf6e7b4b4258e95df2728ba42e))

## [0.2.1](https://github.com/Snoopy989/doc_extract/compare/v0.2.0...v0.2.1) (2026-12-01)


### Bug Fixes

* approve the release pull request's CI run once it exists ([#22](https://github.com/Snoopy989/doc_extract/issues/22)) ([01fd904](https://github.com/Snoopy989/doc_extract/commit/01fd904ca87a56ad1f86aa885af02c2d0a568c6b))

## [0.2.0](https://github.com/Snoopy989/doc_extract/compare/v0.1.1...v0.2.0) (2026-12-01)


### Features

* flag extraction problems with issues and a quality rating ([#21](https://github.com/Snoopy989/doc_extract/issues/21)) ([f5311f1](https://github.com/Snoopy989/doc_extract/commit/f5311f15a6b6a381c2f2faac553a892dba4f61d6))


### Bug Fixes

* approve the release pull request's own CI run so a ruleset can merge it ([#19](https://github.com/Snoopy989/doc_extract/issues/19)) ([44ef351](https://github.com/Snoopy989/doc_extract/commit/44ef351ce7c0e470e233835abbe6d336cab7aef5))

## [0.1.1](https://github.com/Snoopy989/doc_extract/compare/v0.1.0...v0.1.1) (2026-11-29)


### Bug Fixes

* join typographic hyphen breaks, clean non breaking spaces, stop guessing titles ([#16](https://github.com/Snoopy989/doc_extract/issues/16)) ([11165a1](https://github.com/Snoopy989/doc_extract/commit/11165a19542a19064ac7a1402f00605c79df96ee))


### Documentation

* add vision models for hard pages to the enhancements ([#18](https://github.com/Snoopy989/doc_extract/issues/18)) ([52ec132](https://github.com/Snoopy989/doc_extract/commit/52ec132faae0fbc265c2783e0c6496dfa7ba4822))
* list the embedded content that is not extracted ([#14](https://github.com/Snoopy989/doc_extract/issues/14)) ([b5257b5](https://github.com/Snoopy989/doc_extract/commit/b5257b5cb1a2d28ce62e415f664f634a5a32307e))
* record what two real books showed ([#17](https://github.com/Snoopy989/doc_extract/issues/17)) ([41e109e](https://github.com/Snoopy989/doc_extract/commit/41e109e3644204a248a9402adda771705400a3a3))

## 0.1.0 (2026-11-29)


### Features

* build the extraction package for PDF and Word files ([#2](https://github.com/Snoopy989/doc_extract/issues/2)) ([af353a3](https://github.com/Snoopy989/doc_extract/commit/af353a37c030fdf14cbea827f5aae474cc00a53d))


### Bug Fixes

* use a fallback version that release-please leaves alone ([#13](https://github.com/Snoopy989/doc_extract/issues/13)) ([5cf5a8b](https://github.com/Snoopy989/doc_extract/commit/5cf5a8b78cce79dcea0e763b2c8449b2d9e937f2))


### Documentation

* record the PDF extractor decision and ideas to revisit ([#1](https://github.com/Snoopy989/doc_extract/issues/1)) ([eb59525](https://github.com/Snoopy989/doc_extract/commit/eb59525d95404ccc4379a154cb5191a7cf811a54))
