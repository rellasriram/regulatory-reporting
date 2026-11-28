# Atlas workspace walkthrough

Start with the [README setup](../README.md#reproducible-demo), then open [Atlas](http://localhost:8080/).

## Review a FR Y-9C change

1. Open **FR Y-9C** from **All reports**. In **Change review**, choose **April 2025** as the baseline and **September 2026** as the version under review. Select **Compare versions**.
2. Pick **HC-C** under **Schedule**, then choose a changed item. Open the source PDF pages to check the wording and the match between versions.
3. Select an MDRM (a reporting field identifier). Inspect its documented connection and, where a model score is available, the inputs and contributions behind the score. Relevance orders the evidence to review. Applicability, effective date, and reporting impact determine the action to take.
4. Select **Open in Knowledge graph** to start from that MDRM. Use **Reporting fields** to look up a definition or original PDF reference. Use **Export Excel** in Change Review to download the comparison.

## Explore connected evidence

Start Neo4j as described in the [README](../README.md#optional-services-for-the-full-app-demo). In Atlas, open **Knowledge graph** for the selected report version and choose **Build graph** if the snapshot has not been created.

- Use **Ask the graph** to select a schedule or line item, a source table, or an MDRM. The answer table and graph show the paths that matched your question.
- Right-click a node to drill up, drill down, or isolate it. Search by MDRM code or label to focus the scene on a different node.
- Ask the **Graph assistant** which columns supply a field or which published checks reference it. Open **Cypher executed** to inspect the read-only query. Published validation nodes link to highlighted PDF pages where available.

Configured source lineage and generated reporting records are labeled separately from published regulatory evidence.

## Add another report

From **All reports**, select **Add report** and choose an FFIEC form. Open its workspace, follow the official current or historical link, and upload Instructions PDFs by effective month. One indexed version is enough to build an evidence graph. Two are needed for **Compare versions**. The FFIEC comparison is page-based. Review the cited originals if wording moved between pages.

## Inspect research results

Run the [reproduction command](../README.md#2-generate-the-research-results) and open `output/pipeline/index.html`. Use the links beside each table to inspect the Python code, download CSVs, or examine the underlying JSON.
