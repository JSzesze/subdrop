# Verification inputs

`requests/*.yaml` marks a service due before its cadence. See [docs/VERIFICATION.md](../docs/VERIFICATION.md). A request does not change a price.

Observation files are not kept in this directory. Pass one to `scripts/verify_prices.py`. The weekly workflow writes its report as a GitHub Actions artifact and does not edit `main`.
