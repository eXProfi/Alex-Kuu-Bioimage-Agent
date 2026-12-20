# Third-party software and data

Bioimage Agent Studio is MIT-licensed. It depends on the open-source software
and public data listed below. Versions are the locked ones (`uv.lock`,
`web/pnpm-lock.yaml`); licence identifiers were read from the installed
package metadata on 2026-12-09 and completed on 2026-12-15 (task_0010) for
the packages added by later cards. Every Python package in the container keeps
its own licence files in its `*.dist-info` directory; the built web client
contains only the runtime web packages listed here.

## Python runtime (installed from `uv.lock`, shipped in the container)

| Package | Version | Licence | Role |
|---|---|---|---|
| Cellpose | 3.1.1.3 | BSD-3-Clause | Default segmentation engine (`nuclei` model) |
| PyTorch (CPU build) | 2.15.0+cpu | BSD-3-Clause (BSD-style; bundled components: Apache-2.0, BSD-2-Clause, BSL-1.0, ISC, MIT, Zlib) | Cellpose and bioimage.io model inference |
| bioimageio.core, bioimageio.spec | 0.12.0, 0.5.15.0 | MIT | `bioimageio` engine: RDF loading and validation, preprocessing, TorchScript adapter, tiling |
| xarray, dask | 2026.9.0, 2026.11.0 | Apache-2.0; BSD-3-Clause | Tensor and blocking layer under bioimageio.core |
| FastAPI | 0.166.0 | MIT | REST API |
| Starlette | 1.10.0 | BSD-3-Clause | ASGI toolkit under FastAPI |
| Uvicorn | 0.56.0 | BSD-3-Clause | ASGI server |
| Uvicorn `standard` extras: websockets, httptools, python-dotenv, PyYAML, uvloop (Linux and macOS only) | 17.4, 0.9.0, 1.2.4, 6.0.4, 0.24.0 | BSD-3-Clause, MIT, BSD-3-Clause, MIT, MIT or Apache-2.0 (uvloop, from its PyPI classifiers) | WebSocket events and fast HTTP parsing |
| watchfiles | 1.3.0 | MIT | Watch-folder analysis (`bia watch`, the Home watch folder) |
| psutil | 7.2.2 | BSD-3-Clause | Host telemetry of the Deploy & CI tab (task_0008) |
| truststore | 0.10.5 | MIT | TLS verification against the operating-system trust store (httpx and aiohttp) |
| Pydantic, pydantic-settings | 2.14.4, 2.16.4 | MIT | Domain models, `BIA_*` settings |
| mcp (official MCP Python SDK) | 2.3.0 | MIT | Product MCP server |
| zarr | 3.4.2 | MIT | OME-Zarr reading |
| numcodecs | 0.17.1 | MIT | Zarr chunk codecs |
| fsspec, aiohttp | 2026.9.0, 3.14.5 | BSD-3-Clause; Apache-2.0 AND MIT | HTTP access to remote OME-Zarr |
| tifffile, imagecodecs | 2026.4.11, 2026.3.6 | BSD-3-Clause | TIFF/OME-TIFF reading and writing, compression |
| scikit-image | 0.26.0 | BSD-3-Clause | Baseline engine, measurements |
| NumPy | 2.0.2 | BSD-3-Clause | Arrays |
| SciPy | 1.18.1 | BSD-3-Clause | Image processing (distance transform, labelling) |
| pandas | 3.1.2 | BSD-3-Clause | Measurement tables |
| Pillow | 13.0.0 | MIT-CMU | PNG reading, tiles and overlays |
| httpx | 0.29.0 | BSD-3-Clause | HTTP client (IDR API, stdio bridge, model downloads) |
| Typer | 0.29.3 | MIT | `bia` command line |
| platformdirs | 4.14.10 | MIT | Default per-user data directory |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | Cellpose dependency |
| fastremap | 1.21.0 | LGPL-3.0 | Cellpose dependency |
| fill-voids | 2.1.2 | LGPL-3.0-or-later | Cellpose dependency |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | Cellpose dependency (progress output) |
| certifi | 2026.11.20 | MPL-2.0 | CA certificate bundle |
| Matplotlib (with contourpy, cycler, fonttools, kiwisolver, pyparsing) | 3.11.2 | Matplotlib License (PSF-based; dependencies BSD-3-Clause, BSD, MIT) | Experiment figures, SVG and PNG at 300 dpi (task_0014) |
| scikit-learn (with joblib, threadpoolctl) | 1.10.0 (1.6.0, 3.8.0) | BSD-3-Clause | Object classifier (histogram gradient boosting, permutation importance), task_0015 |
| skops (with prettytable, wcwidth) | 0.16.0 (3.19.0, 0.9.6) | MIT (prettytable BSD-3-Clause, wcwidth MIT) | Classifier files in the skops format with a trusted-type allow-list; pickle refused |

Optional extra `tracking` (`uv sync --extra tracking`; not installed by default
and not in the container):

| Package | Version | Licence | Role |
|---|---|---|---|
| MLflow (with mlflow-skinny, mlflow-tracing) | 3.18.1 | Apache-2.0 | Run and evaluation tracking, experiment `bioimage-agent` |

Optional extra `microscope` (`uv sync --extra microscope`, task_0014; not
installed by default and not in the container):

| Package | Version | Licence | Role |
|---|---|---|---|
| bioio, bioio-base | 4.0.1, 4.0.3 | BSD-3-Clause | Reader plugin host for vendor formats |
| bioio-czi (with aicspylibczi 4.0.1) | 5.0.1 | GPL-3.0 (aicspylibczi GPL-3.0-or-later) | Zeiss CZI |
| bioio-nd2 (with nd2 0.12.1) | 2.5.0 | MIT (nd2 BSD-3-Clause) | Nikon ND2 |
| bioio-lif (with liffile 2026.4.11) | 3.2.0 | BSD-3-Clause | Leica LIF |
| bioio-bioformats | 1.3.2 | MIT | Olympus OIR and cellSens VSI through Bio-Formats |
| scyjava, jgo, JPype1 | 1.12.5, 3.3.3, 1.8.1 | Unlicense, Unlicense, Apache-2.0 | Java bridge of bioio-bioformats |
| ome-types | 0.7.0 | MIT | OME metadata model |
| Bio-Formats `ome:formats-gpl` (Java, fetched from Maven into `<cache_dir>/bioformats` on first use) | 8.5.0 | GPL-2.0-or-later | OIR and VSI decoding; needs a Java runtime the user installs |

bioio-czi, aicspylibczi and Bio-Formats are GPL. The product imports them only
when the user installed the `microscope` extra, and no wheel, image or bundle
of this project contains them; a redistributed build that bundles the extra
must comply with the GPL.

Optional extra `napari` (`uv sync --extra napari`, task_0006; installed by the
local `build.bat`/`build.sh` gate, not by default, not in CI and not in the container):

| Package | Version | Licence | Role |
|---|---|---|---|
| napari (with vispy, superqt, app-model, magicgui, napari-console, napari-svg) | 0.10.0 | BSD-3-Clause (magicgui, qtpy MIT) | Desktop viewer of `bia view` and Open in napari |
| napari-ome-zarr | 0.10.0 | BSD-3-Clause | Reads the `labels.ome.zarr` export |
| PyQt6, PyQt6-Qt6 | 6.12.1 | GPL-3.0-only (PyQt6), LGPL-3.0 (Qt 6) | Qt binding of napari |

PyQt6 is GPL-3.0. Only the user's own environment installs it, on request;
the project imports `napari`, never PyQt6, and distributes neither (no wheel,
image or bundle contains them). A redistributed build that bundles the
`napari` extra must either comply with GPL-3.0 or replace PyQt6 by PySide6
(LGPL-3.0, `napari[pyside6]`), which napari also supports.

The LGPL-3.0 packages (`fastremap`, `fill-voids`) and the MPL-2.0 packages
(`tqdm`, `certifi`) are used unmodified as separately installed Python
packages that can be replaced in the environment; their source code is
published on PyPI and their licence texts ship with them. The remaining
transitive Python dependencies are under permissive licences (MIT, BSD,
Apache-2.0, ISC, PSF; `email-validator`, pulled in by bioimageio.spec, is
under the Unlicense); `uv export --frozen --no-dev` lists them.

## Web client (bundled into `web/dist`)

| Package | Version | Licence | Role |
|---|---|---|---|
| React, React DOM | 19.3.1 | MIT | UI framework |
| OpenSeadragon | 6.1.1 | BSD-3-Clause | Deep-zoom image and label viewer |
| Apache ECharts (with ZRender) | 6.1.0 | Apache-2.0 (ZRender: BSD-3-Clause) | Histogram, scatter and gauges |
| TanStack Query, Table, Virtual | 5.108.7, 9.3.1, 3.14.33 | MIT | Server state, measurement table, virtualisation |
| i18next, react-i18next | 27.2.11, 18.0.3 | MIT | English and Russian localisation |
| zustand | 5.1.0 | MIT | Presentation state |
| Lucide icons (`lucide-react`) | 1.89.0 | ISC | Icons |
| Inter (`@fontsource/inter`) | 5.3.1 | OFL-1.1 | Interface font |
| JetBrains Mono (`@fontsource/jetbrains-mono`) | 5.3.1 | OFL-1.1 | Monospaced font |

Build and test tools that are not shipped: Vite 8.4.2 (MIT), TypeScript 7.0.2
(Apache-2.0), Vitest 5.1.2 (MIT), Playwright 1.65.2 (Apache-2.0),
`@axe-core/playwright` 4.14.1 (MPL-2.0), ESLint 10.16.0 with `@eslint/js`
10.0.1, typescript-eslint 8.75.0, `eslint-plugin-react-hooks` 7.1.1 and
`globals` 17.15.0 (MIT), `@typescript/typescript6` 6.0.2 (Apache-2.0, the
TypeScript 6 API that typescript-eslint parses with); Python: Ruff, pytest,
jsonschema (MIT), scikit-posthocs 0.19.0 (MIT) and statsmodels 0.15.0
(BSD-3-Clause, with patsy BSD-2-Clause) for the independent statistics check; uv (MIT OR Apache-2.0). CI also runs the GitHub Actions
listed in `.github/workflows/` and Anchore Syft (Apache-2.0) for the SBOM.

## Container base images

`python:3.12-slim-bookworm` (Debian bookworm packages under their own
licences; CPython under the PSF License) and, for the build stage only,
`node:24-bookworm-slim` (Node.js, MIT) and `ghcr.io/astral-sh/uv` (MIT OR
Apache-2.0).

## Models

| Asset | Source | Licence | Identity |
|---|---|---|---|
| Cellpose `nuclei` network `nucleitorch_0` | https://www.cellpose.org/models/nucleitorch_0 (downloaded by Cellpose 3.1) | BSD-3-Clause, distributed with Cellpose | SHA-256 `89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303`, 26 563 614 bytes |
| Cellpose `nuclei` size model `size_nucleitorch_0.npy` | https://www.cellpose.org/models/size_nucleitorch_0.npy | BSD-3-Clause, distributed with Cellpose | SHA-256 `a79107c9f284b569dd65f3a7363014d613a3403241c062822f07b6f026b4d3ef`, 3 627 bytes |
| bioimage.io model `affable-shark` ("NucleiSegmentationBoundaryModel", RDF version 1.2), files `rdf.yaml`, `weights-torchscript.pt`, `test_input_0.npy`, `test_output_0.npy` | https://hypha.aicell.io/bioimage-io/artifacts/affable-shark (artifact version `v0`); baked into the CPU image | CC-BY-4.0 | Weights SHA-256 `8410950508655a300793b389c815dc30b1334062fc1dadb1e15e55a93cbb99a0`, 115 899 173 bytes; all four pins in [docs/VERSIONS.md](docs/VERSIONS.md) |

Cellpose: Stringer, C., Wang, T., Michaelos, M. and Pachitariu, M. (2021),
"Cellpose: a generalist algorithm for cellular segmentation", Nature Methods
18, 100–106.

`affable-shark`: Constantin Pape (EMBL Heidelberg), BioImage Model Zoo, CC-BY-4.0,
concept DOI 10.5281/zenodo.5764892. Trained with torch-em (doi:10.5281/zenodo.5108853)
on the Data Science Bowl 2018 nuclei (Caicedo, J. C. et al. (2019), "Nucleus
segmentation across imaging experiments: the 2018 Data Science Bowl", Nature
Methods 16, 1247–1253); U-Net architecture: Ronneberger, O., Fischer, P. and
Brox, T. (2015), MICCAI, doi:10.1007/978-3-319-24574-4_28. The model is used
unmodified; this project adds its own seeded-watershed post-processing.

## Data

| Data | Licence and attribution |
|---|---|
| Image Data Resource (IDR) images, for example IDR 6001240 (study idr0062A) | Licence of the individual IDR study, recorded with the image. For idr0062 the IDR study annotations (project 801, read from `https://idr.openmicroscopy.org/webclient/api/annotations/?type=map&project=801` on 2026-12-15) state "License: CC BY 4.0 https://creativecommons.org/licenses/by/4.0/", "Copyright: Blin et al.", "Data DOI: 10.17867/10000125"; publication Blin, G., Sadurska, D., Migueles, R. P., Chen, N., Watson, J. A. and Lowell, S. (2019), "NesSys: a novel method for accurate nuclear segmentation in 3D", PLoS Biology, doi:10.1371/journal.pbio.3000388. Cite the study and Williams, E. et al. (2017), "Image Data Resource: a bioimage data integration and publication platform", Nature Methods 14, 775–781, doi:10.1038/nmeth.4326. Streamed on demand, not redistributed |
| Allen Institute for Cell Science nuc-morph dataset (substitute fixture F1-S) | Allen Institute for Cell Science Terms of Use (https://www.allencell.org/terms-of-use.html): research and non-commercial use with attribution; cite Dixon et al. (2024), bioRxiv, doi:10.1101/2024.06.28.601071. Streamed on demand, not redistributed |
| Synthetic nuclei images F2 and F2-XL | Generated by `bioimage_agent.fixtures` in this project (MIT) |
| BBBC039 v1 nuclei (evaluation fixture F3: 10 images and their annotation masks) | CC0 1.0 (https://bbbc.broadinstitute.org/BBBC039: "Copyright: CC0"). Requested citation: "We used image set BBBC039v1 Caicedo et al. 2018, available from the Broad Bioimage Benchmark Collection [Ljosa et al., Nature Methods, 2012]." Downloaded on demand by `bia fixtures fetch f3`, not redistributed. The batch fixture `b20` (test images 11–30 of the same split, `groundtruth/b20_bbbc039.json`) and the classifier sets `f3b` (training and validation splits plus test images 1–10, `groundtruth/f3b_bbbc039.json`) and `f3h` (test images 11–50, `groundtruth/f3h_bbbc039.json`) have the same licence and citation |
| BBBC006 v1 out-of-focus U2OS nuclei (best-focus fixture F6: site 1 of wells B03, E08, H13, K18, N23, 34 Hoechst planes each) | CC0 1.0 (https://bbbc.broadinstitute.org/BBBC006: "To the extent possible under law, Anne Carpenter has waived all copyright and related or neighboring rights to out-of-focus U2OS images and ground truth."). Requested citation: "We used the image set BBBC006v1 from the Broad Bioimage Benchmark Collection [Ljosa et al., Nature Methods, 2012]." Downloaded on demand by `bia fixtures fetch f6` (pins in `groundtruth/f6_bbbc006.json`), not redistributed |
| BBBC013 v1 (plate fixture F5: 96 wells of U2OS FKHR-EGFP translocation, two drugs in dose series) | CC BY 3.0 (https://bbbc.broadinstitute.org/BBBC013: "licensed under a Creative Commons Attribution 3.0 Unported License by Ilya Ravkin"). Requested citation: "We used image set BBBC013v1 provided by Ilya Ravkin, available from the Broad Bioimage Benchmark Collection [Ljosa et al., Nature Methods, 2012]." Downloaded on demand by `bia fixtures fetch f5`, converted locally to OME-TIFF, not redistributed |
| Vendor format samples of F5 (one CZI, ND2, LIF, OIR and VSI file) | CC BY 4.0, OME sample data (https://downloads.openmicroscopy.org/images/), each with its folder's `readme.txt` as source. Credits as recorded in `src/bioimage_agent/groundtruth/f5_plate.json`: CZI — Ledesma-Fernandez et al. (IDR idr0011, screen D); ND2 — Aryeh Weiss, Bar Ilan University; LIF — Michael Goelzer; OIR — Étienne Labrie-Dion; VSI — Aafke Gros (Zenodo 17590655). Downloaded on demand into `f5/vendor/` (with `SOURCES.txt`), not redistributed |
| BBBC038 v1 (Data Science Bowl 2018) H&E tissue nuclei (training fixture F4: 20 images of `stage1_train.zip` and their per-object masks) | CC0 1.0 (https://bbbc.broadinstitute.org/BBBC038: "Copyright: CC0"). Requested citation: "We used image set BBBC038v1, available from the Broad Bioimage Benchmark Collection [Caicedo et al., Nature Methods, 2019]." Downloaded on demand by `bia fixtures fetch f4`, not redistributed |

Fixture identities and URLs are recorded in
[tests/fixtures/README.md](tests/fixtures/README.md).

## Repository tooling (not part of the product)

The repository also carries engineering tooling for contributors and coding
agents. None of it is imported by the product, installed by `uv sync` or
shipped in an image.

| Path | Origin | Licence |
|---|---|---|
| `.agents/skills/caveman/SKILL.md` and `third_party/caveman/` | Caveman 4.1.0 skill text, https://github.com/JuliusBrussee/caveman at commit `b4ee71d557d96e3cbc14f88fa6e953a1362865f5` (`third_party/caveman/UPSTREAM.json`) | Apache-2.0 with retained historical MIT attribution (`third_party/caveman/LICENSE`, `LICENSE-MIT`, `NOTICE`) |
| `tools/deepseek-worker/` | Inactive DeepSeek coding-worker MCP 0.8.3 wheel, a customised build based on https://github.com/arizen-dev/deepseek-mcp | MIT (`tools/deepseek-worker/LICENSE`, Copyright (c) 2026 Igor Bobriakov) |
| `.agents/skills/`, `.claude/skills/`, `rules/`, `docs/` engineering method | The project's engineering kernel | MIT, as this repository (`.agents/skills/app-design/LICENSE.source.txt` names the same copyright holder) |
