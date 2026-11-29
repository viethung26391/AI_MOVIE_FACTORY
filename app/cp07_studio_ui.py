"""Explicit candidate screenplay launcher; secrets only in RAM.

Not a full production mode switch. All connection choices must be explicit.
No auto-import, no media, no provider probe when opening the dialog.
"""
from pathlib import Path
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QLineEdit,QSpinBox,QDialogButtonBox
from .cp07_production_policy import normalize,STRATEGIES
from .hf16_ai_router import MULTI_MODES,production_allowlist,MuseText
from .hf15_auto import GPTTransport
from .ai_provider_adapters import ClaudeTextAdapter,GeminiTextAdapter,ClaudeHttpTransport,GeminiHttpTransport
from .cp07_runtime import RuntimeEndpoints
from .cp07_unified_router import RouteError,digest
from .cp07_studio_candidate import ensure_fresh,read_owner,execute,bound_runtime


def launch(panel,*,resume=False,bind_only=False):
    panel.ready();st=panel.st;pid=st.require_pid();home=Path(panel.home).resolve()
    previous=read_owner(home,pid) if resume or bind_only else None
    if previous is None:ensure_fresh(st.store,pid)
    dlg=QDialog(panel);dlg.setWindowTitle('CP07 · Kịch bản Multi-AI (nghiệm thu)')
    v=QVBoxLayout(dlg);msg=QLabel('Chỉ dự án mới. Tạo bản nháp qua Router CP07 và Validator thật; có thể dùng hạn mức AI. Không tự nhập, không render. API key chỉ giữ trong phiên này.')
    msg.setWordWrap(True);v.addWidget(msg);form=QFormLayout();v.addLayout(form)
    mode=QComboBox();mode.addItems(MULTI_MODES);mode.setCurrentText('GPT + MUSE')
    level=QComboBox();level.addItems(STRATEGIES);level.setCurrentText(panel.cinema_mode.currentText())
    selected=QLineEdit('CLAUDE,GEMINI,GPT,MUSE');priority=QLineEdit('GPT,MUSE')
    form.addRow('Chế độ',mode);form.addRow('Sáng tạo',level);form.addRow('AUTO: AI được phép',selected);form.addRow('Thứ tự Text',priority)
    claude_model=QLineEdit();claude_base=QLineEdit('https://api.anthropic.com');claude_key=QLineEdit();claude_key.setEchoMode(QLineEdit.Password)
    gemini_model=QLineEdit('gemini-2.5-flash');gemini_key=QLineEdit();gemini_key.setEchoMode(QLineEdit.Password)
    output=QSpinBox();output.setRange(1024,131072);output.setValue(32768)
    for label,w in [('Claude model',claude_model),('Claude HTTPS base',claude_base),('Claude API key',claude_key),('Gemini model',gemini_model),('Gemini API key',gemini_key),('Giới hạn token đầu ra (chưa đo)',output)]:form.addRow(label,w)
    def defaults():
        is_auto=mode.currentText()=='AUTO SMART PRO';selected.setEnabled(is_auto)
        allowed=production_allowlist(mode.currentText(),[x.strip().upper() for x in selected.text().split(',')] if is_auto else None)
        priority.setText(','.join(x for x in ('GPT','CLAUDE','GEMINI','MUSE') if x in allowed))
    mode.currentTextChanged.connect(lambda _:defaults())
    defaults()
    if previous:
        p=previous['policy'];mode.setCurrentText(p['mode']);level.setCurrentText(p['creativity'])
        selected.setText(','.join(p['enabled_providers']));priority.setText(','.join(p['priority']))
        for w in (mode,level,selected,priority):w.setEnabled(False)
        if 'CLAUDE' in previous['connections']:claude_model.setText(previous['connections']['CLAUDE']['model_id'])
        if 'GEMINI' in previous['connections']:gemini_model.setText(previous['connections']['GEMINI']['model_id'])
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject);v.addWidget(buttons)
    if dlg.exec()!=QDialog.Accepted:return
    chosen=mode.currentText();providers=production_allowlist(chosen,[x.strip().upper() for x in selected.text().split(',')] if chosen=='AUTO SMART PRO' else None)
    policy=normalize(chosen,enabled_providers=sorted(providers),priority=[x.strip().upper() for x in priority.text().split(',')],creativity=level.currentText())
    # Avoid constructing durable adapter folders until freshness is checked by
    # execute(). Constructors use an existing neutral project directory; the
    # fresh check allows empty connection directories only.
    cfg={};root=home/'hf16'/pid/'runtime_studio'
    def add(p,t,identity,ready):cfg[p]={'connection_id':p+'_'+digest(identity)[:32],'transport':t,'ready':ready}
    if 'MUSE' in providers:
        t=MuseText(st.muse_client(),home,pid,root/'muse')
        add('MUSE',t,{'base':t.client.base},lambda t=t:bool(t.check()))
    if 'GPT' in providers:
        a=panel.account.currentData();m=panel.model.currentData();e=panel.effort.currentText()
        if not a or not m:raise RouteError('CP07_CHOOSE_GPT_ACCOUNT_MODEL')
        t=GPTTransport(panel.client(),a,m,e,pid,root/'gpt')
        add('GPT',t,{'account':a,'model':m,'effort':e},lambda t=t:bool(t.check()))
    if 'CLAUDE' in providers:
        m=claude_model.text().strip()
        if not m:raise RouteError('CP07_CHOOSE_CLAUDE_MODEL')
        t=ClaudeTextAdapter(home,pid,model=m,policy=chosen,enabled_providers=providers,
              transport=ClaudeHttpTransport(claude_key.text(),base_url=claude_base.text().strip(),max_tokens=output.value()))
        add('CLAUDE',t,{'model':m,'base':t.transport.base,'output':output.value()},lambda:True)
    if 'GEMINI' in providers:
        m=gemini_model.text().strip()
        if not m:raise RouteError('CP07_CHOOSE_GEMINI_MODEL')
        t=GeminiTextAdapter(home,pid,model=m,policy=chosen,enabled_providers=providers,
              transport=GeminiHttpTransport(gemini_key.text(),max_output_tokens=output.value()))
        add('GEMINI',t,{'model':m,'output':output.value()},lambda:True)
    claude_key.clear();gemini_key.clear()
    runtime=RuntimeEndpoints(home,pid,policy,cfg)
    if previous and previous['policy']!=policy:raise RouteError('CP07_CANDIDATE_POLICY_CHANGED')
    if previous:bound_runtime(home,pid,runtime)
    if bind_only:
        panel.cp07_sessions[pid]=runtime
        panel.status.setText('CP07 · Đã kết nối lại cấu hình phiên; chưa xác minh API live.')
        return
    panel.cp07_sessions[pid]=runtime
    st.save_creative_note();note=st.r8_note.text();db=st.store.path
    def work(notify):
        from .storage import Store
        local=Store(db,recover_progress=False)
        try:return execute(local,pid,runtime,notify,resume=resume,note=note,auto_fact_repair=panel_auto_repair)
        finally:local.close()
    panel_auto_repair=panel.auto_repair.isChecked()
    def done(rec):
        panel.active=None;panel.auto=None
        panel.status.setText('CP07 · '+rec['state']+' — '+('Nhập ZIP đã nhận để kiểm định.' if rec['state']=='DRAFT_READY' else 'Giữ checkpoint.'))
        panel.last_error.setText(rec.get('validation_error',''))
    panel.run(pid,'CP07 · Multi-AI screenplay',work,done)
