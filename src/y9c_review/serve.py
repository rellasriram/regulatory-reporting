"""Local review server. Open http://127.0.0.1:8080"""

from __future__ import annotations

import time

from flask import Flask, jsonify, request, send_from_directory, send_file, redirect

from y9c_review.graph_load import fetch_all, fetch_graph, graph_status, trace_line
from y9c_review.paths import WEB_DIR
from y9c_review.review import answer_question, build_session, save_decision


def create_app() -> Flask:
    app = Flask(__name__)

    @app.get('/impact')
    def impact_page():
        from urllib.parse import urlencode
        return redirect('/')

    @app.get('/implementation-ui.js')
    def implementation_script():
        return send_from_directory(WEB_DIR,'implementation-ui.js')

    @app.route('/api/implementation',methods=['GET','POST'])
    def implementation_data():
        from y9c_review.implementation import run,current
        try:
            options=request.get_json(silent=True) or dict(request.args)
            if request.method=='POST':options['persist']=True
            return jsonify(run(options) if request.method=='POST' else current(options))
        except (ValueError,KeyError,TypeError) as exc:return jsonify(error=str(exc)),400
        except Exception:
            app.logger.exception('Implementation analysis failed')
            return jsonify(error='Analysis did not complete. Check local model availability and source inputs. Previous results have not been replaced.'),503

    @app.put('/api/implementation/config')
    def implementation_config():
        from y9c_review.implementation import save
        body=request.get_json(silent=True) or {}
        try:return jsonify(save(body.get('config',{}),body.get('revision')))
        except (ValueError,KeyError,TypeError) as exc:return jsonify(error=str(exc)),400

    @app.post('/api/implementation/sources/<source_id>')
    def implementation_upload(source_id):
        from y9c_review.implementation import upload
        file=request.files.get('file')
        if not file:return jsonify(error='Choose a source file.'),400
        try:return jsonify(upload(source_id,file.read(),file.filename,request.form.get('label'),request.form.get('table')))
        except (ValueError,KeyError,TypeError) as exc:return jsonify(error=str(exc)),400
        except Exception:return jsonify(error='Source could not be read as the selected file type.'),400

    @app.get('/api/implementation/sources/<source_id>/download')
    def implementation_source_file(source_id):
        from y9c_review.implementation import config,source_path
        source=next((s for s in config()['sources'] if s['id']==source_id),None)
        if not source:return jsonify(error='Source not found'),404
        return send_file(source_path(source),as_attachment=True,download_name=source.get('filename') or source_path(source).name)

    @app.get('/project.css')
    def project_css():return send_from_directory(WEB_DIR,'project.css')

    @app.get('/project-ui.js')
    def project_js():return send_from_directory(WEB_DIR,'project-ui.js')

    @app.get('/api/change-inputs')
    def change_inputs():
        from y9c_review.changes import load_changes
        from y9c_review.documents import documents
        return jsonify(documents=documents(),notices=[{'id':key,'title':value['tab_title'],'text':'\n\n'.join(p['text'] for p in value['passages'])} for key,value in load_changes().items()])

    @app.get('/api/change-mdrms')
    def change_mdrms():
        from y9c_review.mdrm_impact import for_change,explain_change
        try:
            before,after,key=(request.args.get(k) for k in ('before','after','key'))
            result=for_change(before,after,key)
            if request.args.get('explain')=='1':result['assessment']=explain_change(before,after,key,result)
            return jsonify(result)
        except ValueError as exc:return jsonify(error=str(exc)),400

    @app.get('/api/impact-investigation/source/<name>')
    def investigation_source(name):
        from y9c_review.impact_investigation import initialize
        mapping,loans,capital=initialize()
        path={'mapping':mapping,'loans':loans,'capital':capital}.get(name)
        if path is None:return jsonify(error='Unknown investigation source'),404
        return send_file(path,as_attachment=True,download_name=path.name)

    @app.get('/api/impact-investigation')
    def impact_investigation():
        from y9c_review.impact_investigation import investigate
        try:return jsonify(investigate(request.args.get('document'),request.args.get('baseline')))
        except (ValueError,KeyError) as exc:return jsonify(error=str(exc)),400

    @app.get('/api/reporting-dictionary')
    def reporting_dictionary():
        from y9c_review.reporting_dictionary import listing,detail
        try:
            args=request.args
            return jsonify(detail(args.get('document'),args.get('baseline'),args['code']) if args.get('code') else listing(args.get('document'),args.get('baseline')))
        except ValueError as exc:return jsonify(error=str(exc)),400

    @app.get('/api/reporting-dictionary/source')
    def dictionary_source():
        from y9c_review.reporting_dictionary import listing,_sample_file
        try:
            data=listing(request.args.get('document'),request.args.get('baseline'))
            return send_file(_sample_file(data['items']),as_attachment=True,download_name='sample_reporting_positions.csv')
        except ValueError as exc:return jsonify(error=str(exc)),400

    @app.get('/api/trace-inventory')
    def trace_inventory():
        from y9c_review.trace_inventory import inventory
        try:return jsonify(inventory(request.args.get('document'),request.args.get('baseline')))
        except ValueError as exc:return jsonify(error=str(exc)),400

    @app.post('/api/analyze-change')
    def analyze_change():
        from y9c_review.change_analysis import analyze
        try:return jsonify(analyze(request.get_json(silent=True) or {}))
        except ValueError as exc:return jsonify(error=str(exc)),400
        except Exception:
            app.logger.exception('Transformer analysis failed')
            return jsonify(error='Atlas could not complete the comparison. Retry to run it again.'),503

    @app.post('/api/export/<kind>.xlsx')
    def export_excel(kind):
        from y9c_review.excel_export import XLSX_TYPE, comparison_xlsx, page_comparison_xlsx, reporting_field_xlsx

        exporters = {
            'comparison': (comparison_xlsx, 'FRY9C-change-review.xlsx'),
            'page-comparison': (page_comparison_xlsx, 'Atlas-page-comparison.xlsx'),
            'field': (reporting_field_xlsx, 'FRY9C-reporting-field.xlsx'),
        }
        if kind not in exporters:
            return jsonify(error='Unknown Excel export.'), 404
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='Select a completed result to export.'), 400
        export, filename = exporters[kind]
        try:
            output = export(data)
        except (AttributeError, KeyError, TypeError, ValueError):
            return jsonify(error='The result could not be exported. Refresh it and try again.'), 400
        return send_file(output, mimetype=XLSX_TYPE, as_attachment=True, download_name=filename)

    @app.get('/')
    def index():
        return send_from_directory(WEB_DIR, 'report-home.html')

    @app.get('/reports/<report>')
    def report_workspace(report):
        from y9c_review.report_workspaces import REPORTS

        if report not in REPORTS:
            return redirect('/')
        return send_from_directory(WEB_DIR, 'index.html' if report == 'fr-y9c' else 'report-home.html')

    @app.get('/report-home.js')
    @app.get('/report-home.css')
    def report_home_asset():
        return send_from_directory(WEB_DIR, request.path.lstrip('/'))

    @app.get('/api/report-workspaces')
    def report_workspaces():
        from y9c_review.report_workspaces import workspace_library

        return jsonify(workspaces=workspace_library())

    @app.post('/api/report-workspaces/<report>')
    def add_report_workspace(report):
        from y9c_review.report_workspaces import add_workspace

        try:
            add_workspace(report)
            return jsonify(added=True)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400

    @app.post('/api/report-workspaces/<report>/instructions')
    def index_report_instructions(report):
        from y9c_review.report_workspaces import index_instructions

        uploaded = request.files.get('file')
        if uploaded is None:
            return jsonify(error='Choose an Instructions PDF.'), 400
        try:
            return jsonify(index_instructions(report, uploaded.read(), uploaded.filename,
                                              request.form.get('reporting_month', '')))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except Exception:
            app.logger.exception('Report PDF indexing failed')
            return jsonify(error='The PDF could not be indexed. Check that it is unlocked and has selectable text.'), 400

    @app.get('/api/report-workspaces/<report>/compare')
    def compare_report_workspace(report):
        from y9c_review.report_workspaces import compare_instructions

        try:
            return jsonify(compare_instructions(report, request.args.get('before'), request.args.get('after')))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400

    app.config['MAX_CONTENT_LENGTH'] = 40 * 1024 * 1024

    @app.get('/review')
    def legacy_review():
        return redirect('/reports/fr-y9c')

    @app.get('/workspace.js')
    def workspace_script():
        return send_from_directory(WEB_DIR, 'workspace.js')

    @app.get('/atlas-ui.js')
    def shared_ui_script():
        return send_from_directory(WEB_DIR, 'atlas-ui.js')

    @app.get('/readable.css')
    def readable_style():
        return send_from_directory(WEB_DIR, 'readable.css')

    @app.get('/qa-ui.js')
    def qa_script():
        return send_from_directory(WEB_DIR, 'qa-ui.js')

    @app.get('/review.css')
    def review_style():
        return send_from_directory(WEB_DIR, 'review.css')

    @app.get('/workspace.css')
    def workspace_style():
        return send_from_directory(WEB_DIR, 'workspace.css')

    @app.errorhandler(413)
    def too_large(exc):
        return jsonify(error='PDF exceeds the 40 MB upload limit.'), 413

    @app.get('/api/documents')
    def document_list():
        from y9c_review.documents import documents
        return jsonify(documents())

    @app.post('/api/documents')
    def upload_document():
        from y9c_review.documents import ingest, ingest_instructions
        uploaded = request.files.get('file')
        if uploaded is None:
            return jsonify(error='Choose a PDF.'), 400
        try:
            raw = uploaded.read()
            if 'reporting_month' in request.form:
                return jsonify(ingest_instructions(raw, uploaded.filename, request.form['reporting_month']))
            return jsonify(ingest(raw, uploaded.filename, request.form.get('version', ''), request.form.get('kind', 'instructions')))
        except Exception as exc:
            app.logger.info('PDF extraction failed: %s', exc)
            return jsonify(error=str(exc) if isinstance(exc, ValueError) else 'PDF could not be parsed. Check that the file is an unlocked, text-based PDF.'), 400

    @app.post('/api/documents/import')
    def import_documents():
        from y9c_review.documents import import_historical
        return jsonify(import_historical())

    @app.get('/api/documents/<identifier>')
    def document_detail(identifier):
        from y9c_review.documents import get_document
        try:
            return jsonify(get_document(identifier))
        except ValueError as exc:
            return jsonify(error=str(exc)), 404

    @app.get('/api/documents/<identifier>/pdf')
    def document_pdf(identifier):
        from y9c_review.documents import STORE, get_document
        try:
            get_document(identifier)
        except ValueError as exc:
            return jsonify(error=str(exc)), 404
        return send_from_directory(STORE, identifier + '.pdf', mimetype='application/pdf')

    @app.get('/api/documents/<identifier>/pages/<int:page>.png')
    def document_page(identifier, page):
        import io
        import pymupdf
        from y9c_review.documents import STORE, get_document
        try:
            metadata = get_document(identifier)['document']
            if not 1 <= page <= metadata['pages']:
                return jsonify(error='Page is outside this document.'), 404
            with pymupdf.open(STORE / (identifier + '.pdf')) as pdf:
                source_page = pdf[page - 1]
                mark, phrase = request.args.get('mark', ''), request.args.get('phrase', '')
                if mark or phrase:
                    from y9c_review.comparison import mark_rects
                    for rectangle in mark_rects(source_page, mark.split(','), phrase.split('|')):
                        box = pymupdf.Rect(rectangle)
                        box.x0 -= 1.2; box.y0 -= 1.2; box.x1 += 1.2; box.y1 += 1.2
                        annotation = source_page.add_rect_annot(box)
                        annotation.set_colors(stroke=(.72, .28, 0), fill=(1, .72, .08))
                        annotation.set_border(width=1.4)
                        annotation.set_opacity(.72)
                        annotation.update()
                if request.args.get('edit_number'):
                    from y9c_review.comparison import validation_edit_rects
                    for rectangle in validation_edit_rects(
                        source_page, request.args['edit_number'], request.args.get('edit_target', ''),
                    ):
                        annotation = source_page.add_rect_annot(rectangle)
                        annotation.set_colors(stroke=(.72, .28, 0), fill=(1, .79, .20))
                        annotation.set_border(width=1.5)
                        annotation.set_opacity(.3)
                        annotation.update()
                if request.args.get('key'):
                    from y9c_review.comparison import section_pair, highlight_rects
                    before, after = request.args.get('before',''), request.args.get('after','')
                    side = request.args.get('side')
                    if side not in ('before','after') or identifier != (before if side=='before' else after):
                        raise ValueError('Invalid comparison source.')
                    old,new,a,b,diff = section_pair(before,after,request.args['key'])
                    section,indices = (a,diff['changed_a']) if side=='before' else (b,diff['changed_b'])
                    if section and section['page'] <= page <= section['end_page']:
                        for rectangle in highlight_rects(source_page,section,indices):
                            annotation = source_page.add_highlight_annot(rectangle)
                            annotation.set_colors(stroke=(1,.35,.35) if side=='before' else (.25,.55,1))
                            annotation.set_opacity(.35); annotation.update()
                png = source_page.get_pixmap(matrix=pymupdf.Matrix(1.7, 1.7), alpha=False).tobytes('png')
            response = send_file(io.BytesIO(png), mimetype='image/png', max_age=86400)
            return response
        except ValueError as exc:
            return jsonify(error=str(exc)), 404

    @app.get('/api/documents/<identifier>/graph')
    def document_graph(identifier):
        from y9c_review.implementation import unified_graph
        try:
            return jsonify(unified_graph(identifier))
        except ValueError as exc:
            return jsonify(error=str(exc)), 404

    @app.post('/api/documents/<identifier>/neo4j')
    def sync_document_graph(identifier):
        from y9c_review.neo4j_documents import sync
        try:
            return jsonify(sync(identifier))
        except ValueError as exc:
            return jsonify(error=str(exc)),404
        except Exception:
            app.logger.exception('Neo4j document mirror unavailable')
            return jsonify(error='Neo4j is unavailable. Start the project database with docker compose up -d. The local evidence graph still works.'),503

    @app.get('/knowledge-graph')
    @app.get('/reports/<report>/graph')
    def knowledge_graph_page(report=None):
        return send_from_directory(WEB_DIR, 'knowledge-graph.html')

    @app.get('/knowledge-graph.js')
    @app.get('/knowledge-graph.css')
    def knowledge_graph_assets():
        return send_from_directory(WEB_DIR, request.path.lstrip('/'))

    @app.route('/api/knowledge-graph/<identifier>', methods=['GET', 'POST'])
    def knowledge_graph_data(identifier):
        from neo4j.exceptions import DriverError, Neo4jError
        from y9c_review.knowledge_graph import graph_overview, neighborhood, query_graph, search_nodes

        try:
            if request.method == 'POST':
                data = request.get_json(silent=True) or {}
                return jsonify(query_graph(identifier, data.get('query') if isinstance(data, dict) else None))
            if request.args.get('search'):
                return jsonify(search_nodes(identifier, request.args['search']))
            if request.args.get('focus'):
                return jsonify(neighborhood(identifier, request.args['focus'], request.args.get('direction', 'both'),
                                             request.args.get('relationship', '')))
            return jsonify(graph_overview(identifier, (request.args.get('kind', 'schedule'),
                                                       request.args.get('after', ''))))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except Neo4jError as exc:
            return jsonify(error=exc.message), 400
        except (DriverError, OSError):
            return jsonify(error='The local Neo4j database is unavailable. Start Neo4j, then reload Atlas.'), 503

    @app.route('/api/knowledge-graph/<identifier>/investigate', methods=['GET', 'POST'])
    def knowledge_graph_investigate(identifier):
        from neo4j.exceptions import DriverError, Neo4jError
        from y9c_review.knowledge_graph import investigate, investigation_options

        try:
            if request.method == 'GET':
                return jsonify(investigation_options(identifier, request.args.get('schedule', '')))
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                raise ValueError('Choose a question and reporting scope.')
            return jsonify(investigate(identifier, data.get('question'), data.get('value'), data.get('item', '')))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except Neo4jError:
            app.logger.exception('Guided graph query failed')
            return jsonify(error='The graph investigation could not be completed.'), 503
        except (DriverError, OSError):
            return jsonify(error='The local Neo4j database is unavailable.'), 503

    @app.post('/api/knowledge-graph/<identifier>/chat')
    def knowledge_graph_chat(identifier):
        from neo4j.exceptions import DriverError, Neo4jError
        from y9c_review.graph_assistant import graph_answer

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='Enter a graph question.'), 400
        try:
            return jsonify(graph_answer(identifier, data.get('question'), data.get('context')))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except (DriverError, Neo4jError, OSError):
            app.logger.exception('Graph assistant query failed')
            return jsonify(error='The graph assistant could not read the report snapshot.'), 503

    @app.get('/api/documents/<identifier>/neo4j/field-checks')
    def neo4j_field_checks(identifier):
        from y9c_review.neo4j_documents import validation_paths

        try:
            return jsonify(validation_paths(identifier, request.args.get('code')))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400

    @app.post('/api/document-impact')
    def document_impact():
        from y9c_review.document_model import rank_impacts
        body = request.get_json(silent=True) or {}
        try:
            return jsonify(rank_impacts(body.get('before', ''), body.get('after', ''), body.get('key', '')))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        except Exception:
            app.logger.exception('Local evidence ranking unavailable')
            return jsonify(error='Local transformer unavailable. Run the existing training setup to cache all-MiniLM-L6-v2. Text comparison and the evidence graph remain available.'), 503

    @app.get('/api/compare/section')
    def compare_section():
        from y9c_review.comparison import section_comparison
        try:
            return jsonify(section_comparison(request.args.get('before',''),request.args.get('after',''),request.args.get('key','')))
        except ValueError as exc:
            return jsonify(error=str(exc)),400

    @app.get('/api/qa/status')
    def qa_status():
        from y9c_review.qa import status
        return jsonify(status())

    @app.post('/api/qa')
    def report_qa():
        from y9c_review.qa import answer
        body=request.get_json(silent=True) or {}
        try:
            return jsonify(answer(body.get('question',''),body.get('scope','latest'),body.get('model'),body.get('history',[]),body.get('mode','explain'),body.get('context')))
        except ValueError as exc:
            return jsonify(error=str(exc)),400
        except Exception:
            app.logger.exception('Report assistant failed')
            return jsonify(error='The local model could not complete this answer. Check that Ollama is running and try again.'),503

    @app.get('/api/compare')
    def document_compare():
        from y9c_review.documents import compare
        try:
            return jsonify(compare(request.args.get('before', ''), request.args.get('after', '')))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400

    @app.get("/api/session")
    def session():
        try:
            return jsonify(build_session(graph_status()))
        except FileNotFoundError as exc:
            return jsonify({"error": str(exc)}), 500

    @app.get("/app.js")
    def script():
        return send_from_directory(WEB_DIR, "app.js")

    @app.get("/api/schedules")
    def schedules():
        from y9c_review.ranker import schedule_choices

        return jsonify(schedule_choices())

    @app.get("/api/model")
    def model():
        from y9c_review.ranker import model_card

        return jsonify(model_card())

    @app.get("/api/report")
    def report():
        from y9c_review.ranker import report_schedule

        try:
            return jsonify(report_schedule(request.args["schedule"], request.args.get("change") or "ndfi-2026"))
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

    @app.post("/api/rank")
    def rank():
        from y9c_review.ranker import rank_schedule

        body = request.get_json(force=True)
        try:
            return jsonify(rank_schedule(body["schedule"], body["change"], body.get("text") or ""))
        except ValueError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400

    @app.post("/api/chat")
    def chat():
        from y9c_review.ranker import answer

        body = request.get_json(force=True)
        return jsonify(answer(body.get("change") or "ndfi-2026", body.get("question") or ""))

    @app.get("/api/graph/all")
    def graph_all():
        result = fetch_all()
        if not result.get('ok'):
            from y9c_review.graph_load import local_public_graph
            result = local_public_graph()
        return jsonify(result)

    @app.get("/api/graph")
    def graph():
        return jsonify(fetch_graph(request.args["change"], request.args.get("line") or None))

    @app.get("/api/trace")
    def trace():
        result = trace_line(request.args['line'])
        if not result.get('ok'):
            from y9c_review.graph_load import local_trace
            result = local_trace(request.args['line'], request.args.get('change', 'ndfi-2026'))
        return jsonify(result)

    @app.post("/api/run")
    def run():
        body = request.get_json(force=True)
        started = time.perf_counter()
        payload = build_session(graph_status())
        change = next(item for item in payload["changes"] if item["id"] == body["change"])
        graph = fetch_graph(body["change"], body.get("line"))
        top = change["lines"][0]
        elapsed = round((time.perf_counter() - started) * 1000)
        graph_bit = (
            f"Neo4j returned {len(graph['nodes'])} nodes and {len(graph['edges'])} relationships."
            if graph.get("ok")
            else f"Neo4j did not answer: {graph.get('error')}"
        )
        return jsonify({
            "elapsed_ms": elapsed,
            "summary": (
                f"Ranked {change['candidate_count']} lines in {elapsed} ms. "
                f"Top line is {top['schedule']} {top['line']}. {graph_bit}"
            ),
            "session": payload,
            "graph": graph,
        })

    @app.post("/api/decision")
    def decision():
        body = request.get_json(force=True)
        save_decision(body["change"], body["line"], body["decision"])
        return jsonify(build_session(graph_status()))

    @app.post("/api/ask")
    def ask():
        body = request.get_json(force=True)
        return jsonify(answer_question(body["change"], body.get("question", "")))

    return app


def main():
    app = create_app()
    from threading import Thread
    def warm_retrieval():
        try:
            from y9c_review.qa import corpus,encoder
            corpus();encoder()
        except Exception:app.logger.exception('Background assistant warmup unavailable')
    Thread(target=warm_retrieval,daemon=True).start()
    print("Review screen: http://127.0.0.1:8080")
    app.run(host="127.0.0.1", port=8080, debug=False)


if __name__ == "__main__":
    main()
