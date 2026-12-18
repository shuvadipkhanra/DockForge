# GS19A — ProLIF compatibility assessment

**Disposition: documented, not integrated or qualified.** Review and Visualization Edition is v1.0.0 (GS24A), an unaccepted candidate. This assessment is descriptive only; no scientific processing, environment edits, package installation, imports or operational tests were performed.

## Recorded owner environment (not independently measured)

| Item | Owner report |
|---|---|
| ProLIF | 2.2.1 |
| Environment | base Conda |
| Python in base | 3.12.10 |
| Dependency consistency | Passed on owner's laptop (reported for the ProLIF environment; raw output not supplied) |
| GNINA Studio Python | 3.12.16 |

The two reported interpreter versions share the Python 3.12 minor series, but are distinct environments. This is not evidence that installed packages, binary extensions or their transitive dependencies are compatible. A passing dependency check in base is not a passing dependency check for gnina-studio. Builder results refer to the shared test environment, not either owner prefix.

## Upstream documentation review (2026-12-09)

- The official release history identifies ProLIF 2.2.1 (2026-07-27), with later 2.2.2/2.2.3 releases recorded. The owner version is recorded as supplied, not described as the latest.
- Upstream describes ProLIF as a molecular interaction fingerprint library. Its documentation identifies structured molecular objects (RDKit and MDAnalysis), file-backed molecular representations and residue identifiers; these are not equivalent to arbitrary uploaded byte records or static SVG annotations. The documentation also describes structured fingerprint results. This is a description of upstream capabilities, not implemented Studio features, an input compatibility matrix, or a processing workflow.
- The upstream project metadata declares Apache-2.0 and Python >=3.10, with a Python 3.12 classifier. Adjacent version documentation also identifies the Apache 2.0 license. The logo has a separate CC BY 4.0 attribution. The exact 2.2.1 package metadata and version-specific documentation could not be directly retrieved in this review, so the general metadata cannot certify the installed artifact's license or interpreter requirements.
- Current application requirements remain unchanged; ProLIF is not imported, bundled, or declared as a dependency. No license is granted or inferred for the application itself. Public redistribution requires a separate review of exact installed and distributed artifacts and third-party notices.

## Interoperability limitations and future qualification gates

The existing application stores original bytes and checksums, scoped project records and explicitly recorded or educational presentation annotations. These records are not verified molecular associations or calculated interactions. A future separately authorized assessment would require independently qualified support, exact environment and artifact evidence, reviewed data/provenance boundaries, compatibility and licensing evidence, and independent scientific validation. No runtime bridge, conversion rules, scientific processing procedure, implementation design, package pinning or execution authorization is proposed here. Keep the environments independent; do not share package directories through PYTHONPATH. The current review launcher remains unchanged. No compatibility or scientific performance claims are established. All three verification flags remain false.

## Official sources and retrieval limits

- Official GitHub release listing: https://github.com/chemosim-lab/ProLIF/releases (v2.2.1 entry).
- Official package index: https://pypi.org/project/prolif/ (release history and logo notice).
- Current upstream project metadata: https://github.com/chemosim-lab/ProLIF/blob/master/pyproject.toml (not a 2.2.1 lockfile).
- Official version-adjacent documentation: https://prolif.readthedocs.io/en/v2.2.0/ and https://prolif.readthedocs.io/en/v2.2.2/source/modules/input.html (general representation categories, not a 2.2.1 certification).
- Official changelog: https://prolif.readthedocs.io/en/v2.2.2/source/changelog.html (release history and later fixes; no upgrade recommendation).
- Direct requests for https://pypi.org/project/prolif/2.2.1/, https://prolif.readthedocs.io/en/v2.2.1/ and the tagged project metadata did not return content in the available web retrieval. Exact 2.2.1 installed metadata, licensing and compatibility remain to be checked locally by qualified personnel.

## GS20A status distinction

| State | Status |
|---|---|
| Installed | Owner reports ProLIF 2.2.1 in base Conda, Python 3.12.10, dependency consistency passed; not independently measured. Studio Python 3.12.16 is owner-reported. |
| Compatible | Not established; same Python minor version does not establish environment or binary compatibility. |
| Connected | No; not integrated or imported by the application. |
| Scientifically validated | No; no qualification performed and all three scientific verification flags remain false. |

Static educational and recorded illustrations are presentation-only and never identified as ProLIF-generated results. Original GS19A assessment above remains intact. No environment changes or new scientific processing.

## GS21A documentary disposition

The owner-reported base Conda installation of ProLIF 2.2.1 and the reported Python versions (3.12.10 in base, 3.12.16 in Studio) are preserved as records, not independently measured facts. No additional upstream or installed-artifact evidence was collected for GS21A. Installed (reported) is distinct from compatible (unqualified), connected (no), and scientifically validated (no). Separate environments remain mandatory; no package sharing or changes to inherited paths or dependencies are proposed. The outstanding qualification requirements are evidence of exact installed artifacts and licenses, environment and binary compatibility evaluated by qualified personnel, documented interface/provenance expectations and independent runtime and scientific validation under separate authorization. No runtime bridge, integration design or processing workflow is provided. Static educational figures and simulated job activity are not ProLIF output. Scientific execution and all three false verification flags remain unchanged.

## GS22A — retained qualification boundary

The prior documentary review remains intact; no upstream searches or installed-artifact checks were repeated. Installation (ProLIF 2.2.1 in base, Python 3.12.10) and dependency consistency (base pass) are owner-reported. Studio Python 3.12.16 is owner-reported. Exact artifact and environment/runtime compatibility are not established. No connection, scientific validation or integration exists. A separately authorized qualified review would need exact installed-artifact and licensing evidence, environment compatibility evidence, agreed provenance and representation boundaries, independent runtime qualification and independent scientific validation. No runtime design, scientific workflow, package sharing or integration procedure is proposed. Recorded illustrations are explicitly not verified selected-structure results; static educational drawings and simulated activity are not ProLIF output. Separate Conda environments and all three false verification flags remain unchanged.

## GS23B — Presentation readiness only

Prior documentary assessment retained without repeated upstream review. Owner-reported ProLIF 2.2.1, base Python 3.12.10, passing base dependency check and Studio Python 3.12.16 are recorded metadata, not Builder-tested compatibility. The generic inert educational envelope in `docs/ANNOTATION-PRESENTATION-V1.md` defines only local presentation metadata; it is not a ProLIF format, integration adapter, scientific annotation schema or processing workflow. Runtime and scientific qualification, exact installed artifact and licensing evidence and independent verification remain outstanding. Separate environments unchanged; ProLIF not connected, no scientific validation and all three verification flags false.
