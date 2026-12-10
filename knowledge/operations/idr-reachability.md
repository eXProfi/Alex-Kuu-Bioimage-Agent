# IDR reachability from the development machine

Verified 2026-12-09 by direct TCP/TLS probes (Python `socket`, `urllib` with default certificate verification).

- `uk1s3.embassy.ebi.ac.uk:443` (IDR public OME-Zarr on EMBL-EBI Embassy S3): TCP connection refused; port 80 times out.
- `idr.openmicroscopy.org:443`: TCP connects, but TLS fails with "certificate has expired".
- Reachable at the same time: PyPI, npm registry, `www.cellpose.org` model downloads, GitHub/GitLab raw content, `download.pytorch.org`, `allencell.s3.amazonaws.com`, `data.broadinstitute.org` (BBBC), Docker Hub.

Consequence: fixture F1 (IDR image 6001240, idr0062A) cannot be fetched here. task_0002 records the blocker and uses a reachable public OME-Zarr substitute ([task card](../../docs/tasks/active/task_0002_first_slice.md), [fixtures](../../tests/fixtures/README.md)).

Retry signal: TCP 443 to `uk1s3.embassy.ebi.ac.uk` accepted and a valid certificate on `idr.openmicroscopy.org`. Limits: a single machine and network on one date; not evidence of a global outage. Never work around it by disabling certificate verification.

Update 2026-12-10: the `idr.openmicroscopy.org` "expired certificate" was a client-side chain-building effect (see [fsspec HTTP note](../stack/fsspec-aiohttp-zarr-io.md)); with the OS verifier the API answers. `uk1s3.embassy.ebi.ac.uk:443` still refuses TCP, so only the OME-Zarr pixel data remains unreachable.
