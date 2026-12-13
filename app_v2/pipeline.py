"""Single-owner, bounded synchronous DPR review pipeline. No automatic engineering approval."""
from __future__ import annotations
import json,os,re,threading,uuid
from collections import Counter
from pathlib import Path
from app_v2.db import LocalIngestion,EngineeringValidation,FindingsGenerator
from dpr_database_v2.backend.app.db.common import path_in,js,now
from dpr_database_v2.backend.app.db.local_ingestion import verified_bytes

class PipelineBusy(RuntimeError): pass

class MasterPipeline:
    def __init__(self,db,semantic,ocr_factory=None,docling=None,vlm_factory=None):
        self.db=db;self.semantic=semantic;self._gate=threading.Lock();self._active=None
        self.ocr_factory=ocr_factory;self.docling=docling;self.vlm_factory=vlm_factory
    def _journal(self,run):
        if str(uuid.UUID(run))!=run:raise ValueError("Invalid run identifier")
        return path_in(self.db.root,"runs/"+run+"/extracted/master-pipeline.json")
    def status(self,run):
        p=self._journal(run)
        if not p.is_file():raise ValueError("Pipeline status not found")
        value=json.loads(p.read_text(encoding="utf-8"))
        if value["status"]=="processing" and self._active!=run:
            value["status"]="interrupted";value["retry_required"]=True
        return value
    def run(self,run,*,file_ids=None,ocr=True,semantic=True,max_ocr_pages=None,max_passages=None,
            schedule_pairs=None,rule_targets=None,max_findings=2000,gis_checks=None,visual_tables=None,
            audit_profile="standard",cad_depth="standard",hygiene=False,cad_vlm=False,seed_curated_rules=False,max_vlm_pages=None):
        if not self._gate.acquire(blocking=False):raise PipelineBusy("Another master pipeline is active")
        self._active=run
        try:
            if audit_profile not in ("standard","full_dpr"):raise ValueError("Unsupported audit_profile")
            if cad_depth not in ("standard","exhaustive"):raise ValueError("Unsupported cad_depth")
            full_dpr = audit_profile == "full_dpr"
            eff_ocr = (500 if full_dpr else 10) if max_ocr_pages is None else max_ocr_pages
            eff_passages = (5000 if full_dpr else 100) if max_passages is None else max_passages
            eff_vlm = (25 if cad_depth == "exhaustive" else 5) if max_vlm_pages is None else max_vlm_pages
            for val,lo,hi in ((eff_ocr,0,500),(eff_passages,0,5000),(max_findings,1,2000),(eff_vlm,0,100)):
                if type(val) is not int or not lo<=val<=hi:raise ValueError("Pipeline budget outside supported bounds")
            run_hygiene = bool(hygiene or full_dpr)
            run_cad_vlm = bool(cad_vlm or full_dpr)
            run_seed_rules = bool(seed_curated_rules or full_dpr)
            self.db.get_run(run)
            # Initialize semantic outside DB lock to avoid init-lock/DB-lock inversion.
            semantic_ready=False; semantic_reason=None
            if semantic:
                if self.semantic is None or not self.semantic.is_enabled:semantic_reason="Semantic model unavailable"
                else:
                    try:self.semantic._get_repo();semantic_ready=True
                    except Exception:semantic_reason="Semantic initialization failed"
            # Each repository, vector, ingestion, OCR, validation, and finding call acquires db.lock
            # only for its own short DB transaction so read endpoints stay responsive during long runs.
            return self._run_locked(run,file_ids,ocr,semantic,semantic_ready,semantic_reason,eff_ocr,eff_passages,schedule_pairs or [],rule_targets or [],max_findings,gis_checks or [],visual_tables or [],audit_profile,cad_depth,run_hygiene,run_cad_vlm,run_seed_rules,eff_vlm)
        finally:self._active=None;self._gate.release()
    def _run_locked(self,run,file_ids,ocr_enabled,semantic_requested,semantic_ready,semantic_reason,ocr_budget,passage_budget,pairs,targets,limit,gis_checks,visual_tables,audit_profile="standard",cad_depth="standard",run_hygiene=False,run_cad_vlm=False,run_seed_rules=False,max_vlm_pages=5):
        db=self.db;db.get_run(run)
        manifest={f["file_id"]:f for f in db.list_files(run)}
        selected=list(manifest) if file_ids is None else list(file_ids)
        if not selected or len(selected)>100 or len(set(selected))!=len(selected) or any(f not in manifest for f in selected):raise ValueError("Select 1 to 100 distinct registered files")
        if sum(manifest[f]["size_bytes"] for f in selected)>1024*1024*1024:raise ValueError("Selected files exceed 1 GiB pipeline budget")
        if len(pairs)>30 or len(targets)>50:raise ValueError("Too many comparison or rule targets")
        for a,b in pairs:
            if a==b or a not in selected or b not in selected:raise ValueError("Schedule pair must contain distinct selected files")
        rules={r["requirement_id"]:r for r in db.op.rows("SELECT * FROM requirements WHERE run_id=?",(run,))}
        for rid,fid in targets:
            if rid not in rules or fid not in selected:raise ValueError("Rule target must use a registered rule and selected file")
        if len(gis_checks)>20:raise ValueError("Too many GIS checks")
        gis_rows={r["record_id"]:r for r in db.analytical.list_rows(run,"kmz_features")}
        for g in gis_checks:
            kind=g["kind"];rid=g["record_id"];other=g.get("other_record_id");dem=g.get("dem_file_id")
            if rid not in gis_rows or gis_rows[rid]["file_id"] not in selected:raise ValueError("GIS record must belong to selected files")
            design=g.get("design_file_id")
            if kind in ("alignment","land_coverage") and (other not in gis_rows or gis_rows[other]["file_id"] not in selected or dem is not None or design is not None):raise ValueError("Select two geometry records")
            if kind=="terrain" and (dem not in selected or other is not None or design is not None):raise ValueError("Select registered DEM source")
            if kind=="gradient" and (other is not None or dem is not None or design is not None):raise ValueError("Gradient requires one profile")
            if kind=="earthwork" and (dem not in selected or design not in selected or dem==design or other is not None):raise ValueError("Select distinct registered ground and formation rasters")
        if len(visual_tables)>10 or sum(t["end_page"]-t["start_page"]+1 for t in visual_tables)>20:raise ValueError("Visual table pipeline budget is 20 pages total")
        for t in visual_tables:
            fid=t["file_id"];a=t["start_page"];b=t["end_page"]
            if fid not in selected or Path(manifest[fid]["relative_path"]).suffix.lower()!=".pdf" or type(a) is not int or type(b) is not int or not 1<=a<=b<=1500:raise ValueError("Visual table target requires selected PDF and valid page range")
        standard_ids=set()
        for rule in rules.values():
            cfg=json.loads(rule["rule_logic_json"])
            if rule["verification_status"]=="verified" and rule["applicability"]=="applicable" and isinstance(cfg,dict) and cfg.get("standard_file_id") in manifest:standard_ids.add(cfg["standard_file_id"])
        report=dict(run_id=run,attempt_id=str(uuid.uuid4()),status="processing",stage="initializing",current_agent="orchestrator",current_file=None,agent_files={},files_total=len(selected),files_done=0,
                    options=dict(audit_profile=audit_profile,cad_depth=cad_depth,max_ocr_pages=ocr_budget,max_passages=passage_budget,max_vlm_pages=max_vlm_pages),
                    files=[],warnings=[],counts={},comparisons={},findings={},review_required=True,approval_status="pending_officer_review",started_at=now())
        journal=self._journal(run);counts=Counter();comparisons={};valid=set();hard_errors=0;ocr_engine=None;ocr_unavailable=False;pdf_texts_by_file={};agent_files={}
        _clean_name=lambda raw: re.sub(r"(?:uploads[/\\])?[a-f0-9]{16}_","",Path(str(raw)).name if ("/" in str(raw) or "\\" in str(raw)) else str(raw),flags=re.IGNORECASE) if raw is not None else None
        _stage_to_agent={"initializing":"orchestrator","extraction":"extraction","ocr":"extraction","visual_tables":"extraction","semantic_indexing":"semantic","curated_rules":"semantic","hygiene":"intake","cad_vlm":"cad_vlm","engineering":"engineering","gis_validation":"engineering","findings":"guard","finished":"workbench","failed":"orchestrator"}
        def publish(stage,status="processing",active_agent=None,current_file=None):
            ag=active_agent or _stage_to_agent.get(stage,report.get("current_agent","orchestrator"))
            cf=_clean_name(current_file) if current_file is not None else None
            if ag and cf: agent_files[ag]=str(cf)
            report.update(stage=stage,status=status,current_agent=ag,current_file=cf if cf is not None else report.get("current_file"),agent_files=dict(agent_files),counts=dict(counts),updated_at=now())
            tmp=journal.with_suffix(".tmp");tmp.write_text(js(report),encoding="utf-8");os.replace(tmp,journal)
        def stage(name,current_file=None):
            db.update_run_stage(run,"master_"+name,"processing");publish(name,current_file=current_file)
        def warn(message):
            if message not in report["warnings"]:report["warnings"].append(message)
        def add_results(rows):
            for row in rows:comparisons[row["comparison_id"]]=row
        def read_artifact(fid,rel):
            p=path_in(db.op.run_root(run),rel,exists=True)
            if not rel.startswith("extracted/") or p.stat().st_size>20*1024*1024:raise ValueError("Invalid extraction artifact")
            v=json.loads(p.read_text(encoding="utf-8"))
            if v.get("source_sha256")!=manifest[fid]["sha256"]:raise ValueError("Artifact source hash mismatch")
            return v
        def index(fid,text,locator,page=None,section="native_candidate",kind="dpr",edition=""):
            if not text or not text.strip():return
            counts["semantic_passages_discovered"]+=1
            if not semantic_requested:return
            if not semantic_ready:
                counts["semantic_passages_deferred"]+=1;return
            if len(text)>100000:
                counts["semantic_passages_deferred"]+=1;warn("Oversized passage deferred");return
            context=dict(page=page,locator=locator,section=section,kind=kind,edition=edition)
            try:
                existing=self.semantic.existing_passage(run,fid,text,**context)
                if existing:
                    counts["semantic_passages_reused"]+=1;counts["semantic_chunks_reused"]+=len(existing);return
                if counts["semantic_passages_attempted"]>=passage_budget:
                    counts["semantic_passages_deferred"]+=1;return
                counts["semantic_passages_attempted"]+=1
                ids=self.semantic.index_passage(run,fid,text,**context)
                counts["semantic_passages_indexed"]+=1;counts["semantic_chunks_indexed"]+=len(ids)
                if counts["semantic_passages_indexed"]==1 or counts["semantic_passages_indexed"]%15==0:
                    label=_clean_name(manifest[fid]["relative_path"])+(f" (page {page})" if page else "")
                    publish(report["stage"],active_agent="semantic",current_file=label)
            except Exception:
                counts["semantic_errors"]+=1;warn("Some semantic indexing failed; retry required")
        publish("initializing",active_agent="orchestrator",current_file=f"{len(selected)} DPR files queued")
        try:
            if semantic_reason:warn(semantic_reason)
            if not semantic_requested:warn("Semantic indexing disabled by request")
            if not ocr_enabled:warn("OCR disabled by request")
            for fid in selected:
                f=manifest[fid]
                clean_fname=_clean_name(f["relative_path"])
                item=dict(file_id=fid,status="processing",summary={});report["files"].append(item)
                stage("extraction",current_file=clean_fname)
                try:
                    if fid in standard_ids:
                        # Never replace an approved standard's processed state with a candidate extraction.
                        verified_bytes(db,run,fid)
                        if f["ingestion_status"]!="processed":raise ValueError("Standard not processed")
                        item["status"]="standard_preserved";valid.add(fid)
                        warn("Registered standard preserved; its text indexing is a separate verified-edition task")
                    elif Path(f["relative_path"]).suffix.lower() in (".tif",".tiff"):
                        verified_bytes(db,run,fid)
                        item["status"]="raster_preserved"
                        if f["ingestion_status"]=="processed":valid.add(fid)
                        else:warn("Raster requires verified datum and metadata before terrain checks")
                    else:
                        cad_max_pages = None if cad_depth == "exhaustive" else 4
                        result=LocalIngestion(db).extract(run,fid,max_cad_pages=cad_max_pages);item.update(status=result["status"],summary=result["summary"])
                        if result["status"]=="protected":warn("Protected document needs manual access")
                        else:
                            artifact=read_artifact(fid,result["artifact"]);valid.add(fid)
                            counts.update({k:v for k,v in result["summary"].items() if type(v) is int})
                            for w in result["warnings"]:warn(w)
                            empty=[]
                            if semantic_ready and artifact.get("documents"):stage("semantic_indexing")
                            for doc in artifact.get("documents",[]):
                                loc=doc.get("locator","");text=doc.get("text","")
                                match=re.fullmatch(r"page (\d+)",loc);page=int(match.group(1)) if match else None
                                if page and Path(f["relative_path"]).suffix.lower()==".pdf":
                                    pdf_texts_by_file.setdefault(Path(f["relative_path"]).name,{})[page]=text
                                if doc.get("status")=="cad_sheet_deferred":continue
                                if page and not text.strip():empty.append(page)
                                elif text.strip():index(fid,text,loc,page)
                                elif "candidate" in doc:index(fid,js(doc["candidate"]),loc,section="unverified_boq_candidate")
                            if empty:
                                stage("ocr");counts["ocr_pages_needed"]+=len(empty)
                                todo=empty[:max(0,ocr_budget-counts["ocr_pages_attempted"])] if ocr_enabled else []
                                counts["ocr_pages_deferred"]+=len(empty)-len(todo)
                                if todo and not ocr_unavailable:
                                    try:
                                        if ocr_engine is None:
                                            if self.ocr_factory:ocr_engine=self.ocr_factory(db)
                                            else:
                                                from dpr_database_v2.backend.app.db.local_ocr import LocalOCR
                                                ocr_engine=LocalOCR(db)
                                    except Exception:ocr_unavailable=True;warn("Local OCR unavailable")
                                    if not ocr_unavailable:
                                        for p in todo:
                                            counts["ocr_pages_attempted"]+=1
                                            try:
                                                output=ocr_engine.extract(run,fid,[p])["pages"][0]
                                                data=read_artifact(fid,output["artifact"]);lines=data.get("lines",[])
                                                counts["ocr_pages_processed"]+=1;counts["ocr_lines"]+=len(lines)
                                                index(fid,"\n".join(x["text"] for x in lines),f"page {p}",p,section="unverified_ocr_candidate")
                                            except Exception:counts["ocr_errors"]+=1;warn("Some OCR pages failed; retry required")
                                if ocr_unavailable:counts["ocr_pages_deferred"]+=len(todo)
                except Exception:
                    item["status"]="failed";hard_errors+=1;valid.discard(fid);warn("A document failed extraction or integrity verification")
                    db.log_event(run,"master_extraction","error","Document processing failed; source requires local inspection")
                report["files_done"]+=1;publish("extraction",current_file=clean_fname)
            if visual_tables:
                stage("visual_tables",current_file=f"{len(visual_tables)} visual table target(s)")
                for t in visual_tables:
                    fid=t["file_id"]
                    if fid not in valid or fid in standard_ids or self.docling is None:
                        counts["visual_targets_deferred"]+=1;warn("Visual table target unavailable or preserved standard");continue
                    try:
                        result=self.docling.extract_tables(run,fid,start_page=t["start_page"],end_page=t["end_page"],crop_tables=t["crop_tables"])
                        if not result.get("available"):
                            counts["visual_targets_deferred"]+=1;warn("Docling memory budget deferred visual tables" if result.get("status")=="deferred" else "Offline Docling models unavailable; visual tables deferred");continue
                        counts["visual_targets_processed"]+=1;counts["visual_table_candidates"]+=result["table_count"]
                        warn("Visual table candidates require domain verification")
                        report.setdefault("visual_artifacts",[]).append({"file_id":fid,"artifact":result["artifact"],"table_count":result["table_count"]})
                        for tab in result["tables"]:
                            if tab.get("crop_warning"):counts["visual_crop_warnings"]+=1;warn("Some visual table crops unavailable")
                    except Exception:
                        counts["visual_targets_deferred"]+=1;warn("Visual table extraction failed or unavailable; inspect locally")
            if run_seed_rules:
                stage("curated_rules",current_file="IRC:SP:84-2019 & Tier-3 Checklist")
                from dpr_database_v2.backend.app.db.curated_rules import seed_curated_rules_and_judgement
                seed_stats=seed_curated_rules_and_judgement(db,run,seed_rules=True,seed_judgement=True)
                counts["curated_rules_seeded"]+=seed_stats["rules_seeded"]
                counts["judgement_items_seeded"]+=seed_stats["judgement_seeded"]
                rules={r["requirement_id"]:r for r in db.op.rows("SELECT * FROM requirements WHERE run_id=?",(run,))}
            if run_hygiene:
                stage("hygiene",current_file="Package completeness & template leak scan")
                from app_v2.full_dpr_runner import run_hygiene_and_domain_scanners
                report["hygiene"]=run_hygiene_and_domain_scanners(db,run,manifest,valid,standard_ids,pdf_texts_by_file,warn,counts,max_findings_budget=limit,progress_cb=lambda ag,cf:publish("hygiene",active_agent=ag,current_file=cf))
            if run_cad_vlm:
                stage("cad_vlm",current_file="Inspecting CAD & drawing pages")
                from app_v2.full_dpr_runner import run_cad_cropbox_and_vlm
                vlm_client=self.vlm_factory(db) if self.vlm_factory else None
                report["cad_vlm"]=run_cad_cropbox_and_vlm(db,run,manifest,valid,standard_ids,vlm_client,max_vlm_pages,warn,counts,cad_depth=cad_depth,progress_cb=lambda ag,cf:publish("cad_vlm",active_agent=ag,current_file=cf))
            stage("engineering",current_file="Deterministic Schedule, Cost & IRC rule checks")
            v=EngineeringValidation(db)
            for fid in sorted(valid-standard_ids):
                try:
                    ext=Path(manifest[fid]["relative_path"]).suffix.lower()
                    publish("engineering",active_agent="engineering",current_file=_clean_name(manifest[fid]["relative_path"]))
                    if ext==".xlsx":add_results(v.cost_checks(run,fid));add_results(v.total_checks(run,fid))
                    if ext in (".pdf",".kmz",".kml"):add_results(v.geometry_checks(run,fid))
                except Exception:hard_errors+=1;warn("An engineering check failed; partial results retained")
            if not pairs:
                from itertools import combinations
                groups={}
                for r in db.analytical.list_rows(run,"schedule_rows"):
                    if r["file_id"] not in valid or r["extraction_status"]!="verified" or r["chainage_basis"] not in ("Existing","Design","Reverse") or not r["alignment_id"] or not r["revision"] or r["chainage_start"] is None or r["chainage_end"] is None:continue
                    key=tuple(r[k] for k in ("schedule_name","chainage_basis","alignment_id","revision","chainage_start","chainage_end"))
                    groups.setdefault(key,set()).add(r["file_id"])
                auto=set()
                for ids in groups.values():
                    for pair in combinations(sorted(ids),2):
                        auto.add(pair)
                        if len(auto)>30:break
                    if len(auto)>30:break
                pairs=sorted(auto)[:30]
                if len(auto)>30:warn("Schedule pair budget reached; select remaining pairs explicitly")
            if not pairs:warn("No verified matching schedule context; cross-document schedule checks deferred")
            for a,b in pairs:
                if a not in valid or b not in valid:warn("Schedule pair unavailable");continue
                try:add_results(db.analytical.compare_schedules(run,a,b))
                except Exception:hard_errors+=1;warn("A schedule comparison failed")
            if not targets:
                from dpr_database_v2.backend.app.db.engineering_validation import PARAMETERS
                for rid,rule in sorted(rules.items()):
                    if rule["verification_status"]!="verified" or rule["applicability"]!="applicable":continue
                    cfg=json.loads(rule["rule_logic_json"]);table=cfg.get("table") if isinstance(cfg,dict) else None
                    context=cfg.get("context") if isinstance(cfg,dict) else None
                    if table not in PARAMETERS or not isinstance(context,dict) or not context:continue
                    files={r["file_id"] for r in db.analytical.list_rows(run,table) if r["file_id"] in valid-standard_ids and r["extraction_status"]=="verified" and all(r.get(k)==v for k,v in context.items())}
                    targets.extend((rid,fid) for fid in sorted(files))
                    if len(targets)>50:warn("Rule target budget reached; select remaining targets explicitly");targets=targets[:50];break
            if not targets:warn("No approved applicable rule targets; IRC compliance not evaluated")
            for rid,fid in targets:
                if fid not in valid:warn("Rule target unavailable");continue
                rule=rules[rid]
                if rule["verification_status"]!="verified" or rule["applicability"]!="applicable":warn("Unverified or inapplicable rule deferred");continue
                try:
                    cfg=json.loads(rule["rule_logic_json"]);std=cfg.get("standard_file_id")
                    is_curated=cfg.get("rule_source_type")=="curated_registry" and not std
                    if not std and not is_curated:warn("Rule lacks registered standard");continue
                    if std:verified_bytes(db,run,std)
                    result=v.evaluate_rule(run,rid,fid);add_results(result["results"])
                    if result["status"]!="evaluated":warn("A rule could not be evaluated")
                except Exception:hard_errors+=1;warn("A registered rule check failed")
            if gis_checks:
                stage("gis_validation")
                from dpr_database_v2.backend.app.db.gis_validation import GISValidation
                from dpr_database_v2.backend.app.db.gis_area_volume import AreaVolumeValidation
                gis=GISValidation(db);area_volume=AreaVolumeValidation(db)
                for g in gis_checks:
                    kind=g["kind"];rid=g["record_id"];tol=g["tolerance"];other=g.get("other_record_id");dem=g.get("dem_file_id")
                    design=g.get("design_file_id")
                    needed={gis_rows[rid]["file_id"]}
                    if other:needed.add(gis_rows[other]["file_id"])
                    if dem:needed.add(dem)
                    if design:needed.add(design)
                    if not needed<=valid:warn("GIS source unavailable; check deferred");counts["gis_checks_deferred"]+=1;continue
                    try:
                        if kind=="alignment":rs=gis.alignment(run,rid,other,tolerance_m=tol)
                        elif kind=="gradient":rs=gis.profile(run,rid,gradient_tolerance_pct=tol)
                        elif kind=="terrain":rs=gis.terrain(run,rid,dem,tolerance_m=tol)
                        elif kind=="land_coverage":rs=area_volume.land_coverage(run,rid,other,tolerance_m2=tol)
                        elif kind=="earthwork":rs=area_volume.earthwork(run,rid,dem,design,tolerance_m3=tol)
                        else:raise ValueError("Unsupported GIS check")
                        add_results(rs);counts["gis_checks_executed"]+=1;counts["gis_comparisons"]+=len(rs)
                    except ValueError:counts["gis_checks_deferred"]+=1;warn("GIS input or context unverified, unsupported or incomplete; check deferred")
                    except Exception:hard_errors+=1;warn("GIS check failed; local inspection required")
            else:warn("No verified GIS check targets supplied")
            report["comparisons"]=dict(Counter(r["result_status"] for r in comparisons.values()))
            if report["comparisons"].get("not_evaluated"):warn("Some comparisons are not evaluated")
            stage("findings",current_file="Verifying source locators & persisting findings")
            differences=sorted(cid for cid,r in comparisons.items() if r["result_status"]=="difference")
            # Only current successful comparison results, not historical unrelated discrepancies.
            existing={f["rule_or_method"].split(" ",1)[0][11:] for f in db.op.rows("SELECT rule_or_method FROM findings WHERE run_id=?",(run,)) if f["rule_or_method"].startswith("comparison:")}
            outstanding=[cid for cid in differences if cid not in existing]
            selected_differences=outstanding[:limit]
            report["findings"]=FindingsGenerator(db).generate(run,comparison_ids=selected_differences,limit=limit)
            report["findings"]["reused"]+=len(differences)-len(outstanding)
            report["findings"]["deferred"]=len(outstanding)-len(selected_differences)
            if report["findings"]["deferred"] or report["findings"]["skipped"]:warn("Some findings deferred or skipped")
            if counts["semantic_passages_deferred"] or counts["ocr_pages_deferred"]:warn("Processing budget reached or feature disabled")
            report["retry_required"]=bool(hard_errors or (semantic_requested and not semantic_ready) or counts["semantic_errors"] or counts["ocr_errors"] or counts["semantic_passages_deferred"] or counts["ocr_pages_deferred"] or counts["gis_checks_deferred"] or counts["visual_targets_deferred"] or counts["visual_crop_warnings"] or counts["vlm_pages_deferred"] or report["findings"]["deferred"])
            final="failed" if hard_errors else "completed_with_warnings" if report["warnings"] else "completed"
            db.update_run_stage(run,"master_pipeline",final,"Partial review; officer verification required" if final!="completed" else None)
            publish("finished",final,active_agent="workbench",current_file=f"Ready for Officer Review ({len(selected)} files)")
            return report
        except Exception:
            db.update_run_stage(run,"master_pipeline","failed","Pipeline interrupted; retry identical sources")
            report["retry_required"]=True;warn("Pipeline failed; committed records retained for safe retry")
            publish("failed","failed")
            raise
