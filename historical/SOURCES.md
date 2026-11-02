# Official source PDFs

Downloaded November 1, 2026 from the [Federal Reserve FR Y-9C reporting page](https://www.federalreserve.gov/apps/reportingforms/Report/Index/FR_Y-9C).

- `FR_Y9C_Instructions_20260930.pdf`: September 2026 instructions, https://www.federalreserve.gov/apps/reportingforms/Download/DownloadAttachment?guid=698a2ee2-3603-4151-ac3e-49d695e29e8f
- `FR_Y9C_Instructions_20260630.pdf`: June 2026 instructions, https://www.federalreserve.gov/apps/reportingforms/Download/DownloadAttachment?guid=e923e1b8-45bd-44ca-9670-b23d0b0a3dd0
- `FR_Y9C_Form_20260930.pdf`: current form retrieved on the same date, https://www.federalreserve.gov/apps/reportingforms/Download/DownloadAttachment?guid=dd598245-8cad-4674-917a-56235b919d88

The filenames use the corresponding quarter-end reporting date as the version label. Individual pages can carry earlier revision dates; do not interpret those page dates as the effective date of the entire instruction book. Download attachment URLs are regulator-managed and may change.

Place additional instructions here with effective dates in filenames (`YYYYMMDD` or `YYYY-MM-DD`), then use **Document library → Import historical folder**, or `PYTHONPATH=src .venv/bin/python -m y9c_review.documents`. A `Form` token selects reporting-form extraction; a `supplement` token selects supplemental material. Other PDFs are treated as instructions. The upload dialog lets you set the type and date explicitly.

- `FR_Y9C_Instructions_20250401.pdf`: historical instructions linked under March 2025 on the Federal Reserve page, with a cover stating **Effective April 2025**. The stored date uses April 1 to represent that month, not an independently stated day-level effective date. https://www.federalreserve.gov/apps/reportingforms/Download/DownloadAttachment?guid=d036ea09-75d3-4f2f-8fe3-0f43c76d2f70
