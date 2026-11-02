# Public MDRM snapshot

Source: Federal Reserve Micro Data Reference Manual CSV, originally downloaded for this course project in October 2026. The archive preserves the local snapshot used to build the catalog and run the recorded experiments. https://www.federalreserve.gov/apps/mdrm/download_mdrm.htm

Run `python scripts/prepare_data.py` to expand it into the path expected by the application. The script verifies the uncompressed SHA-256 digest. This historical metadata may contain references to multiple reporting forms and does not replace version-specific FR Y-9C instructions.

The separate schedule map in `data/upstream` originates from https://github.com/andenick/bank-data-dictionary under its MIT license. CSV headers retain source information where supplied.
