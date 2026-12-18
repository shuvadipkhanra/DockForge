# GS23B — Versioned educational annotation presentation contract

Status: presentation-only candidate, `gs-annotation-presentation-v1`. Not a scientific exchange protocol, ProLIF adapter, output importer or verified ownership system. Only externally authored, inert educational presentation records are in scope. No molecular inputs, calculated annotations or conversion are supported by this contract.

## Record boundary

An explicitly selected existing JSON text preview in the active project's existing file list can contain this envelope. The existing file identity must be nonempty and unique across the active project's file list; an outer recorded project reference, if present, must match. The envelope is read-only. The application does not fetch any source file, resolve a path, call an external tool, or automatically assign an illustration to the selected structure. The pre-existing legacy `gs-static-annotations-v1` format remains supported with its prior unverified labeling; it is not upgraded or treated as a versioned envelope.

## Fields

All listed fields are required except `source.version`. Unknown fields in the envelope, source, source-file declarations and presentation drawing objects are rejected. JSON text is limited to 65,536 JS code units, with the same existing text/geometry bounds as the renderer. IDs are case-sensitive ASCII, 1–128 characters, beginning with an alphanumeric and continuing with alphanumerics, dot, underscore or hyphen.

| Field | Meaning and restriction |
|---|---|
| `schema` | Exact literal `gs-annotation-presentation-v1`; other versions rejected. |
| `record_id` | Author-recorded unique record identifier within the active project's JSON records. Duplicate envelope IDs rejected, including unsupported-version envelopes. Global uniqueness not certified. |
| `project_id` | Exact active project ID. Local consistency only; not independent ownership or proof that the content originated there. |
| `purpose` | Exact `educational-presentation`. |
| `source.name` | Recorded author or source software label, nonblank 1–80 characters. |
| `source.version` | Optional recorded version, nonblank 1–40 characters; otherwise explicitly not recorded. |
| `source.original_files` | 1–16 declarations, each with unique basename `name` (1–120 characters, no path separators or dot/dot-dot) and lowercase 64-hex `sha256`. These are **recorded declarations**; the referenced originals are not opened or independently hashed. The existing upload byte-integrity boundary remains separate. |
| `association_status` | Exact `unverified`. |
| `execution_verified`, `association_verified`, `scientifically_validated` | Required Boolean `false`. |
| `presentation` | Existing `gs-static-annotations-v1` object, with nonblank title (max 100) and provenance (max 140), 1–100 bounded annotations, optional illustration. Each annotation contains `label`, normalized `x`, `y`, optionally `category` (`note`, `guide`, `reference`). Illustration contains `segments` (max 200, numeric normalized `x1,y1,x2,y2`) and `labels` (max 100, `text,x,y`); at least one primitive. No extra fields. Existing text length, coordinate and XML-character checks apply. |

Text metadata is trimmed and rejects control characters; no arbitrary markup, embedded resources or scientific semantics. JSON parsing follows the platform parser; duplicate envelope record IDs are checked after parsing, not duplicate member names within JSON text. The contract is not a signature, global registry, authentication protocol or trust mechanism. A checksum-shaped declaration does not establish byte identity. Same-account tampering and replacement of an entire project are outside certification.

## Presentation and lifecycle

Only explicit selection of a locally consistent envelope renders a figure. No scientific association is made. Missing/invalid fields, unsupported schema, duplicate IDs, mismatching project and asserted verification fail closed. Project switching clears figure state. A newly added duplicate invalidates an existing display on refresh, and exports revalidate the active source; a late invalidation blocks a pending raster download. Required visible labels are `RECORDED ANNOTATIONS — UNVERIFIED` and `NOT A SELECTED-STRUCTURE RESULT`, plus recorded source/version, provenance note, record ID and recorded-checksum limitation. The optional provenance toggle cannot hide these for versioned envelopes. SVG description retains the recorded envelope metadata and full declared digests; PNG renders the visible labels, not a machine-readable provenance sidecar. No original data or identifiers are changed. The 3D viewer and existing export paths are preserved.

## Synthetic fixtures and tests

`tests/fixtures/annotation-presentation/valid.json` is an inert line-and-label example; `inert-note.txt` contains exactly `abc`. Its declaration is independently checked against the fixture in the Node test, not against arbitrary external files in the application. Tests use an isolated synthetic project object with ID `synthetic-project-a`; malformed variations are constructed in memory. This example has no molecular or scientific interpretation. See `tests/test_annotation_contract.cjs`. No actual external program is invoked.

## Compatibility and qualification limits

See `release/PROLIF-COMPATIBILITY.md` for the prior documentary review. Owner reports ProLIF 2.2.1 installed in base Conda with Python 3.12.10 and passing dependency consistency; Studio Python 3.12.16 is owner-reported. No runtime compatibility, connection or scientific validation established. Separate environments remain unchanged. No integration, package sharing, calculations, conversion, scientific association or scientific output is implemented. Future work would require independent evidence of artifact licensing, runtime compatibility and scientific validity from qualified personnel under separate authorization. No such work is authorized here.
