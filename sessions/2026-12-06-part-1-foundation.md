# Part 1 foundation — 2026-12-06

## Goal

Complete the Python project setup and shared contracts for NeuroRoute.

## Changes

- Added `pyproject.toml` for the `src/` package and `.gitignore` for local Python artifacts and environment files.
- Added typed request, result, decision, and trace dataclasses in `schemas.py` and environment-backed settings in `config.py`.
- Defined model provider and tier execution protocols in `tiers.py` and a router protocol in `router.py`, with error behavior documented at each boundary.
- Documented setup and settings in the README and indexed this note.

## Decisions and assumptions

- Python 3.11 or newer provides `StrEnum` for the stable A, B, and C tier identifiers. The package uses the standard library at runtime.
- Synchronous protocols are sufficient for the prototype. Per-call traces use milliseconds and USD, with `None` for unavailable usage or cost.
- Tier display names are configurable. Model IDs and the optional API key are unset by default. Supply credentials through the process environment.
- The confidence threshold defaults to `0.7` as a provisional setting. The confidence result in the routing trace describes the initial attempt.

## Open work

- Review the contracts, then choose a provider and model IDs for Part 2 and implement the adapter, tier execution, retrieval, and accounting.
- Revisit the provisional confidence threshold when confidence checks and evaluation are available.

## Verification

- Installed the package in editable mode using Python 3.13.2 and local build tools with package indexes disabled. Imported all package modules and checked package metadata.
- Checked environment defaults and overrides, invalid inputs, credential redaction in the config representation, and trace construction through in-memory stubs.
- Checked links and the README update table.
