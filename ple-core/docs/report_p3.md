# P3 - Engineering Document Readers

## 1. Objective

P3 improves the shared PLE harness's ability to retrieve,
parse and understand engineering input documents.

The implementation converts heterogeneous engineering
files into text, structured tables and descriptive metadata
through the existing Doc interface.

The existing reader contract is preserved:

- parse_bytes(name, data, pages=None)
- await read_doc(bridge, path, pages=None)

Both Team A and Team B can use the readers after
synchronizing their copied cores.

## 2. Dataset inventory

An inventory of 1,600 candidate input files across 29 tasks
identified 22 input format categories.

| Format | Files |
|---|---:|
| PDF | 795 |
| XLSX | 284 |
| DOCX | 103 |
| CSV | 75 |
| EML | 56 |
| DXF | 48 |
| SEC | 45 |
| Markdown | 38 |
| PNG | 34 |
| TXT | 34 |
| Extensionless | 21 |
| XML | 20 |
| JSON | 14 |
| IFC | 7 |
| IES | 7 |
| FCStd | 6 |
| CC | 4 |
| Python | 3 |
| IDF | 2 |
| PLY | 2 |
| XLS | 1 |
| HH | 1 |
| Total | 1600 |

The inventory guided reader implementation and validation.
Representative real files were tested; the inventory count
does not imply that all 1,600 files were individually tested.

## 3. Reader architecture

The reader dispatcher identifies the input format and
selects the appropriate extraction implementation.

General document formats:

- PDF: native text, selected pages, embedded-image OCR,
  rendered-page OCR fallback and native table extraction.
- DOCX: paragraphs, headings, tables, headers and footers.
- XLSX: worksheets, cells, formulas, merged-cell metadata
  and sheet visibility.
- CSV: encoding and delimiter handling, quoted fields and
  structured records.
- XLS: legacy BIFF workbook extraction.
- EML: MIME decoding, headers, message bodies and
  attachment metadata.
- Images: OCR, image metadata and bounded resizing.
- Text and source files: encoding-aware text preservation
  and structured metadata where applicable.

Engineering-specific formats:

- DXF: CAD entities, layers, coordinates and attributes.
- SEC: section tables and source text.
- IES: photometric angles, candela values and metadata.
- IDF: EnergyPlus objects, fields and inline comments.
- PLY: point-cloud elements, properties and geometry
  summaries in the source coordinate frame.
- FCStd: stored FreeCAD document and object properties.
- IFC: BIM entities, objects, property sets, units,
  relationships and stored geometry parameters.

Specialist readers are separated into modules under
ple_core/readers/.

## 4. OCR and PDF processing

The implementation uses:

- RapidOCR and ONNX Runtime for CPU-based OCR.
- Pillow and NumPy for image preprocessing.
- pypdf for native PDF text extraction.
- pdfplumber for native structured table extraction.
- pypdfium2 for PDF page rendering.

OCR is bounded to control evaluation runtime.
High-resolution images are resized when required.

OCR model preparation is performed during installation
through ple_core.readers.ocr_setup.

The final image contains three OCR model files with a
combined footprint of approximately 30.28 MiB.

Offline OCR was verified inside a network-disabled,
read-only Linux container using a real OCR smoke test.

## 5. Large IFC document retrieval

The bridge imposes a bounded file-read size. Two IFC
documents exceeded the ordinary per-request limit.

The large IFC reader addresses this through:

1. Checking the source file size.
2. Creating a dedicated temporary directory.
3. Splitting the file into chunks of at most 8,000,000 bytes.
4. Retrieving chunks using the existing bridge operations.
5. Verifying individual chunk lengths.
6. Reassembling the document.
7. Confirming integrity with SHA-256.
8. Attempting temporary directory cleanup in a finally block.
9. Parsing the complete document using IfcOpenShell.

The maximum supported IFC input size is 40,000,000 bytes.
The bridge's individual read limit is unchanged.

### Real large IFC validation

| Metric | L1_HW_IFC | L3_HW_IFC |
|---|---:|---:|
| Original bytes | 25970730 | 37304738 |
| Transfer chunks | 4 | 5 |
| Entities identified | 508955 | 728579 |
| Total execution time (s) | 10.827 | 13.423 |
| Peak process RSS (MiB) | 591.13 | 722.41 |
| SHA-256 verification | PASS | PASS |
| Temporary file cleanup | PASS | PASS |

These tests used a protocol-limited local bridge adapter
executing real Linux commands under Docker resource
constraints. They are not live evaluator WebSocket tests.

## 6. Validation results

| Reader | Representative validation |
|---|---|
| PDF | Native, scanned and mixed content; rendering and tables |
| DOCX | 10 files; no missing original paragraphs |
| XLSX | 7 files; 913 cells with no mismatches |
| CSV | 72 cells with no mismatches |
| DXF | 11 files; 483 entities recovered |
| PNG | 34 files; 32 unique images; OCR performed |
| SEC | 45 files; 199 tables and 1573 rows |
| Text | 114 files; source text preserved |
| Extensionless | 21 files successfully processed |
| EML | 56 files; headers and bodies checked |
| XLS | 1 legacy workbook; 3257 rows and 23 columns |
| IES | 7 files; 551 candela values |
| IDF | 2 files; 1304 objects and 18335 fields |
| PLY | 2 files; 321487 vertices |
| FCStd | 6 files; stored properties checked |
| IFC | 5 smaller files and 2 large files |

The regression suite increased from an initial baseline
of 49 passing cases to 249 passing cases.

All reported results are local implementation validation
results, not competition scores.

## 7. Dependency and deployment validation

Additional pinned runtime dependencies:

- rapidocr==3.10.1
- onnxruntime==1.32.0
- numpy==2.5.5
- Pillow==13.0.0
- ezdxf==1.4.5
- xlrd==2.0.2
- pdfplumber==0.11.11
- pypdfium2==5.15.2
- ifcopenshell==0.8.5

The official submission kit successfully built an isolated
P3 harness with the following results:

- Compressed bundle: 336 MiB.
- Build-reported duration: 149 seconds.
- Total observed build command duration: about 242 seconds.
- Platform: Linux x86_64.
- Python: 3.12.13.
- Offline OCR: PASS.
- Dependency imports: PASS.
- Reader module imports: PASS.

The compressed bundle was below the 2 GiB limit.

Local Windows tests and Linux container validation were
performed separately.

## 8. Compatibility

The existing Doc interface and normal non-IFC file-read
behavior are preserved.

A small IFC writer compatibility fix was included because
installing IfcOpenShell activated the native IFC writer path.
The fix preserves project-name updates on existing models.

No changes to Team A or Team B harness strategies were
required for the shared reader implementation.

## 9. Limitations

- OCR can misrecognize characters, engineering symbols
  and table relationships.
- Native PDF table extraction is heuristic and does not
  guarantee correct recovery of every table.
- Image OCR does not reconstruct full drawing geometry.
- Spreadsheet formulas are not recalculated.
- EML attachments are described rather than recursively
  parsed.
- IFC and FreeCAD readers extract stored information
  without full geometry reconstruction or CAD recomputation.
- Large IFC parsing uses bounded structured extraction.
  Raw entity rows, geometry items and long cell values
  may be limited.
- Point-cloud and CAD coordinates remain in source units
  and coordinate frames.
- Large IFC retrieval requires a compatible Linux exec
  operation. Temporary cleanup is best-effort on failure.
- Downstream tool-output and context limits may truncate
  extracted content before it reaches the model.
- Final competition performance has not been measured
  by these implementation tests.

## 10. Team integration

After P3 is reviewed and merged, synchronize shared core
changes into each team's copied core using sync_core.py.

Each team's actual submission.yaml must also initialize
the OCR models during its installation phase. Updating the
shared template alone does not automatically update the
existing team submission configurations.

Recommended installation addition, after dependency setup:

    && cd {src}
    && /opt/harness/venv/bin/python -m ple_core.readers.ocr_setup

After synchronization, rerun team regression tests, the
official kit build, and offline harness validation.

The isolated P3 build is not a substitute for validating
the final combined Team A and Team B submissions.

