# Atlas: evidence → dictionary → reporting impact

Open http://127.0.0.1:8080. The blue dashboard has three connected workspace destinations. The dictionary contains the lineage graph, CASE comparison, source reconciliation and PDF evidence; there is no separate graph application or independent impact simulator.

## End-to-end investigation

1. **Change review.** Select baseline and selected instruction PDFs and run analysis. Filter by schedule, item wording and alignment quality. Select a changed item and inspect both highlighted original PDFs. Red marks removals; blue marks additions. A wording difference can reflect boundary or editorial changes rather than a new requirement.
2. **Trace implementation.** Click a linked MDRM chip or **Trace implementation**. The selected item and version pair travel into **Dictionary & impact**. The index narrows to exact associated identifiers; no unrelated calculation is substituted when an association is unresolved.
3. **Lineage & change impact.** Follow report → requirement → MDRM → CASE transformation → fields → physical tables → source files. Click a field for its definition, predicate change and dependent sample outputs. Click the transformation for its exact SQL; click a file for actual records. The change footprint distinguishes changed inclusion/source groups from unchanged exclusions and MDRM-specific applicability.
4. **CASE logic.** Inspect baseline and candidate SQL. Changed lines are highlighted. For configured loan-source mappings, ask the local model to review the selected instruction change and propose candidate inclusion categories/source scope. Validated candidate rules are executed; CASE SQL, record contributions and lineage refresh together. Proposals remain unapproved.
5. **Source records.** Reconcile each record's baseline/candidate contributions to the total. Inspect all source columns and meanings. Download and replace configured Parquet/CSV inputs using the displayed schema; validated replacement recalculates the dictionary. Generated staging examples can be downloaded as a CSV containing records for all generated contracts.
6. **Top down.** Enter an observed reporting value. The application shows observed minus candidate as an unexplained residual. Follow output → record reconciliation → source inputs → CASE classification → instruction evidence. An unexplained residual is an investigation item, not an automatic compliance finding.
7. **Report evidence / assistant.** Open original PDF references or return to the selected item's comparison. Continue to the report assistant with a contextual question. Fast mode retrieves excerpts; Explain mode invokes the installed local open model. Both offer source navigation.

## Sample reporting dictionary

Three detailed loan-source mappings are configured in `data/workspace/config.json`:

| MDRM | Source scope | Configured baseline → candidate, USD thousands |
| --- | --- | --- |
| BHCKJ454 | Consolidated sample NDFI scope | 100 → 625 |
| BHDMJ454 | Domestic booking-office filter | 100 → 325 |
| BHCKPV09 | Other-NDFI category filter | 100 → 125 |

Their CASE expressions reference amount, internal category, exclusion flags, source identity and MDRM-specific scope filters. Sources are `warehouse.loan_positions` (Parquet) and `staging.manual_adjustments` (CSV). SQLite examples use `__` in place of warehouse-schema dots. Model proposals change the shared category/source rule, so all three example outputs recalculate while individual mapping filters stay distinct.

For BHCKJ454, sample changed contributions are private equity +200, consumer credit +300 and adjustment +25. The real-estate and margin-loan records remain excluded. This produces +525. An observed value of 650 leaves +25 unexplained. Replacing adjustment 25 with 75 changes the candidate to 675 and the residual to −25.

Every other discovered identifier receives an explicitly **generated staging contract** and three synthetic records in `data/workspace/dictionary/reporting_positions.csv`. Its executable CASE uses MDRM attribution, a baseline/candidate eligibility flag and an amount. These are illustrative staging contracts, not official regulatory formulas, reconstructed historical classifications or institutional mappings. Eligibility must be replaced by verified business logic before actual implementation. The UI identifies unresolved item associations and distinguishes explicit PDF identifiers from study-catalog links.

## Neo4j

Expand **Explore the same lineage in Neo4j**. The same dictionary contracts are mirrored with the versioned evidence: configured CASE expressions and generated-contract labels are retained. Refresh the snapshot, copy a bounded read-only query, and open Neo4j Browser. Queries cover source lineage, PDF provenance, shared-field dependencies, history and dictionary coverage. Generated staging nodes are explicitly marked sample data.

## Model scope

The MiniLM transformer plus learned head ranks 28 study items, separately from report-wide identifier extraction and generated dictionary coverage. Scores are not calibrated probabilities. Exact PDF changes, model relevance, model proposals, synthetic classification inputs and executed arithmetic are distinct artifacts. Structural extraction and effective-date applicability require source review.


## MDRM-first change review and question context

Change review now starts with report-wide MDRM attribution, not word counts. The overview links each identifier to changed item or applicability context. For a selected section, **Affected MDRMs** distinguishes exact item associations, inherited parent scope, explicit references, schedule-wide guidance and additional full-report MiniLM candidates. The local model explains the baseline/selected reporting meaning and proposes review actions. Association, similarity and model interpretation remain review candidates rather than confirmed substantive impact. **Highlighted PDFs** retains the original comparison beside this interpretation.

Every listed MDRM has **Trace end to end**, including identifiers outside the classifier's 28-item study scope. The dictionary can filter linked changed requirements, no detected change link, or all identifiers. A synthetic candidate result difference is not itself evidence of a regulatory change.

Form extraction resolves mnemonics using column prefix coordinates, including prefix changes midway down a page. The local MDRM CSV supplies definitions and effective-date metadata, cached by file revision. Unresolved item associations remain explicitly unresolved rather than being guessed.

The assistant carries the selected identifier, schedule and item into retrieval, adds available parent-item applicability, and supports explicit questions about another identifier/schedule. `[1]` etc. open original PDF evidence; `[M]` opens the local MDRM definition; `[D]` opens the executed sample dictionary. These sources are distinct: sample CASE inputs cannot establish a regulatory requirement. Generic report questions override the current item where appropriate. Unknown identifiers do not inherit the previously selected item's answer.


The primary review count excludes identifiers linked only through broad schedule guidance. Those contexts remain available for applicability review, but do not label the whole report as directly impacted. The dictionary's “No linked change detected” filter means no changed line-item association was resolved; it is not a certification that the item is unaffected. Trace any identifier through its sample implementation, regardless of change status.

For sample-data questions, exact calculated facts take precedence over generated narrative. If the local model drops sample provenance, omits `[D]`, or expresses USD-thousands contributions as raw dollar amounts, the assistant returns the executed sample CASE, sources and record contributions instead. Unresolved identifiers do not inherit a prior item's context.


## Published validation relationships

The instructions' edit/check appendices are now parsed separately as published evidence. Each row retains edit type/number, effective dates, published target item/MDRM, referenced MDRMs, text and original PDF page. Canonical item matching uses known instruction/form identities and retains an unresolved printed target rather than guessing. These rows enrich MDRM context beyond codes printed in form columns.

The lineage view shows **Published report validation dependencies**: inputs referenced by checks for the selected MDRM, and other targets whose checks reference it. Click any MDRM to continue tracing, or open the original published check PDF. These are relationships among reported values; they do not replace illustrative internal CASE transformations. The Neo4j workbench includes a published-dependency query, and synchronization mirrors the same check nodes and relationships.

### Business and developer impact briefs
The Impact investigation now provides a business decision brief and developer change brief for the selected MDRM. Both use executed record contributions. Developer review includes changed predicates, source hashes, and record-level regression expectations. Export impact pack saves these with CASE SQL, version identifiers, and evidence references. Expectations describe the current sample scenario and are not an independent regulatory acceptance test.

The labeled knowledge graph connects the selected report item to its CASE, input columns, and source tables. Dashed edges represent published validation dependencies; solid blue edges represent sample implementation lineage. Click a related MDRM to continue investigating, or a calculation/source node to inspect SQL/records. The neighborhood displays up to three related MDRMs per side; the full extracted checks remain available below, in the dictionary export, and through bounded Neo4j queries.

### Validation graph semantics
The PDF relationship view groups MDRMs under explicit published validation-check nodes. All members of each check are displayed, with original expressions and highlighted PDF evidence. These are check-membership relationships, not pairwise calculation dependencies. Sample implementation lineage is collapsed separately and is not derived from the check expressions. The previous HC-C item 4 sample roll-up has been removed: an inequality in edit 2315 does not establish an equality. Generated contracts calculate only their selected identifier from independent synthetic records.

### Explaining schedule associations
Change-review rows display a visible “Why linked” explanation independently of model interpretation. Direct form associations explain the printed prefix plus field identifier; child-item associations explain the parent-to-child path. A source button opens the form line or instruction reference. Validation-only and semantic candidates remain separately labeled, and semantic relevance is not treated as proof of schedule membership. Provenance colors are accompanied by text labels.

### BHDM1766 connected impact investigation
Select BHDM1766 in Impact. Choose “Start from the instruction change” or “Start from the financial movement.” The five steps connect HC-C item 4 exclusion evidence, the form identifier, a margin-facility classification and reporting predicate, affected accounts, and reporting/capital reconciliation. Inputs and mappings live in `data/workspace/investigations/commercial_lending/`. Recalculate reads those files again; export retains rules, source hashes, account results, versions, and evidence pages.

This is an implementation remediation scenario: the assumed existing mapping excludes purpose_code SECURITIES but misses margin products coded BUSINESS. The reviewed mapping explicitly excludes derived margin_loan = 1. The instruction text names margin loans inside the C&I exclusion list, not as a new inclusion. No new capital risk weight is inferred. C&I-attributed RWA moves with the classification; total portfolio RWA is conserved under the configured capital inputs. Historical implementation, entity scope, classifications and capital inputs require validation before production use. Adjacent versions that both explicitly name margin loans do not manufacture a new financial impact.

The affected-account step now uses a selectable facility list with a decision inspector: existing purpose test, margin classification, reviewed reporting decision, and expandable capital inputs. “All accounts” includes unchanged controls. Financial reconciliation separates reporting classification from RWA attribution, shows opening → account-level transfer → closing, identifies the offset destination, and reconciles a conserved subtotal. Account links on the bridge open that exact facility in the account inspector.
