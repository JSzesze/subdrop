# Asset rights

CC0 1.0 applies to Subdrop catalog **data**: the YAML and JSON fields that name a service, its advertised price, billing period, aliases, and the prose in this repository that describes that data. CC0 does not apply to logos, wordmarks, or other brand assets.

Logos under `logos/` are trademarks of their owners. They are stored so a catalog client can identify a service. Inclusion is not an endorsement, and it is not sponsorship or affiliation. It is not a grant to use the mark for anything else.

## Provenance

Maintainers add a raster mark when it can be redistributed for identification, typically from the service's own brand materials or from a mark the owner already distributes for that purpose. This repository does not record a per-file source line for the marks that were already present, and this change does not invent one. When the right to redistribute a mark is unclear, or a removal has been accepted, set the service's `logo` field to `logos/placeholder.png`.

`logos/placeholder.png` is an original neutral image made for this repository. It is not a third-party logo. The browse page also draws the service's initial when an image fails to load.

Official SVG files may sit next to the PNG. The `logo` field remains a PNG or WebP, as `AGENTS.md` requires. Published `logoUrl` values point at a content-addressed copy of that raster.

## Removal

1. Open a [logo removal](https://github.com/JSzesze/subdrop/issues/new?template=logo-removal.yml) issue with the service id and the reason.
2. A maintainer opens a pull request that sets `logo: logos/placeholder.png` for that service. The pull request does not change `id`, `priceUsd`, or `priceCheckedAt`.
3. After merge, the catalog's `logoUrl` points at the placeholder's content-addressed object. The previous logo object is not deleted, so an old URL keeps resolving, but new catalog responses stop advertising it.

There is no separate trademark contact address in this repository. Use the GitHub issue.

## Access and promotion

Price checks use pages that are publicly readable. Do not bypass a login, a paywall, or a site's access rules, and do not use a promotional price as if it were the regular advertised price. See [VERIFICATION.md](VERIFICATION.md).

A later decision to promote Subdrop commercially needs its own review of trademark and redistribution risk. This repository does not add paid features, and CC0 catalog data is not an exclusive product.
