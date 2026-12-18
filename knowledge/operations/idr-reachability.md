# IDR reachability from the development machine

Verified 2026-12-09 by direct TCP/TLS probes (Python `socket`, `urllib` with default certificate verification).

- `uk1s3.embassy.ebi.ac.uk:443` (IDR public OME-Zarr on EMBL-EBI Embassy S3): TCP connection refused; port 80 times out.
- `idr.openmicroscopy.org:443`: TCP connects, but TLS fails with "certificate has expired".
- Reachable at the same time: PyPI, npm registry, `www.cellpose.org` model downloads, GitHub/GitLab raw content, `download.pytorch.org`, `allencell.s3.amazonaws.com`, `data.broadinstitute.org` (BBBC), Docker Hub.

Consequence: fixture F1 (IDR image 6001240, idr0062A) cannot be fetched here. task_0002 records the blocker and uses a reachable public OME-Zarr substitute ([task card](../../docs/tasks/done/task_0002_first_slice.md), [fixtures](../../tests/fixtures/README.md)).

Retry signal: TCP 443 to `uk1s3.embassy.ebi.ac.uk` accepted and a valid certificate on `idr.openmicroscopy.org`. Limits: a single machine and network on one date; not evidence of a global outage. Never work around it by disabling certificate verification.

Update 2026-12-10: the `idr.openmicroscopy.org` "expired certificate" was a client-side chain-building effect (see [fsspec HTTP note](../stack/fsspec-aiohttp-zarr-io.md)); with the OS verifier the API answers. `uk1s3.embassy.ebi.ac.uk:443` still refuses TCP, so only the OME-Zarr pixel data remains unreachable.

Update 2026-12-18 (resolved): EMBL-EBI serves the IDR bucket from `livingobjects.ebi.ac.uk` under the same keys (`/idr/zarr/v0.4/<study>/<id>.zarr`), and the IDR OME-NGFF sample catalogue links there. `uk1s3.embassy.ebi.ac.uk` (193.62.54.231) answers ping and traceroute through Janet, but TCP 443 is refused both from this machine and from an independent network, and port 80 times out, so the outage is server-side. The product now resolves IDR images to the new host. The bucket holds OME-Zarr only for selected images (2 of 11 in dataset 7754); other IDR images return `SOURCE_INVALID` "no public OME-Zarr".
