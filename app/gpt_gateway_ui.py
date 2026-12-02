"""Studio integration: explicit submit, poll only, reuse native ZIP import gate."""
from __future__ import annotations
import uuid,json
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QSpinBox,QComboBox,QPushButton,QCheckBox
from . import gpt_gateway_link as link
from .storage import Store
from . import native,hf10_repair,hf14_policy as hp
from . import managed_common as managed
from . import hf16_research as research
from .hf15_auto import GPTTransport

class GatewayPanel(QWidget):
    def __init__(self,studio,home):
        super().__init__(studio);self.st=studio;self.home=Path(home);self.active=None;self.inflight=False;self.accounts=[];self.auto=None;self.managed_ready=False;self.cp07_sessions={}
        self.pref_path=self.home/'hf14_gpt_preferences.json';self.prefs=hp.read(self.pref_path);self._loading_catalog=False
        self.auto_recovery_attempts={};self.auto_recovery_after={};self._restoring_cp07=False
        self.expected=link.sha((Path(__file__).resolve().parents[1]/'workflows'/'GPT2API_V86.zip').read_bytes())
        v=QVBoxLayout(self);v.addWidget(QLabel('GPT2API • Workflow V8.6 đã kèm, dùng chung với Muse2API'))
        self.port=QSpinBox();self.port.setRange(8766,8766);self.port.setValue(8766);self.port.hide()
        r=QHBoxLayout();v.addLayout(r);self.btn(r,'MỞ TAB GPT2API / ĐĂNG NHẬP',lambda:self.st.tabs.setCurrentWidget(self.st.gateway_control));self.btn(r,'Kiểm tra / nạp tài khoản',self.catalog)
        r=QHBoxLayout();v.addLayout(r);self.account=QComboBox();self.model=QComboBox();self.effort=QComboBox();self.effort.addItems(link.EFFORTS);self.effort.setCurrentText(self.prefs.get('effort',hp.DEFAULT_EFFORT) if self.prefs.get('effort',hp.DEFAULT_EFFORT) in link.EFFORTS else hp.DEFAULT_EFFORT);r.addWidget(self.account,1);r.addWidget(self.effort);v.addWidget(self.model);self.account.currentIndexChanged.connect(self.models)
        self.cinema_mode=QComboBox();self.cinema_mode.addItems(['FAST','PRO','CINEMA MAX']);self.cinema_mode.setCurrentText(self.prefs.get('cinema_mode','CINEMA MAX'));v.addWidget(QLabel('Chế độ sáng tạo GPT ↔ Muse (tham vấn văn bản, không render)'));v.addWidget(self.cinema_mode);self.cinema_mode.currentTextChanged.connect(self.save_preferences)
        self.auto_reasoning=QCheckBox('AUTO SMART Reasoning (biên kịch HIGH; nhiệm vụ khác theo chuyên môn)');self.auto_reasoning.setChecked(self.prefs.get('auto_reasoning',True));v.addWidget(self.auto_reasoning);self.auto_reasoning.toggled.connect(self.save_preferences)
        self.text_skill_budget=QComboBox();self.text_skill_budget.addItems(['68 KB (tương thích)','128 KB (thử nghiệm)','256 KB (thử nghiệm)','512 KB (thử nghiệm)']);self.text_skill_budget.setCurrentIndex({68000:0,128000:1,256000:2,512000:3}.get(self.prefs.get('text_skill_budget'),0));v.addWidget(QLabel('Skill TEXT jobs • ZIP biên kịch vẫn giới hạn 68 KB'));v.addWidget(self.text_skill_budget);self.text_skill_budget.currentIndexChanged.connect(self.save_preferences)
        self.auto_import=QCheckBox('Tự nhập ZIP hợp lệ (Master tự chạy nếu đã xác nhận)');self.auto_import.setChecked(True);v.addWidget(self.auto_import)
        self.auto_repair=QCheckBox('AUTO VALIDATE & REPAIR — sửa cục bộ + tối đa 1 Job GPT sửa (khi tự nhập bật)');self.auto_repair.setChecked(True);v.addWidget(self.auto_repair)
        self.last_error=QLabel('');self.last_error.setWordWrap(True);v.addWidget(self.last_error)
        self.btn(v,'CHỌN AI DỰ ÁN · GPT + MUSE / MUSE ONLY',self.engine_policy)
        self.btn(v,'TẠO KỊCH BẢN',self.send).setProperty('primary',True)
        self.btn(v,'CP07 · Tạo kịch bản Multi-AI (dự án mới)',self.send_cp07)
        self.btn(v,'CP07 · Kết nối lại AI cho dự án',self.bind_cp07)
        r=QHBoxLayout();v.addLayout(r);self.btn(r,'Theo dõi / nhận lại Job',self.resume);self.btn(r,'Nhập ZIP đã nhận',self.import_saved)
        r=QHBoxLayout();v.addLayout(r);self.btn(r,'Mở thư mục Job',self.open_folder);self.btn(r,'Đóng Job đã xử lý',self.archive)
        r=QHBoxLayout();v.addLayout(r);self.btn(r,'Phục hồi / kiểm định lại bằng chứng (P3.1)',lambda:self.send(recover=True))
        self.btn(v,'PHỤC HỒI KỊCH BẢN ĐÃ TẠO (FIX01)',self.recover_draft).setProperty('primary',True)
        self.btn(v,'SCRIPT DOCTOR · đánh giá kịch bản hiện có',self.script_doctor)
        self.btn(v,'Cài dung sai ước tính',self.estimate_settings)
        self.btn(v,'TEST CONTEXT GPT (256 / 512 / 1000 KB)',self.context_probe)
        self.btn(v,'SKILL LIBRARY PRO · TẢI / NHẬP ZIP',self.st.r7_sync_docs)
        self.status=QLabel('GPT2API chạy nền; đăng nhập và cấp quyền lần đầu trong tab GPT2API.');self.status.setWordWrap(True);v.addWidget(self.status)
        self.model.currentIndexChanged.connect(self.save_preferences);self.effort.currentIndexChanged.connect(self.save_preferences)
        self.timer=QTimer(self);self.timer.setInterval(3500);self.timer.timeout.connect(self.tick);self.timer.start()
        self.save_preferences()
    def btn(self,layout,title,fn):
        b=QPushButton(title);b.clicked.connect(lambda:self.st.safe(fn));layout.addWidget(b);return b
    def client(self):
        if not self.managed_ready:raise ValueError('Mở tab GPT2API, khởi động/kết nối và đăng nhập trước.')
        d=managed.read_descriptor();return link.Client(d['api_key'],managed.PORT)
    def apply_managed_catalog(self,d):
        self.managed_ready=True
        before=(self.account.currentData(),self.model.currentData());fresh=[a for a in d.get('accounts',[]) if a.get('connected') and a.get('models')]
        if fresh!=self.accounts:
            self._loading_catalog=True;self.accounts=fresh;self.account.blockSignals(True);self.account.clear()
            for a in self.accounts:self.account.addItem(str(a.get('label','GPT')),a['id'])
            i=self.account.findData(before[0]);self.account.setCurrentIndex(i if i>=0 else 0);self.account.blockSignals(False);self.models();self._loading_catalog=False
        if not self.active and not self.inflight:
            self.status.setText(('GPT2API đã kết nối • '+('hàng đợi tạm dừng' if d.get('paused') else 'hàng đợi sẵn sàng')+' • '+('Workflow V8.6 đúng hash' if self.expected in [x['hash'] for x in d.get('workflows',[])] else 'Thiếu Workflow V8.6')) if fresh else 'Gateway đã kết nối; vào tab GPT2API đăng nhập tài khoản.')
        if not self._restoring_cp07:self.restore_current_cp07()
    def show_locked_selection(self,account,model,effort):
        # View the bound owner, without changing global model defaults.
        before=self._loading_catalog;self._loading_catalog=True
        try:
            self.account.setCurrentIndex(self.account.findData(account));self.models()
            self.model.setCurrentIndex(self.model.findData(model));self.effort.setCurrentText(effort)
        finally:self._loading_catalog=before
    def restore_current_cp07(self):
        import os
        if self._restoring_cp07 or os.environ.get('HUNGPV_DISABLE_AUTO_GATEWAYS') or self.st.workers or self.st.r8_busy() or self.inflight:return
        pid=self.st.pid
        if not pid or pid in self.cp07_sessions:return
        from .cp07_studio_candidate import owner_path
        if not owner_path(self.home,pid).is_file():return
        self._restoring_cp07=True
        try:
            from .cp07_mega05_fix02b import restore_runtime
            restore_runtime(self,pid)
            self.status.setText('CP07 · Đã tự khôi phục đúng cấu hình dự án; kiểm tra live khi sản xuất.')
        except Exception as ex:
            from .progress import clean_progress_detail
            self.status.setText('CP07 · Chưa thể khôi phục: '+clean_progress_detail(ex)[:220])
        finally:self._restoring_cp07=False
    def ready(self):
        if self.inflight or self.st.workers or self.st.r8_busy():raise ValueError('Studio đang bận; chờ tác vụ kết thúc.')
    def path(self,pid):
        link.require(isinstance(pid,str) and link.ID.fullmatch(pid),'INVALID_PROJECT');return self.home/'gpt2api_link'/pid/'current.json'
    def record(self,pid):
        p=self.path(pid);return link.load(p) if p.is_file() else None
    def write(self,rec):link.save(self.path(rec['project_id']),rec)
    def run(self,pid,label,fn,done):
        self.inflight=True
        def ok(value):
            self.inflight=False;done(value)
        def fail(err):
            if self.st.r8 and self.st.r8.auto_state(pid).get('phase')=='ufs_authoring':
                from .cp07_auto_reconnect import transient,MAX_ATTEMPTS
                from time import monotonic
                retry=transient(err) and self.auto_recovery_attempts.get(pid,0)<MAX_ATTEMPTS
                self.st.r8.set_auto(pid,'ufs_wait_gateway' if retry else 'hold')
                if retry:self.auto_recovery_after[pid]=monotonic()+15
            self.inflight=False;self.status.setText(str(err)+' — Không tự gửi lại.');self.last_error.setText('Lỗi gần nhất: '+str(err));self.active=None;self.auto=None
            from .progress import clean_progress_detail
            from .cp07_studio_candidate import owner_path
            if owner_path(self.home,pid).is_file():
                from .cp07_unified_router import digest
                body={'schema':'CP07_AUTHORING_FAILURE_V1','project_id':pid,'stage':label,'error_type':type(err).__name__,'detail':clean_progress_detail(err)[:800]}
                try:link.save(owner_path(self.home,pid).parent/'last_authoring_failure.json',dict(body,sha256=digest(body)))
                except (OSError,ValueError,TypeError):self.status.setText(str(err)+' — Không lưu được chẩn đoán; không tự gửi lại.')
        try:self.st.tracked_worker('GPT2API',label,pid,fn,ok,fail=fail)
        except Exception:self.inflight=False;raise
    def catalog(self):
        self.st.gateway_control.refresh()
    def models(self,*_):
        self.model.blockSignals(True);self.model.clear();a=next((x for x in self.accounts if x['id']==self.account.currentData()),None)
        desired=self.prefs.get('model',hp.DEFAULT_MODEL)
        if a:
            for slug,name in a['models']:self.model.addItem(name+' — '+slug,slug)
        i=self.model.findData(desired)
        if i<0:self.model.insertItem(0,desired+' — không khả dụng, chọn model khác',None);i=0
        self.model.setCurrentIndex(i);self.model.blockSignals(False)
    def save_preferences(self,*_):
        if self._loading_catalog:return
        model=self.model.currentData()
        if model:self.prefs['model']=model
        self.prefs['effort']=self.effort.currentText();self.prefs['cinema_mode']=self.cinema_mode.currentText()
        self.prefs['auto_reasoning']=self.auto_reasoning.isChecked();self.prefs['text_skill_budget']=[68000,128000,256000,512000][self.text_skill_budget.currentIndex()]
        self.st.safe(lambda:hp.write(self.pref_path,self.prefs))
    def send_muse(self,resume=False):
        from .cp07_studio_candidate import assert_legacy_allowed
        assert_legacy_allowed(self.home,self.st.require_pid())
        from .hf16_muse_screenplay import run
        from .hf16_ai_router import MuseText
        self.ready();pid=self.st.require_pid();prev=self.record(pid)
        if resume:
            link.require(prev and prev.get('provider')=='MUSE' and prev.get('state') in ('MUSE_PENDING','MUSE_FINAL_PENDING'),'NO_MUSE_CHECKPOINT')
        elif prev and prev.get('state') not in ('IMPORTED','FAILED','CANCELLED'):
            raise ValueError('Còn REQUEST cũ chưa kết thúc; không tạo trùng')
        if not self.st.confirm('Muse Only: nghiên cứu, viết và kiểm định kịch bản qua Muse2API. Không gọi GPT. Tiếp tục?'):return
        self.st.save_creative_note();note=self.st.r8_note.text();db=self.st.store.path;mode=self.cinema_mode.currentText();client=self.st.muse_client()
        folder=Path(prev['request_path']).parent if resume else self.path(pid).parent/uuid.uuid4().hex
        def work(report):
            local=Store(db,recover_progress=False)
            try:
                if resume:rec=prev
                else:
                    folder.mkdir(parents=True,exist_ok=False);req=folder/'REQUEST.zip';native.export_request(local,pid,str(req),note,workflow='V7',skill_v8=True);raw=req.read_bytes();m=link.inspect(raw,'REQUEST')
                    rec={k:m[k] for k in ('project_id','request_id','base_revision')};rec.update(provider='MUSE',state='MUSE_PENDING',request_path=str(req),request_sha256=link.sha(raw),cinema_mode=mode);self.write(rec)
                from .hf16_muse_screenplay import finish
                fn=finish if rec.get('state')=='MUSE_FINAL_PENDING' else run
                out=fn(local,rec,MuseText(client,self.home,pid,folder/'muse_jobs'),report);self.write(out);return out
            finally:local.close()
        def done(rec):
            self.status.setText('Muse Only · '+rec['state']);self.last_error.setText(rec.get('validation_error',''))
            if rec['state']=='DRAFT_READY':self.status.setText('Muse Only · DRAFT_READY — bấm Nhập ZIP đã nhận')
        self.run(pid,'MUSE ONLY · kịch bản',work,done)
    def engine_policy(self):
        from PySide6.QtWidgets import QInputDialog
        from .hf16_ai_router import MODES,policy,set_policy
        self.ready();pid=self.st.require_pid()
        from .cp07_studio_candidate import assert_legacy_allowed,owner_path,ufs_owned
        if owner_path(self.home,pid).exists():return self.bind_cp07()
        if ufs_owned(self.home,pid):return self.send_cp07()
        assert_legacy_allowed(self.home,pid)
        mode,ok=QInputDialog.getItem(self,'AI dự án','Chọn nhà cung cấp AI cho '+pid,list(MODES),MODES.index(policy(self.home,pid)),False)
        if ok:set_policy(self.home,pid,mode);self.status.setText('AI dự án: '+mode)
    def bind_cp07(self):
        from .cp07_studio_ui import launch
        return launch(self,bind_only=True)
    def send_cp07(self,resume=False):
        from .cp07_studio_ui import launch
        return launch(self,resume=resume)
    def send(self,recover=False):
        from .cp07_studio_candidate import assert_legacy_allowed,ufs_owned,owner_path
        pid=self.st.require_pid()
        if owner_path(self.home,pid).exists():return self.resume()
        if ufs_owned(self.home,pid):return self.send_cp07()
        assert_legacy_allowed(self.home,pid)
        from .hf16_ai_router import policy
        if policy(self.home,self.st.require_pid())=='MUSE ONLY':
            if recover:raise ValueError('Dùng Theo dõi / nhận lại Job Muse để phục hồi')
            return self.send_muse()
        self.ready();pid=self.st.require_pid();prev=self.record(pid)
        if self.active and self.active!=pid:raise ValueError('Đang theo dõi dự án khác. Hoàn thành hoặc mở lại Job đó trước.')
        if recover:
            if prev and prev.get('repair_parent') and prev.get('state')=='REVIEW_REQUIRED':raise ValueError('Đã có bản nháp; dùng PHỤC HỒI KỊCH BẢN ĐÃ TẠO, không nghiên cứu lại.')
            link.require(prev and prev.get('state') in ('REVIEW_REQUIRED','RESEARCH_BLOCKED'),'CHUA_CO_JOB_INCOMPLETE_HOAC_RESEARCH_BLOCKED')
            link.require(self.st.store.project(pid)['revision']==prev['base_revision'] and not self.st.store.one('SELECT id FROM proposals WHERE request_id=?',(prev['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
        if not recover and prev and prev.get('state') not in ('IMPORTED','FAILED','CANCELLED'):
            raise ValueError('Dự án có REQUEST/Job chưa kết thúc. Dùng Theo dõi / nhận lại Job; không tạo trùng. Nếu UNKNOWN, kiểm tra Gateway trước. Có thể dùng ZIP thủ công.')
        if self.st.store.project(pid)['language'] not in ('vi-VN','en-US','none'):raise ValueError('Gateway chỉ hỗ trợ Workflow V7.')
        c=self.client();account=self.account.currentData();model=self.model.currentData();effort=self.effort.currentText()
        if self.auto_reasoning.isChecked():effort='high'
        if recover:
            account,model,effort=prev['account'],prev['model'],prev['effort']
        link.require(bool(account and model),'CHON_TAI_KHOAN_MODEL')
        cinema_mode=prev.get('cinema_mode','FAST') if recover else self.cinema_mode.currentText()
        consultant=self.st.muse_client() if cinema_mode!='FAST' else None
        auto=self.auto_import.isChecked();muse=auto and self.st.r8_auto_import.isChecked();repair=auto and self.auto_repair.isChecked()
        if not self.st.confirm('Chế độ '+cinema_mode+' · '+('GPT bản nháp + Muse làm giàu từng cảnh + GPT hoàn thiện; không tạo media trong bước này. ' if cinema_mode!='FAST' else 'Chỉ GPT. ')+'Gửi một REQUEST mới tới GPT2API cho '+pid+'?\n'+('Tự nhập nếu validator đạt. ' if auto else 'Chỉ nhận ZIP nháp. ')+('Sau import hợp lệ, chờ duyệt kịch bản rồi tự tạo Master bằng Muse, khi duyệt đủ tự tạo phim (tối đa 10 lần/tài nguyên; không tự gửi lại Job chưa rõ kết quả).' if muse else 'Không tự render Muse từ thao tác này.')+('\nCho phép sửa cấu trúc an toàn và tối đa 1 Job GPT sửa nếu preflight không đạt, dùng cùng tài khoản/model.' if repair else '')+'\nP3.1 ưu tiên kiểm định lại dữ kiện số đã lưu trước khi tìm thêm nguồn. V8.6 tự lập kế hoạch, truy vấn chủ đề công khai trên Europe PMC / PubMed / Crossref / cơ quan chính thức, tối đa 2 vòng tìm nguồn, kiểm tra bản nháp, tối đa 1 lần tự phục hồi INCOMPLETE do thiếu bằng chứng. Có thêm Job GPT; không gửi cookie/key cho nguồn. Sử dụng hạn mức ChatGPT hiện tại.'):return
        self.save_preferences();self.st.save_creative_note();note=self.st.r8_note.text();folder=self.path(pid).parent/uuid.uuid4().hex;folder.mkdir(parents=True,exist_ok=False);reqpath=folder/'REQUEST.zip';db=self.st.store.path;workflow=self.expected;port=self.port.value()
        def work(report):
            health,accounts,workflows=c.catalog();link.require(health.get('api_submissions') and not health.get('paused'),'GATEWAY_PAUSED_OR_API_DISABLED');link.require(isinstance(health.get('gateway_id'),str) and link.HEX.fullmatch(health['gateway_id']),'REQUIRES_GPT2API_HF01');link.require(workflow in workflows,'WORKFLOW_HASH_NOT_INSTALLED');link.require(any(a.get('id')==account and a.get('connected') and model in [m[0] for m in a.get('models',[])] for a in accounts),'ACCOUNT_MODEL_UNAVAILABLE')
            link.require(health.get('version')=='1.0-HF16-FIX02-P321-AUTHORITY','RESTART_GPT_GATEWAY_HF16_P321_REQUIRED')
            prior_reason=''
            if recover:
                prior_reason=str(prev.get('validation_error') or '')[:2000]
                if prev.get('state')=='REVIEW_REQUIRED':
                    old=c.status(prev['job_id'],prev,True);link.require(old['state'] in ('REVIEW_REQUIRED','DRAFT_READY'),'OLD_JOB_NOT_TERMINAL')
                    link.require(old.get('error')=='GPT_INCOMPLETE' or prev.get('validation_error','').startswith('FACT_AUDIT'),'NOT_RESEARCH_RECOVERY')
                    link.save(Path(prev['request_path']).parent/('SCREENPLAY_JOB_'+prev['job_id']+'.json'),{k:old.get(k) for k in ('id','state','model','project','kind','error','created','updated','answer')})
                    prior_reason=str(old.get('answer') or '')[:2000] if old.get('error')=='GPT_INCOMPLETE' else 'Prior draft failed fact audit.'
                link.save(Path(prev['request_path']).parent/'closed_checkpoint.json',prev)
                link.require(link.sha(Path(prev['request_path']).read_bytes())==prev['request_sha256'],'OLD_REQUEST_CHANGED')
                _,oldctx=research.request_data(Path(prev['request_path']).read_bytes())
                # Preserve exact user note on recovery; the project revision must remain unchanged.
                recovery_note=oldctx.get('user_note') or ''
            else:recovery_note=note
            local=Store(db,recover_progress=False)
            try:native.export_request(local,pid,str(reqpath),recovery_note,workflow='V7',skill_v8=True)
            finally:local.close()
            raw=reqpath.read_bytes();m=link.inspect(raw,'REQUEST');link.require(m['project_id']==pid,'PROJECT_MISMATCH')
            if recover:link.require(m['base_revision']==prev['base_revision'],'PROJECT_REVISION_CHANGED')
            rec={k:m[k] for k in ('project_id','request_id','base_revision')};rec.update(request_path=str(reqpath),request_sha256=link.sha(raw),account=account,model=model,effort=effort,workflow=workflow,port=port,gateway_id=health['gateway_id'],job_id=None,state='SUBMIT_PENDING',auto_repair=repair,repair_count=0)
            rec.update(cinema_mode=cinema_mode,state='RESEARCH_PENDING',research_version=research.SCHEMA,prior_reason=prior_reason,auto_research_recovery=True,research_recovery_count=0)
            if recover:
                rec['research_seed_folder']=str(Path(prev['request_path']).parent);rec['collaboration_reuse']=prev.get('collaboration_reuse')
            self.write(rec)
            return self.research_submit(rec,c,db,report,consultant)
        def done(rec):
            self.last_error.clear()
            if rec['state']=='RESEARCH_BLOCKED':
                self.active=None;self.auto=None;self.last_error.setText('RESEARCH_BLOCKED — chưa đủ bằng chứng. Xem bảng nghiên cứu bên phải.');self.status.setText('Chưa gửi biên kịch.');return
            self.active=pid;self.auto=(pid,rec['request_id'],muse) if auto else None;self.status.setText('Đã gửi GPT: '+rec['job_id']+' • theo dõi tự động')
        self.run(pid,'Nghiên cứu và gửi REQUEST cho GPT2API',work,done)
    def research_submit(self,rec,c,db,report,consultant=None):
        folder=Path(rec['request_path']).parent;reqpath=Path(rec['request_path']);raw=reqpath.read_bytes()
        # Resume only the same immutable original. A pending POST is recovered through normal idem lookup.
        link.require(link.sha(raw)==rec['request_sha256'],'REQUEST_CHANGED')
        c.same_gateway(rec)
        gpt=GPTTransport(c,rec['account'],rec['model'],rec['effort'],rec['project_id'],folder/'research_gpt')
        pack=research.prepare(raw,gpt,folder,report,prior_reason=rec.get('prior_reason',''),seed_folder=rec.get('research_seed_folder'))
        if pack['status']=='INSUFFICIENT':rec.update(state='RESEARCH_BLOCKED',validation_error='RESEARCH_INSUFFICIENT');self.write(rec);return rec
        enriched=research.attach(raw,pack)
        if rec.get('collaboration_reuse'):
            from .hf16_collaboration import attach_advice
            enriched=attach_advice(enriched,rec['collaboration_reuse'])
        elif rec.get('cinema_mode','FAST')!='FAST':
            from .hf16_collaboration import consult,attach_advice
            _,ctx=research.request_data(raw);ctx['facts']=pack.get('facts',[]);ctx['request_identity']={k:rec[k] for k in ('project_id','base_revision')}
            import io,zipfile
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                project=json.loads(z.read('context/project.json'));ctx['project']={k:project.get(k) for k in ('id','title','idea','style','mode','language','aspect','target_sec','episodes','subtitles')};ctx['task_contract']=json.loads(z.read('task.json'))
            report('GPT ↔ Muse · tham vấn sáng tạo (chỉ văn bản)')
            from .hf16_ai_router import MuseText
            consultant=MuseText(consultant,self.home,rec['project_id'],folder/'muse_consult')
            advice=consult(rec['cinema_mode'],gpt,consultant,self.home,self.home/'hf16'/rec['project_id']/'collaboration',ctx,notify=report)
            enriched=attach_advice(enriched,advice);rec['collaboration_reuse']=advice
        dest=folder/'REQUEST_RESEARCH.zip';link.atomic(dest,enriched)
        from .hf16_fix01 import context_preflight_zip
        pre=context_preflight_zip(enriched,Path(__file__).resolve().parents[1]/'workflows'/'GPT2API_V86.zip');link.save(folder/'CONTEXT_PREFLIGHT_FIX01.json',pre)
        local=Store(db,recover_progress=False)
        try:link.require(local.project(rec['project_id'])['revision']==rec['base_revision'] and not local.one('SELECT id FROM proposals WHERE request_id=?',(rec['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
        finally:local.close()
        rec.update(request_path=str(dest),request_sha256=link.sha(enriched),state='SUBMIT_PENDING',evidence_sha256=research.hash_obj(pack));self.write(rec)
        report('Đủ bằng chứng theo kiểm tra AI · Gửi GPT biên kịch')
        from .hf16_p323 import request_skill_receipt
        link.save(folder/'SKILL_DELIVERY_V86.json',request_skill_receipt(enriched))
        jid=c.submit(enriched,rec['account'],rec['model'],rec['effort'],rec['workflow']);rec.update(job_id=jid,state='QUEUED');self.write(rec);return rec
    def recover_known_incomplete(self,rec,c,db,report,reason):
        old=Path(rec['request_path']);link.require(link.sha(old.read_bytes())==rec['request_sha256'],'REQUEST_CHANGED')
        _,ctx=research.request_data(old.read_bytes());pid=rec['project_id']
        folder=self.path(pid).parent/uuid.uuid4().hex;folder.mkdir(parents=True,exist_ok=False);reqpath=folder/'REQUEST.zip'
        local=Store(db,recover_progress=False)
        try:
            link.require(local.project(pid)['revision']==rec['base_revision'] and not local.one('SELECT id FROM proposals WHERE request_id=?',(rec['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
            native.export_request(local,pid,str(reqpath),ctx.get('user_note') or '',workflow='V7',skill_v8=True)
        finally:local.close()
        raw=reqpath.read_bytes();m=link.inspect(raw,'REQUEST');link.require(m['base_revision']==rec['base_revision'],'PROJECT_REVISION_CHANGED')
        link.save(old.parent/'closed_checkpoint.json',rec)
        new={k:rec[k] for k in ('account','model','effort','workflow','port','gateway_id','auto_repair','research_version','auto_research_recovery')}
        new.update({k:m[k] for k in ('project_id','request_id','base_revision')})
        new.update(cinema_mode=rec.get('cinema_mode','FAST'),collaboration_reuse=rec.get('collaboration_reuse'),request_path=str(reqpath),request_sha256=link.sha(raw),job_id=None,state='RESEARCH_PENDING',repair_count=0,research_recovery_count=rec.get('research_recovery_count',0)+1,prior_reason=reason[:2000],parent_job_id=rec['job_id'],research_seed_folder=str(old.parent))
        self.write(new);report('GPT_INCOMPLETE · nghiên cứu bổ sung và tạo REQUEST mới (1 lần)')
        return self.research_submit(new,c,db,report)
    def context_probe(self):
        from .cp07_studio_candidate import assert_legacy_allowed
        assert_legacy_allowed(self.home,self.st.require_pid())
        from PySide6.QtWidgets import QInputDialog
        self.ready();pid=self.st.require_pid();size,ok=QInputDialog.getItem(self,'GPT context probe','Dữ liệu giả lập, có tốn hạn mức GPT. Chỉ kiểm tra 3 marker, không phải năng lực toàn bộ model.',['256000','512000','1000000'],0,False)
        if not ok:return
        if not self.st.confirm('Gửi thử '+size+' byte văn bản tổng hợp qua GPT2API? Không gửi nội dung phim.'):return
        c=self.client();account=self.account.currentData();model=self.model.currentData();effort=self.effort.currentText();folder=self.home/'hf16'/pid/'context_probes'
        link.require(bool(account and model),'CHON_TAI_KHOAN_MODEL')
        def work(report):
            from .hf16_fix01 import probe_gpt_context
            report('GPT · kiểm tra 3 marker trong dữ liệu giả lập')
            return probe_gpt_context(GPTTransport(c,account,model,effort,pid,folder/'gpt'),int(size),folder)
        self.run(pid,'Kiểm tra context GPT',work,lambda r:self.st.info(json.dumps(r,ensure_ascii=False,indent=2)))
    def estimate_settings(self):
        from PySide6.QtWidgets import QInputDialog
        from .hf16_adaptive import thresholds
        p=self.home/'hf16_estimate_limits.json';old=thresholds(link.load(p) if p.is_file() else None)
        value,ok=QInputDialog.getText(self,'Dung sai ước tính','PASS, WARNING, REVIEW (%) — REQUEST mới; không đổi REQUEST cũ',text=','.join(map(str,old)))
        if ok:link.save(p,list(thresholds([int(x.strip()) for x in value.split(',')])))
    def recover_draft(self):
        self.ready();pid=self.st.require_pid();rec=self.record(pid)
        from .cp07_studio_candidate import assert_legacy_allowed
        assert_legacy_allowed(self.home,pid)
        from .hf16_ai_router import policy
        if policy(self.home,pid)=='MUSE ONLY':raise ValueError('Phục hồi ZIP GPT cũ cần đối soát GPT; không gọi GPT trong Muse Only.')
        link.require(rec and rec.get('state') in ('REVIEW_REQUIRED','DRAFT_READY'),'NO_RECOVERABLE_DRAFT')
        if not self.st.confirm('Phục hồi bản biên kịch cũ, không nghiên cứu/biên kịch lại. GPT kiểm định và được phép sửa đúng lỗi khoa học trong bản nháp chưa duyệt (tối đa 1 lượt sửa, 1 lượt kiểm định lại). Giữ bản gốc, không chạy Muse; nhập thủ công sau khi xem kết quả?'):return
        c=self.client();db=self.st.store.path;root=self.path(pid).parent
        def work(report):
            from .hf16_recover_draft import recover
            local=Store(db,recover_progress=False)
            try:
                gpt=GPTTransport(c,rec['account'],rec['model'],rec['effort'],pid,Path(rec['request_path']).parent/'research_gpt')
                new=recover(rec,c,local,gpt,root,report);self.write(new);return new
            finally:local.close()
        def done(new):
            self.active=None;self.auto=None;self.status.setText('Phục hồi: '+new['state']+' · không tạo lại kịch bản');self.last_error.setText(new.get('validation_error',''))
        self.run(pid,'Phục hồi bản nháp + Fact Audit',work,done)
    def script_doctor(self,refresh=False):
        self.ready();pid=self.st.require_pid()
        from . import hf16_screenplay_review as review
        rows=self.st.store.proposals(pid)
        selected=getattr(getattr(self.st,'hf14_screenplay',None),'current',None)
        prop=next((r for r in rows if selected and r['id']==selected[0] and r['status'] in ('APPLIED','STAGED')),None)
        if prop is None:prop=next((r for r in rows if r['status']=='APPLIED'),None) or next((r for r in rows if r['status']=='STAGED'),None)
        snap=review.snapshot(self.st.store,pid,prop['id']) if prop else review.draft_snapshot(self.record(pid),pid,self.st.store.project(pid)['revision'])
        identity=snap['identity'];folder=self.home/'hf16'/pid/'gpt';cached=review.v86_report_path(self.home,snap).is_file() or (not refresh and review.report_path(self.home,snap).is_file())
        if not cached:
            from .cp07_studio_candidate import owner_path,bound_runtime
            if owner_path(self.home,pid).exists():
                ai=bound_runtime(self.home,pid,self.cp07_sessions.get(pid)).doctor()
            else:
                from .hf16_ai_router import from_studio
                ai=from_studio(self.st,pid,folder.parent)
            if not self.st.confirm('Đánh giá kịch bản '+str(identity.get('proposal_id') or identity['request_id'])+' · REV '+str(identity['current_revision'])+'?\nChỉ đánh giá bản kịch bản đã chọn, không sửa, không duyệt và không chạy Muse.'):return
        def work(report):
            return review.doctor(snap,None if cached else ai,self.home,refresh=refresh)
        def done(r):
            self.status.setText('Script Doctor · đã lưu nhận xét cho '+str(identity.get('proposal_id') or identity['request_id']))
            if self.st.pid==pid and hasattr(self.st,'hf14_screenplay'):
                self.st.hf14_screenplay.refresh();self.st.workspace_groups[0].setCurrentWidget(self.st.hf14_screenplay);self.st.hf14_screenplay.show_doctor(r)
            else:self.st.info('Đã lưu báo cáo Script Doctor; mở đúng dự án để xem.')
        self.run(pid,'Script Doctor · nhận xét độc lập',work,done)
    def revise_screenplay(self,snap,report,indices,note):
        self.ready();pid=self.st.require_pid();from . import hf16_revision as rev
        link.require(snap['identity']['project_id']==pid,'PROJECT_CHANGED');rev.ensure_available(self.st.store,snap)
        from .hf16_ai_router import from_studio
        db=self.st.store.path;folder=self.home/'hf16'/pid
        from .cp07_studio_candidate import owner_path,bound_runtime
        if owner_path(self.home,pid).exists():
            rt=bound_runtime(self.home,pid,self.cp07_sessions.get(pid))
            def work(notify):
                from filelock import FileLock
                from .cp07_studio_remaining import revision_preview
                with FileLock(str(self.home/'r8_production.lock'),timeout=0):
                    local=Store(db,recover_progress=False)
                    try:return revision_preview(local,pid,rt,snap,report,indices,note)
                    finally:local.close()
            def done(value):
                path,result=value;self.status.setText('CP07 · Bản sửa riêng '+result['audit']['state']+' · chưa áp dụng')
                if self.st.pid==pid:self.st.hf14_screenplay.show_candidate(path,result)
            self.run(pid,'CP07 · Tạo bản sửa riêng',work,done)
            return
        ai=from_studio(self.st,pid,folder)
        mode=self.cinema_mode.currentText();consultant=ai.muse if mode!='FAST' else None
        def work(notify):
            from .hf16_collaboration import consult
            local=Store(db,recover_progress=False);gpt=ai
            try:
                def collab(ctx):
                    notify('GPT ↔ Muse · tham vấn sáng tạo '+mode)
                    return consult(mode,gpt,consultant,self.home,self.home/'hf16'/pid/'collaboration',ctx,notify=notify)
                path,result=rev.create(local,snap,report,indices,note,gpt,collaboration=collab)
                if result['audit'].get('state')=='REVIEW_REQUIRED' and result['audit'].get('review',{}).get('unsupported'):
                    notify('GPT · sửa Fact cục bộ tối đa một lần; giữ bản sửa gốc')
                    return rev.repair_candidate(local,path,gpt)
                return path,result
            finally:local.close()
        def done(value):
            path,result=value;self.status.setText('Bản sửa riêng · '+result['audit']['state']+' · chưa áp dụng')
            if self.st.pid==pid:self.st.hf14_screenplay.show_candidate(path,result)
        self.run(pid,'Tạo bản sửa theo góp ý',work,done)
    def repair_revision_facts(self,path):
        self.ready();pid=self.st.require_pid();from . import hf16_revision as rev
        rec=link.load(path);link.require(rec['identity']['project_id']==pid,'PROJECT_CHANGED')
        from .hf16_ai_router import from_studio
        db=self.st.store.path;folder=self.home/'hf16'/pid
        from .cp07_studio_candidate import owner_path,bound_runtime
        rt=bound_runtime(self.home,pid,self.cp07_sessions.get(pid)) if owner_path(self.home,pid).exists() else None
        ai=None if rt is not None else from_studio(self.st,pid,folder)
        def work(notify):
            local=Store(db,recover_progress=False)
            try:
                if rt is not None:
                    from filelock import FileLock
                    from .cp07_revision_fact_repair import repair
                    with FileLock(str(self.home/'r8_production.lock'),timeout=0):return repair(local,path,rt)
                return rev.repair_candidate(local,path,ai)
            finally:local.close()
        def done(value):
            p,r=value;self.status.setText('Sửa fact cục bộ · '+r['audit']['state']+' · chưa áp dụng')
            if self.st.pid==pid:self.st.hf14_screenplay.show_candidate(p,r)
        self.run(pid,'Sửa fact cục bộ bản sửa đã lưu',work,done)
    def resume(self):
        self.ready();pid=self.st.require_pid();rec=self.record(pid)
        from .cp07_auto_reconnect import pending_auto
        from .cp07_studio_candidate import owner_path as owned
        if owned(self.home,pid).is_file() and rec and rec.get('state')=='CP07_PENDING' and pending_auto(self.home,pid):
            from .cp07_studio_ui import resume_owned_auto
            self.auto_recovery_attempts.pop(pid,None);self.auto_recovery_after.pop(pid,None)
            return resume_owned_auto(self,pid)
        from .cp07_studio_candidate import owner_path
        if owner_path(self.home,pid).exists():
            if rec and rec.get('state') in ('DRAFT_READY','IMPORT_PENDING','IMPORTED'):
                from .cp07_studio_candidate import read_owner
                from .cp07_ufs_auto import enabled
                if enabled(read_owner(self.home,pid)):
                    from .cp07_ufs_auto import script_ready
                    if rec['state']!='IMPORTED' or not script_ready(self.st.store,pid):
                        self.st.r8.set_auto(pid,'ufs_import');self.status.setText('AUTO A–Z · Tiếp tục nhập/đối chiếu cùng bản đã lưu.');return
                self.status.setText('CP07 · '+rec['state']+' — không tạo lại kịch bản.');return
            return self.send_cp07(resume=True)
        from .cp07_ufs_choice import intent_path
        pending=intent_path(self.home,pid)
        if pending.exists() or pending.is_symlink():return self.send_cp07()
        if rec and rec.get('provider')=='MUSE' and rec.get('state') in ('MUSE_PENDING','MUSE_FINAL_PENDING'):return self.send_muse(resume=True)
        if not rec:raise ValueError('Chưa có Job GPT cho dự án này.')
        if rec['state']=='RESEARCH_PENDING':
            c=self.client();db=self.st.store.path
            if rec.get('cinema_mode','FAST')!='FAST' and self.cinema_mode.currentText()=='FAST' and not rec.get('collaboration_reuse'):
                if not self.st.confirm('Tiếp tục cùng REQUEST bằng FAST, bỏ tham vấn Muse chưa hoàn tất? Không gửi lại hoặc hủy Job Muse cũ. Giữ toàn bộ receipt và nghiên cứu.'):return
                rec['cinema_mode']='FAST';self.write(rec)
            consultant=self.st.muse_client() if rec.get('cinema_mode','FAST')!='FAST' else None
            if not self.st.confirm('Tiếp tục nghiên cứu cùng REQUEST và khóa Job đã lưu? Không tự gửi lại Job chưa rõ.'):return
            def done(r):
                if r['state']=='QUEUED':self.set_tracking(pid)
                else:self.status.setText('Thiếu bằng chứng; chưa gửi biên kịch.')
            self.run(pid,'Tiếp tục nghiên cứu',lambda report:self.research_submit(rec,c,db,report,consultant),done);return
        if rec['state']=='RESEARCH_BLOCKED':self.status.setText('RESEARCH_BLOCKED — thiếu bằng chứng; chọn Phục hồi nghiên cứu.');return
        if rec['state']=='IMPORTED':self.status.setText('REQUEST đã được nhập.');return
        if rec['state']=='REPAIR_SUBMIT_PENDING':
            c=self.client();parent=rec['repair_parent']
            def work(report):
                # Read-only lookup of the deterministic child; no replay on timeout.
                try:jid=c.lookup(dict(rec,request_id='repair_'+parent))
                except link.LinkError as ex:
                    if str(ex).startswith('GATEWAY_HTTP_404'):return None
                    raise
                rec.update(job_id=jid,state='QUEUED');rec.pop('result_path',None);rec.pop('result_sha256',None);self.write(rec);return jid
            def done(jid):
                if jid:self.set_tracking(pid)
                else:self.status.setText('Chưa tìm thấy Job sửa; giữ checkpoint, không gửi lại tự động.')
            self.run(pid,'Đối chiếu Job sửa theo khóa',work,done);return
        if rec['state'] in ('DRAFT_READY','IMPORT_PENDING'):self.status.setText('ZIP đã nhận. Bấm Nhập ZIP đã nhận để kiểm định.');return
        if rec['state'] in ('FAILED','CANCELLED','REVIEW_REQUIRED','UNKNOWN'):
            self.status.setText('Job '+rec['state']+' — xem trong GPT2API, không tự gửi lại.');return
        if self.port.value()!=rec['port']:raise ValueError('Port không khớp phiên đã gửi.')
        c=self.client()
        if not rec.get('job_id'):
            retry=rec['state']=='NOT_FOUND_REVIEW'
            if retry and not self.st.confirm('Gateway cùng database chưa tìm thấy Job. Bạn muốn thử gửi lại ĐÚNG REQUEST gốc, cùng khóa idempotency, cùng tài khoản/model/Workflow? Không tạo REQUEST mới.'):return
            def work(report):
                try:rec['job_id']=c.lookup(rec)
                except link.LinkError as ex:
                    if not str(ex).startswith('GATEWAY_HTTP_404'):raise
                    if not retry:
                        rec['state']='NOT_FOUND_REVIEW';self.write(rec);return rec
                    health=c.same_gateway(rec);link.require(health.get('api_submissions') and not health.get('paused'),'GATEWAY_PAUSED_OR_API_DISABLED')
                    raw=Path(rec['request_path']).read_bytes();link.require(link.sha(raw)==rec['request_sha256'],'REQUEST_CHANGED');rec['job_id']=c.submit(raw,rec['account'],rec['model'],rec['effort'],rec['workflow'])
                rec['state']='QUEUED';self.write(rec);return rec
            def done(r):
                if r['state']=='NOT_FOUND_REVIEW':self.status.setText('Gateway cùng DB chưa tìm thấy Job. Kiểm tra Gateway; bấm Theo dõi lần nữa nếu muốn gửi lại đúng khóa.')
                else:self.set_tracking(pid)
            self.run(pid,'Đối chiếu Job theo REQUEST ID',work,done);return
        self.set_tracking(pid)
    def set_tracking(self,pid):self.active=pid;self.auto=None;self.status.setText('Đang theo dõi Job cũ. Sau khởi động lại, duyệt nhập bằng tay.')
    def recover_auto_tick(self):
        from .cp07_auto_reconnect import allowed_environment,pending_auto,MAX_ATTEMPTS
        from .cp07_studio_candidate import owner_path
        from time import monotonic
        if not allowed_environment() or self.inflight or self.st.workers or self.st.r8_busy() or not self.st.r8:return
        pid=self.st.pid
        if not pid or not owner_path(self.home,pid).is_file():return
        phase=self.st.r8.auto_state(pid).get('phase')
        if phase not in ('ufs_authoring','ufs_wait_gateway'):return
        if monotonic()<self.auto_recovery_after.get(pid,0):return
        if self.auto_recovery_attempts.get(pid,0)>=MAX_ATTEMPTS:self.st.r8.set_auto(pid,'hold');return
        if not self.st.gateway_control.online or not self.st.gateway_control.muse_ready_observed:return
        try:
            if not pending_auto(self.home,pid):return
            from .cp07_studio_ui import resume_owned_auto
            self.auto_recovery_attempts[pid]=self.auto_recovery_attempts.get(pid,0)+1
            self.auto_recovery_after[pid]=monotonic()+30
            resume_owned_auto(self,pid)
        except (ValueError,OSError,TypeError,KeyError) as ex:
            self.st.r8.set_auto(pid,'hold');self.status.setText('AUTO cần đối soát: '+str(ex)[:200])
    def tick(self):
        self.recover_auto_tick()
        if self.inflight or self.st.workers or self.st.r8_busy() or not self.active or self.active!=self.st.pid:return
        try:
            rec=self.record(self.active);pid=self.active
            if not rec or not rec.get('job_id'):self.active=None;return
            if rec['state']=='DRAFT_READY':
                auth=self.auto;self.active=None;self.auto=None
                if auth and auth[:2]==(pid,rec['request_id']):self.apply(rec,auth[2],True)
                return
            if rec.get('provider')=='MUSE':self.active=None;return
            if self.port.value()!=rec['port']:raise ValueError('Port thay đổi; dừng theo dõi.')
            c=self.client();db=self.st.store.path;muse_client=self.st.muse_client() if self.st.muse_token.text().strip() else None
            allow_repair=bool(self.auto and self.auto[:2]==(pid,rec['request_id']) and rec.get('auto_repair'))
            def work(report):
                status=c.status(rec['job_id'],rec);rec['state']=status['state'];folder=Path(rec['request_path']).parent
                feedback=None
                if rec['state'] in ('DRAFT_READY','REVIEW_REQUIRED','FAILED','CANCELLED','UNKNOWN'):
                    terminal=c.status(rec['job_id'],rec,True)
                    link.save(folder/('SCREENPLAY_JOB_'+rec['job_id']+'.json'),{k:terminal.get(k) for k in ('id','state','model','project','kind','error','created','updated','answer')})
                if rec['state']=='FAILED' and terminal.get('error')=='subscription_sharing_usage_limit_exceeded':
                    from .hf16_ai_router import MuseText
                    from .hf16_muse_screenplay import finish
                    rec.update(provider='MUSE',state='MUSE_FINAL_PENDING',gpt_failed_job_id=rec['job_id']);self.write(rec)
                    if muse_client is None:raise ValueError('Cần cấu hình Muse trước khi phục hồi')
                    local=Store(db,recover_progress=False)
                    try:rec=finish(local,rec,MuseText(muse_client,self.home,pid,folder/'muse_jobs'),report)
                    finally:local.close()
                    self.write(rec);return rec
                if rec['state']=='REVIEW_REQUIRED' and status.get('error')=='GPT_INCOMPLETE' and rec.get('auto_research_recovery') and rec.get('research_recovery_count',0)<1 and research.incomplete_is_research(terminal.get('answer')):
                    self.write(rec)
                    return self.recover_known_incomplete(rec,c,db,report,str(terminal.get('answer')))
                if rec['state']=='DRAFT_READY':
                    raw=c.result(rec['job_id'],rec);dest=folder/('GPT_RESULT_'+rec['job_id']+'.zip');link.atomic(dest,raw);rec.update(result_path=str(dest),result_sha256=link.sha(raw))
                    # Preflight never applies a proposal. Preserve every original response.
                    if allow_repair:
                        report('AUTO VALIDATE • kiểm tra kịch bản')
                        local=Store(db,recover_progress=False)
                        try:
                            from .hf11_repair import prepare_import
                            actual=Path(prepare_import(local,pid,dest,'GPT2API',report))
                            check=hf10_repair.preflight(local,pid,actual)
                            if check['ok'] and actual!=dest:
                                rec.update(result_path=str(actual),result_sha256=link.sha(actual.read_bytes()))
                            link.save(folder/('PREFLIGHT_'+rec['job_id']+'.json'),check)
                            if not check['ok']:
                                rec['state']='REVIEW_REQUIRED';rec['validation_error']=check['error'];report('AUTO VALIDATE • từ chối',detail=check['error'])
                                # Do not ask GPT to repair identity, revision, approval or existing proposal problems.
                                if not set(check['failed_checks'])&{'A01','A02','A03','A04','A05','A06','A07','A08','A11'} and (check['error'] in ('Storyboard thiếu Master','Keyframe thiếu Master','Ảnh phụ thiếu Master đã khóa') or (check['failed_checks'] and set(check['failed_checks'])<={'F01','F03','F04','F05','E01','E02','E07','E10','E11','E12','E13','E14','E16','G10','PROMPT_LENGTH','IMAGE_JOB_STRUCTURE','HF05_GPT_MASTER_PROMPTS','D_POLICY','B07','B08','B09'}|{'STRUCT_'+k for k in ('characters','environments','scenes','shots','asset_slots')}|{'F_'+k for k in ('camera','action','lighting','audio','continuity_in','continuity_out')})) and local.project(pid)['revision']==rec['base_revision'] and not local.one('SELECT id FROM proposals WHERE request_id=?',(rec['request_id'],)):
                                    feedback='Repair only failing fields; preserve locked dialogue and all valid data. '+json.dumps({'findings':check.get('findings',[]),'error':check['error'],'failed_checks':check['failed_checks']},ensure_ascii=False)[:1270]
                        finally:local.close()
                elif rec['state']=='REVIEW_REQUIRED' and status.get('error') in ('RESULT_NOT_JSON','RESULT_NOT_OBJECT','RESULT_FILE_MAP_INVALID','RESULT_FILES_INVALID','RESULT_ENTITY_INVALID','MASTER_PROMPTS_MISSING','MASTER_PROMPT_INVALID','CHARACTER_VOICE_TARGET_INVALID','SHOT_INVALID','SCENE_DURATION_MISMATCH','IMAGE_JOBS_INVALID','RESULT_NOT_READY'):
                    feedback=status['error']
                if rec['state']=='DRAFT_READY' and rec.get('research_version'):
                    report('GPT · kiểm tra dữ kiện trong bản nháp trước import')
                    pack=link.load(folder/'research_pack.json');link.require(research.hash_obj(pack)==rec['evidence_sha256'],'EVIDENCE_PACK_CHANGED')
                    from .hf16_fact_repair import audit_and_repair
                    local=Store(db,recover_progress=False)
                    try:
                        path=Path(rec['result_path']);actual,audit=audit_and_repair(path.read_bytes(),pack,GPTTransport(c,rec['account'],rec['model'],rec['effort'],pid,folder/'research_gpt'),folder,local,pid,path,report,allow_repair=allow_repair)
                    finally:local.close()
                    rec.update(result_path=str(actual),result_sha256=link.sha(actual.read_bytes()),fact_audit=audit)
                    if audit['state'] not in ('AI_REVIEWED_PASS','NOT_REQUIRED'):
                        rec.update(state='REVIEW_REQUIRED',validation_error='FACT_AUDIT_REVIEW_REQUIRED')
                if feedback and allow_repair and not rec.get('repair_count'):
                    link.require(link.sha(Path(rec['request_path']).read_bytes())==rec['request_sha256'],'REQUEST_CHANGED')
                    local=Store(db,recover_progress=False)
                    try:link.require(local.project(pid)['revision']==rec['base_revision'] and not local.one('SELECT id FROM proposals WHERE request_id=?',(rec['request_id'],)),'PROJECT_REVISION_OR_PROPOSAL_CHANGED')
                    finally:local.close()
                    report('AUTO REPAIR • gửi tối đa 1 Job sửa',detail=feedback[:350])
                    parent=rec['job_id'];rec.update(state='REPAIR_SUBMIT_PENDING',repair_count=1,repair_parent=parent);self.write(rec)
                    d=managed.read_descriptor();snap=managed.status(d);link.require(snap['gateway_id']==rec['gateway_id'],'GATEWAY_DATABASE_CHANGED')
                    reply=managed.action(d,'repair',job_id=parent,feedback=feedback[:1500]);jid=reply.get('job_id');link.require(isinstance(jid,str) and link.HEX.fullmatch(jid),'INVALID_REPAIR_JOB_ID')
                    rec.update(job_id=jid,state='QUEUED');rec.pop('result_path',None);rec.pop('result_sha256',None);rec.pop('validation_error',None)
                self.write(rec);return rec
            def done(r):
                if r['state']=='QUEUED' and self.auto and self.auto[0]==pid and self.auto[1]!=r['request_id']:self.auto=(pid,r['request_id'],self.auto[2])
                self.status.setText('GPT2API '+r['state']+': '+str(r.get('job_id') or '—'))
                if r.get('validation_error'):self.last_error.setText('Preflight: '+r['validation_error'])
                elif r['state']=='REVIEW_REQUIRED':self.last_error.setText('Gateway yêu cầu kiểm tra; xem Job và chẩn đoán.')
                if r['state'] not in ('QUEUED','RUNNING','DRAFT_READY'):self.active=None;self.auto=None
                elif r['state']=='DRAFT_READY' and not self.auto:self.active=None;self.status.setText('Đã nhận ZIP nháp. Bấm Nhập ZIP đã nhận.')
            self.run(pid,'Theo dõi GPT2API',work,done)
        except Exception as e:self.active=None;self.auto=None;self.status.setText(str(e));self.last_error.setText('Lỗi gần nhất: '+str(e))
    def import_saved(self):
        self.ready();rec=self.record(self.st.require_pid())
        if not rec or rec['state'] not in ('DRAFT_READY','IMPORT_PENDING'):raise ValueError('Chưa có ZIP nháp đã nhận.')
        self.apply(rec,False if rec.get('recovery_parent') or rec.get('cp07_candidate') else self.st.r8_auto_import.isChecked(),False)
    def apply(self,rec,muse,authorized):
        pid=self.st.require_pid();link.require(pid==rec['project_id'],'PROJECT_CHANGED')
        if rec.get('cp07_candidate'):
            from .cp07_studio_candidate import verified_draft
            _,pinned=verified_draft(self.home,pid)
            link.require(pinned==rec,'CP07_IMPORT_CHECKPOINT_CHANGED')
        existing=self.st.store.one('SELECT status FROM proposals WHERE project_id=? AND request_id=?',(pid,rec['request_id']))
        if existing:
            if existing['status']=='APPLIED':
                rec['state']='IMPORTED';self.write(rec);self.status.setText('REQUEST đã áp dụng, không nhập lại.')
                if authorized and muse and rec.get('cp07_candidate'):
                    from .cp07_ufs_auto import accept_import,enabled
                    from .cp07_studio_candidate import read_owner
                    if enabled(read_owner(self.home,pid)):
                        accept_import(self.st.store,pid)
                        self.st.r8.set_auto(pid,'film' if self.st.r8.auto_state(pid).get('phase')=='importing' else 'hold')
                return
            raise ValueError('REQUEST đã có proposal. Kiểm tra bản nháp hiện có; không tự áp dụng lại.')
        link.require(link.sha(Path(rec['request_path']).read_bytes())==rec['request_sha256'],'REQUEST_CHANGED')
        raw=Path(rec['result_path']).read_bytes()
        if rec.get('research_version'):
            pack=link.load(Path(rec['request_path']).parent/'research_pack.json');link.require(research.hash_obj(pack)==rec['evidence_sha256'],'EVIDENCE_PACK_CHANGED')
            a=rec.get('fact_audit',{});link.require(a.get('state') in ('AI_REVIEWED_PASS','NOT_REQUIRED') and a.get('result_sha256')==link.sha(raw) and a.get('evidence_sha256')==rec['evidence_sha256'],'FACT_AUDIT_REQUIRED')
        link.require(link.sha(raw)==rec['result_sha256'],'DRAFT_CHANGED');m=link.inspect(raw,'PRODUCTION_PACKAGE');link.require(all(m[k]==rec[k] for k in ('project_id','request_id','base_revision')),'DRAFT_REQUEST_MISMATCH');link.require(self.st.store.project(pid)['revision']==rec['base_revision'],'PROJECT_REVISION_CHANGED')
        def success():
            rec['state']='IMPORTED'
            try:self.write(rec)
            except OSError:self.status.setText('Đã nhập vào DB; chưa cập nhật được checkpoint. Không nhập lại.');return
            self.status.setText('Đã nhập qua validator Studio.')
        def rejected(err):
            if authorized and muse and rec.get('cp07_candidate'):self.st.r8.set_auto(pid,'hold')
            self.last_error.setText('IMPORT chưa đạt: '+str(err));self.status.setText('IMPORT chưa đạt — giữ nguyên Job, xem báo cáo.');self.st.error(err)
        self.st.r8_import(path=rec['result_path'],auto_override=muse,authorized=authorized,on_applied=success,source=({'MUSE':'MUSE2API','GPT':'GPT2API','CLAUDE':'CLAUDE','GEMINI':'GEMINI'}.get(rec.get('creative_provider'),'CP07') if rec.get('cp07_candidate') else ('MUSE2API' if rec.get('provider')=='MUSE' else 'GPT2API')),on_rejected=rejected)
    def archive(self):
        self.ready();pid=self.st.require_pid();rec=self.record(pid)
        from .cp07_studio_candidate import assert_legacy_allowed
        assert_legacy_allowed(self.home,pid)
        if not rec:raise ValueError('Không có checkpoint.')
        if rec['state'] not in ('IMPORTED','FAILED','CANCELLED','REVIEW_REQUIRED','RESEARCH_BLOCKED','DRAFT_READY','UNKNOWN','SUBMIT_PENDING'):
            raise ValueError('Job có thể đang chạy. Không đóng checkpoint khi chưa xác minh.')
        # Only local tracking is closed; no new submission is made.
        if not self.st.confirm('Đóng theo dõi cục bộ, lưu toàn bộ REQUEST và kết quả? Bạn phải kiểm tra Gateway, chắc chắn Job đã kết thúc hoặc quyết định không dùng kết quả đó. Không hủy Job từ nút này. Không được gửi lại khi kết quả còn chưa rõ.'):return
        if rec['state'] in ('UNKNOWN','SUBMIT_PENDING'):
            raise ValueError('Kết quả còn chưa rõ; giữ checkpoint, đối chiếu Gateway hoặc dùng ZIP thủ công. Không tạo yêu cầu thay thế tự động.')
        link.save(Path(rec['request_path']).parent/'closed_checkpoint.json',rec);self.path(pid).unlink();self.active=None;self.auto=None;self.status.setText('Đã lưu và đóng checkpoint. Không xóa dữ liệu Gateway.')
    def open_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        pid=self.st.require_pid();p=self.path(pid).parent;p.mkdir(parents=True,exist_ok=True);QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))
