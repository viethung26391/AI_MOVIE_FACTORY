"""FIX03 P4B: Studio launcher uses saved API pools for new CP07 projects.

Existing FIX02 owners retain their exact legacy direct contract; never silently
migrate a project's owner, model or provider. No paid probe in the dialog.
"""
from pathlib import Path
from PySide6.QtWidgets import QDialog,QVBoxLayout,QFormLayout,QLabel,QComboBox,QLineEdit,QSpinBox,QDialogButtonBox,QCheckBox,QFileDialog,QPushButton
from .cp07_production_policy import normalize,STRATEGIES
from .hf16_ai_router import MULTI_MODES,production_allowlist,MuseText,UsageLimit
from .hf15_auto import GPTTransport
from .ai_provider_adapters import ClaudeTextAdapter,GeminiTextAdapter,ClaudeHttpTransport,GeminiHttpTransport
from .cp07_runtime import RuntimeEndpoints
from . import cp07_credit_guard as credit
from .cp07_unified_router import RouteError,digest
from .cp07_studio_candidate import ensure_fresh,read_owner,execute,bound_runtime

DIRECT={'CLAUDE','GEMINI'}

def legacy_direct(previous):
    if previous is None:return set()
    rows={p:v for p,v in previous['connections'].items() if p in DIRECT and v!=credit.blocked_identity(p)}
    legacy={p for p,v in rows.items() if not v['connection_id'].startswith('POOL_'+p+'_')}
    if legacy and legacy!=set(rows):raise RouteError('CP07_MIXED_CONNECTION_GENERATION_REVIEW')
    return legacy

def policy_blocked_direct(providers,previous=None):
    direct=set(providers)&DIRECT
    if previous is not None:
        return {p for p in direct if previous['connections'].get(p)==credit.blocked_identity(p)}
    return {p for p in direct if credit.direct_block_reason(p) is not None}

def gpt_ready(t):
    try:return bool(t.check())
    except UsageLimit:return False  # exact existing gateway's pre-send limit gate

def assemble_runtime(panel,home,pid,policy,models,*,previous=None,legacy_values=None,studio_intelligence=False,native_screenplay=False,creative_markdown=False):
    """Same runtime factory used by launch; never chooses an unselected model."""
    policy=normalize(**policy)
    providers=set(policy['enabled_providers']);direct=providers&DIRECT
    if previous and previous['policy']!=policy:raise RouteError('CP07_CANDIDATE_POLICY_CHANGED')
    blocked=policy_blocked_direct(providers,previous)
    if set(models)!=direct or any(not isinstance(models[p],str) or not models[p].strip() for p in direct-blocked):
        raise RouteError('CP07_CHOOSE_SAVED_API_MODEL')
    if type(studio_intelligence) is not bool:raise RouteError('STUDIO_INTELLIGENCE_CONFIG')
    if previous is not None and previous.get('studio_intelligence',False)!=studio_intelligence:
        raise RouteError('STUDIO_INTELLIGENCE_OWNER_CHANGED')
    from .cp07_native_output import VERSION
    if type(native_screenplay) is not bool or (native_screenplay and 'MUSE' not in providers):
        raise RouteError('NATIVE_SCREENPLAY_CONFIG')
    if previous is not None and previous.get('native_output_version')!=(VERSION if native_screenplay else None):
        raise RouteError('NATIVE_OUTPUT_OWNER_CHANGED')
    from .cp07_creative_workflow import VERSION as CREATIVE_VERSION,check_policy
    check_policy(policy,native_screenplay,creative_markdown)
    if previous is not None and previous.get('creative_output_version')!=(CREATIVE_VERSION if creative_markdown else None):
        raise RouteError('CREATIVE_OUTPUT_OWNER_CHANGED')
    legacy=legacy_direct(previous)
    if bool(legacy_values)!=bool(legacy) or (legacy and legacy!=direct):
        raise RouteError('CP07_LEGACY_CONNECTION_SCOPE')
    st=panel.st;cfg={};root=Path(home)/'hf16'/pid/'runtime_studio'
    def add(p,t,identity,ready):cfg[p]={'connection_id':p+'_'+digest(identity)[:32],'transport':t,'ready':ready}
    if 'MUSE' in providers:
        t=MuseText(st.muse_client(),home,pid,root/'muse')
        add('MUSE',t,{'base':t.client.base},lambda t=t:bool(t.check()))
    if 'GPT' in providers:
        # Read-only catalog refresh, never start/restart the gateway or select a
        # different model. A bound project still uses its exact locked identity.
        if not panel.accounts or not panel.managed_ready:
            from . import managed_common
            panel.apply_managed_catalog(managed_common.status())
        if previous is not None:
            from .cp07_mega05_fix02b import locked_gpt_selection
            from .gpt_gateway_link import EFFORTS
            try:a,m,e=locked_gpt_selection(previous,panel.accounts,EFFORTS)
            except RouteError:
                from . import managed_common
                panel.apply_managed_catalog(managed_common.status())
                a,m,e=locked_gpt_selection(previous,panel.accounts,EFFORTS)
            if callable(getattr(panel,'show_locked_selection',None)):panel.show_locked_selection(a,m,e)
        else:
            a=panel.account.currentData();m=panel.model.currentData();e=panel.effort.currentText()
            if not m:
                from .hf14_policy import DEFAULT_MODEL
                desired=panel.prefs.get('model',DEFAULT_MODEL)
                eligible=[row for row in panel.accounts if row.get('connected') and desired in [item[0] for item in row.get('models',[])]]
                if eligible:
                    panel.account.setCurrentIndex(panel.account.findData(eligible[0]['id']))
                    panel.models();a=panel.account.currentData();m=panel.model.currentData()
            if not a or not m:raise RouteError('CP07_CHOOSE_GPT_ACCOUNT_MODEL · Kiểm tra / nạp tài khoản GPT và chọn đúng model; không tự đổi model.')
        t=GPTTransport(panel.client(),a,m,e,pid,root/'gpt')
        add('GPT',t,{'account':a,'model':m,'effort':e},lambda t=t:gpt_ready(t))
    if not legacy:
        return RuntimeEndpoints.from_pool(home,pid,policy,cfg,{p:m for p,m in models.items() if p not in blocked},blocked_direct=blocked,shared_muse_health=studio_intelligence,studio_intelligence=studio_intelligence,native_screenplay=native_screenplay,creative_markdown=creative_markdown)
    # Only a previously bound FIX02 direct owner may use this compatibility
    # path. Exact owner comparison is still required before use by launch.
    output=legacy_values['output']
    if 'CLAUDE' in legacy:
        m=models['CLAUDE']
        t=ClaudeTextAdapter(home,pid,model=m,policy=policy['mode'],enabled_providers=providers,
              transport=ClaudeHttpTransport(legacy_values['CLAUDE'],base_url=legacy_values['base'],max_tokens=output))
        add('CLAUDE',t,{'model':m,'base':t.transport.base,'output':output},lambda:True)
    if 'GEMINI' in legacy:
        m=models['GEMINI']
        t=GeminiTextAdapter(home,pid,model=m,policy=policy['mode'],enabled_providers=providers,
              transport=GeminiHttpTransport(legacy_values['GEMINI'],max_output_tokens=output))
        add('GEMINI',t,{'model':m,'output':output},lambda:True)
    return RuntimeEndpoints(home,pid,policy,cfg,blocked_direct=blocked,shared_muse_health=studio_intelligence,studio_intelligence=studio_intelligence,native_screenplay=native_screenplay,creative_markdown=creative_markdown)

def resume_owned_auto(panel,pid):
    """Reuse an exact owner and existing AUTO consent; never open new-project dialog."""
    panel.ready();st=panel.st;home=Path(panel.home).resolve()
    from .cp07_studio_candidate import verified_checkpoint
    from .cp07_ufs_auto import enabled
    from .cp07_mega05_fix02b import restore_runtime
    from .cp07_ufs_batch_run import read_grant
    owner,rec=verified_checkpoint(home,pid)
    if not enabled(owner) or rec.get('state')!='CP07_PENDING' or rec.get('terminal_refusal') or rec.get('result_path'):
        raise RouteError('UFS_AUTO_PENDING_CHECKPOINT_REQUIRED')
    if read_grant(st.store,pid) is not None:return resume_batch(panel,pid)
    runtime=restore_runtime(panel,pid);db=st.store.path
    def work(notify):
        from .storage import Store
        local=Store(db,recover_progress=False)
        try:return execute(local,pid,runtime,notify,resume=True,auto_fact_repair=owner['auto_fact_repair'])
        finally:local.close()
    def done(result):
        panel.active=None;panel.auto=None
        panel.status.setText('AUTO A–Z · '+result['state']+' · đã giữ yêu cầu cũ')
        panel.last_error.setText(result.get('validation_error',''))
        if st.r8.auto_state(pid).get('phase')=='ufs_authoring':
            st.r8.set_auto(pid,'ufs_import' if result['state']=='DRAFT_READY' else 'hold')
    st.r8.set_auto(pid,'ufs_authoring')
    panel.run(pid,'CP07 · AUTO phục hồi cùng checkpoint',work,done)


def resume_pending(panel,pid):
    from .cp07_ufs_resume import recovery_options,runtime_binding,verify_runtime
    st=panel.st;home=Path(panel.home).resolve()
    options,config=recovery_options(st.store,pid)
    previous=runtime_binding(config)
    if legacy_direct(previous):raise RouteError('UFS_RECOVERY_LEGACY_DIRECT_RECONNECT_REQUIRED')
    models={p:config['connections'][p]['model_id'] for p in DIRECT if p in config['policy']['enabled_providers']}
    runtime=assemble_runtime(panel,home,pid,config['policy'],models,previous=previous,**config['runtime_flags'])
    verify_runtime(config,runtime)
    panel.cp07_sessions[pid]=runtime;db=st.store.path
    def work(notify):
        from .storage import Store
        local=Store(db,recover_progress=False)
        try:return execute(local,pid,runtime,notify,**options)
        finally:local.close()
    def done(rec):
        panel.active=None;panel.auto=None
        panel.status.setText('CP07 · '+rec['state']+' — giữ nguyên yêu cầu đã lưu.')
        panel.last_error.setText(rec.get('validation_error',''))
        if options['auto_az'] and st.r8.auto_state(pid).get('phase')=='ufs_authoring':st.r8.set_auto(pid,'ufs_import' if rec.get('state')=='DRAFT_READY' else 'hold')
    if options['auto_az']:st.r8.set_auto(pid,'ufs_authoring')
    panel.run(pid,'CP07 · Khôi phục AUTO Skill',work,done)


def resume_batch(panel,pid):
    from .cp07_ufs_batch_run import read_grant,next_member
    from .cp07_ufs_resume import runtime_binding,verify_runtime
    from .cp07_ufs_setup import load_selection
    from .cp07_ufs_choice import intent_path
    from .cp07_studio_candidate import owner_path,verified_draft
    from .cp07_ufs_auto import script_ready
    panel.ready();st=panel.st;home=Path(panel.home).resolve()
    got=read_grant(st.store,pid)
    if got is None:raise RouteError('UFS_BATCH_GRANT_REQUIRED')
    manifest,grant=got
    if next_member(st.store,manifest,grant)!=pid:raise RouteError('UFS_BATCH_ACTIVE_MEMBER_REQUIRED · Dùng Tiếp tục AUTO trong bộ sản xuất.')
    has_owner=owner_path(home,pid).is_file()
    if not has_owner and intent_path(home,pid).exists():return resume_pending(panel,pid)
    config=grant['config'];previous=runtime_binding(config)
    if legacy_direct(previous):raise RouteError('UFS_BATCH_LEGACY_DIRECT_NOT_ALLOWED')
    models={p:config['connections'][p]['model_id'] for p in DIRECT if p in config['policy']['enabled_providers']}
    runtime=assemble_runtime(panel,home,pid,config['policy'],models,previous=previous,**config['runtime_flags']);verify_runtime(config,runtime)
    panel.cp07_sessions[pid]=runtime
    rec=panel.record(pid)
    if has_owner and rec and rec.get('state') in ('DRAFT_READY','IMPORT_PENDING','IMPORTED'):
        verified_draft(home,pid)
        st.r8.set_auto(pid,'film' if rec['state']=='IMPORTED' and script_ready(st.store,pid) else 'ufs_import');return
    options={'resume':True,'auto_fact_repair':config['auto_fact_repair']} if has_owner else dict(load_selection(home,pid),auto_az=True,auto_fact_repair=config['auto_fact_repair'],note=grant['first_note'] if manifest['members'][0]['project_id']==pid else '')
    db=st.store.path
    def work(notify):
        from .storage import Store
        local=Store(db,recover_progress=False)
        try:return execute(local,pid,runtime,notify,**options)
        finally:local.close()
    def done(rec):
        panel.active=None;panel.auto=None;panel.status.setText('AUTO lô · '+rec['state']);panel.last_error.setText(rec.get('validation_error',''))
        if st.r8.auto_state(pid).get('phase')=='ufs_authoring':st.r8.set_auto(pid,'ufs_import' if rec.get('state')=='DRAFT_READY' else 'hold')
    st.r8.set_auto(pid,'ufs_authoring');panel.run(pid,'CP07 · AUTO lô phim',work,done)


def launch(panel,*,resume=False,bind_only=False):
    panel.ready();st=panel.st;pid=st.require_pid();home=Path(panel.home).resolve()
    from .cp07_ufs_choice import intent_path
    from .cp07_studio_candidate import owner_path
    from .cp07_ufs_batch_run import read_grant
    if not bind_only and read_grant(st.store,pid) is not None:return resume_batch(panel,pid)
    pending=intent_path(home,pid)
    if not owner_path(home,pid).exists() and (pending.exists() or pending.is_symlink()):
        if bind_only:raise RouteError('UFS_PENDING_CONCEPT_USE_RESUME')
        return resume_pending(panel,pid)
    previous=read_owner(home,pid) if resume or bind_only else None
    from .cp07_ufs_setup import load_selection
    first=load_selection(home,pid) if previous is None else None
    if previous is None:ensure_fresh(st.store,pid,allow_auto_intent=True)
    legacy=legacy_direct(previous)
    dlg=QDialog(panel);dlg.setWindowTitle('CP07 · Kịch bản Multi-AI (nghiệm thu)')
    v=QVBoxLayout(dlg)
    msg=QLabel('Kịch bản qua Router CP07 và Validator thật; có thể dùng hạn mức AI. Không tự nhập hoặc render. '
               +('Dự án FIX02: nhập lại kết nối cũ, Key chỉ giữ trong phiên.' if legacy else
                 'Claude/Gemini API Pool được bảo toàn; quyền gửi phụ thuộc chính sách credit.'))
    msg.setWordWrap(True);v.addWidget(msg);form=QFormLayout();v.addLayout(form)
    mode=QComboBox();mode.setObjectName('cp07Mode');mode.addItems(MULTI_MODES);mode.setCurrentText('GPT + MUSE')
    level=QComboBox();level.addItems(STRATEGIES);level.setCurrentText(panel.cinema_mode.currentText())
    selected=QLineEdit('CLAUDE,GEMINI,GPT,MUSE');priority=QLineEdit('GPT,MUSE')
    form.addRow('Chế độ',mode);form.addRow('Sáng tạo',level);form.addRow('AUTO: AI được phép',selected);form.addRow('Thứ tự Text',priority)
    models={}
    for p in ('CLAUDE','GEMINI'):
        w=QComboBox();w.setObjectName('cp07Model'+p);models[p]=w;form.addRow(p.title()+' model',w)
    status=QLabel();status.setWordWrap(True);form.addRow('API Pool',status)
    intelligence=QCheckBox('Smart Intelligence · thử nghiệm (Series Memory + Muse Pool)')
    intelligence.setObjectName('cp07SmartIntelligence')
    intelligence.setChecked(bool(previous and previous.get('studio_intelligence',False)))
    intelligence.setEnabled(previous is None)
    form.addRow('Sản xuất',intelligence)
    native_output=QCheckBox('Muse Native JSON · tự tải file kịch bản (A3B thử nghiệm)')
    native_output.setObjectName('cp07NativeScreenplay')
    native_output.setChecked(bool(previous and previous.get('native_output_version')))
    native_output.setEnabled(previous is None)
    native_output.setToolTip('Chỉ áp dụng các tác vụ kịch bản qua Muse; khóa theo dự án, không tự đổi sang Chat.')
    form.addRow('Kết quả Muse',native_output)
    creative=QCheckBox('Creative Markdown → JSON · A3C3B thử nghiệm')
    creative.setObjectName('cp07CreativeMarkdown')
    creative.setChecked(bool(previous and previous.get('creative_output_version')))
    creative.setEnabled(previous is None)
    creative.setToolTip('Chỉ dự án mới, MUSE ONLY + PRO/CINEMA MAX + Native JSON. Khóa theo dự án. Không dùng lại yêu cầu bị từ chối.')
    form.addRow('Biên kịch',creative)
    # Fresh owner only. Existing owners are immutable and never reselect a ZIP.
    recipe=QComboBox();recipe.setObjectName('cp07UfsRecipe')
    recipe.addItem('Giữ quy trình hiện tại',None)
    for label,key in [('Hoạt hình 3D Mỹ','HH3D_US'),('Lật mặt Việt Nam','LATMAT_VN'),('Phim bộ Việt Nam','PHIMBO_VN'),('Phim tổng hợp','GENERAL_FILM')]:recipe.addItem(label,key)
    bundle=QLineEdit();bundle.setObjectName('cp07UfsBundle');bundle.setReadOnly(True)
    browse=QPushButton('Chọn ZIP Skill đã duyệt');choice=QComboBox();choice.setObjectName('cp07UfsChoice')
    state={'raw':None,'library':None}
    def refresh_recipe():
        from .film_skill_recipe import catalog_choice
        key=recipe.currentData();choice.clear()
        if key and state['library'] is not None:
            result=catalog_choice(key,state['library'],{})
            if result['state']=='NOT_APPLICABLE':choice.addItem('Không cần công thức',None)
            else:
                choice.addItem('AI tự chọn theo ý tưởng','AUTO')
                for row in result['choices']:choice.addItem(row['id']+' — '+row['label'],row['id'])
        browse.setEnabled(previous is None and key is not None)
        choice.setEnabled(previous is None and key is not None and state['raw'] is not None)
        if key and previous is None:intelligence.setChecked(True)
    def pick_bundle():
        from .film_skill_recipe import read_pinned_bundle,audit_bundle
        path,_=QFileDialog.getOpenFileName(dlg,'Chọn UNIFIED FILM SKILL PRO','','ZIP (*.zip)')
        if not path:return
        try:
            raw=read_pinned_bundle(path);data=audit_bundle(raw)
        except (OSError,ValueError,KeyError,TypeError) as ex:
            state.update(raw=None,library=None);bundle.clear();refresh_recipe()
            bundle.setPlaceholderText('ZIP không hợp lệ: '+str(ex)[:120]);return
        state.update(raw=raw,library=data['library_data']);bundle.setText(path);refresh_recipe()
    form.addRow('Skill (dự án mới)',recipe);form.addRow('ZIP đã duyệt',bundle);form.addRow('',browse);form.addRow('Công thức Skill',choice)
    recipe.currentIndexChanged.connect(lambda _:refresh_recipe());browse.clicked.connect(pick_bundle)
    if previous:
        plan=previous.get('ufs_recipe_plan')
        recipe.blockSignals(True)
        if plan:recipe.setCurrentIndex(recipe.findData(plan['recipe_id']));bundle.setText('Đã khóa theo dự án')
        recipe.blockSignals(False);recipe.setEnabled(False)
    if first is not None:
        recipe.setCurrentIndex(recipe.findData(first['recipe_id']))
        state.update(raw=first['recipe_bundle'],library=None)
        bundle.setText('Đã chọn tại Tạo dự án; khóa theo dự án')
        recipe.setEnabled(False);browse.setEnabled(False);choice.setEnabled(False)
        choice.clear();choice.addItem(str(first['recipe_inputs']),None)
        intelligence.setChecked(True);intelligence.setEnabled(False)
    else:refresh_recipe()
    keys={};base=None;output=None
    if legacy:
        for p in sorted(legacy):
            w=QLineEdit();w.setEchoMode(QLineEdit.Password);keys[p]=w;form.addRow(p.title()+' API key (FIX02)',w)
        if 'CLAUDE' in legacy:
            base=QLineEdit('https://api.anthropic.com');form.addRow('Claude HTTPS base',base)
        output=QSpinBox();output.setRange(1024,131072);output.setValue(32768);form.addRow('Token đầu ra (FIX02)',output)
    def chosen_providers():
        return production_allowlist(mode.currentText(),[x.strip().upper() for x in selected.text().split(',')] if mode.currentText()=='AUTO SMART PRO' else None)
    def refresh_models(allowed):
        direct=allowed&DIRECT
        blocked=policy_blocked_direct(allowed,previous)
        if direct and blocked==direct:
            for p,w in models.items():
                w.clear();w.setEnabled(False)
                if p in blocked:w.addItem(credit.placeholder_reason(p),'NOT_CONFIGURED')
            status.setText('API đang khóa theo chính sách credit; giữ nguyên chế độ AI và dùng các AI khác được phép.')
            return
        if legacy:
            status.setText('Giữ kết nối FIX02 đã khóa; không tự chuyển sang Pool.')
            for p,w in models.items():
                w.clear();w.setEnabled(False)
                if p in legacy:
                    m=previous['connections'][p]['model_id'];w.addItem(m,m)
            return
        for p,w in models.items():
            w.setEnabled(p in direct and previous is None)
            if p not in direct:w.clear()
        if not direct:
            status.setText('Không cần API Vault cho chế độ này.');return
        try:
            from .cp07_pool_config import PoolConfiguration
            service=PoolConfiguration(home);pool=service.open()
            rows=pool.config['connections']
            for p in sorted(direct):
                w=models[p];prior=w.currentData();w.clear()
                available=sorted({x['model_id'] for x in rows.values() if x['provider']==p and x['enabled']})
                if previous:
                    m=previous['connections'][p]['model_id']
                    w.addItem(m if m in available else m+' — chưa cấu hình',m)
                else:
                    w.addItem('Chọn model đã lưu',None)
                    for m in available:w.addItem(m,m)
                    index=w.findData(prior)
                    if index>0:w.setCurrentIndex(index)
                    elif len(available)==1:w.setCurrentIndex(1)
            status.setText('Đọc cấu hình Pool thành công. '+credit.status_text())
        except Exception:
            for p in direct:
                w=models[p];w.clear()
                if previous:
                    m=previous['connections'][p]['model_id'];w.addItem(m+' — cần đồng bộ Pool',m)
            status.setText('API Pool chưa cấu hình hoặc chưa đồng bộ. Vào Cài đặt API trước khi chạy.')
    def defaults():
        selected.setEnabled(previous is None and mode.currentText()=='AUTO SMART PRO')
        try:allowed=chosen_providers()
        except ValueError:
            status.setText('Danh sách AI AUTO không hợp lệ.');return
        if previous is None:priority.setText(','.join(x for x in ('GPT','CLAUDE','GEMINI','MUSE') if x in allowed))
        refresh_models(allowed)
    if previous:
        p=previous['policy'];mode.setCurrentText(p['mode']);level.setCurrentText(p['creativity'])
        selected.setText(','.join(p['enabled_providers']));priority.setText(','.join(p['priority']))
        for w in (mode,level,selected,priority):w.setEnabled(False)
    mode.currentTextChanged.connect(lambda _:defaults())
    selected.editingFinished.connect(defaults)
    defaults()
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject);v.addWidget(buttons)
    if dlg.exec()!=QDialog.Accepted:return
    recipe_options=first or {}
    if first is None and previous is None and recipe.currentData() is not None:
        key=recipe.currentData()
        if state['raw'] is None:raise RouteError('UFS_RECIPE_BUNDLE_REQUIRED')
        field={'HH3D_US':'cong_thuc','LATMAT_VN':'motif','PHIMBO_VN':'drama_engine'}.get(key)
        if field and choice.currentData() is None:raise RouteError('UFS_RECIPE_EXPLICIT_CHOICE_REQUIRED')
        if not intelligence.isChecked():raise RouteError('UFS_RECIPE_REQUIRES_STUDIO_INTELLIGENCE')
        recipe_options={'recipe_bundle':state['raw'],'recipe_id':key,'recipe_inputs':{field:choice.currentData()} if field else {}}
    from .cp07_ufs_auto import requested,enabled
    auto_az=bool(recipe_options and requested(recipe_options.get('recipe_inputs')))
    from .cp07_ufs_batch import read_member
    batch=read_member(st.store,pid) if auto_az else None;batch_attempts=None
    if batch is not None:
        manifest,member=batch
        if member['index']!=1:raise RouteError('UFS_BATCH_START_FIRST_REQUIRED')
        batch_attempts=st.r8.quality_attempts.value()
        if not st.confirm('AUTO A–Z toàn bộ lô '+str(len(manifest['members']))+' bộ / '+str(manifest['total_episodes'])+' tập. Dùng đúng AI/model và giới hạn hiện có; tối đa '+str(batch_attempts)+' lần mỗi tài nguyên, ngân sách lượt gửi theo công thức hiện có của từng dự án. Ghi chú riêng của bộ đầu không chuyển sang bộ sau. Chỉ chuyển bộ khi đủ đầu ra đã xác minh. Không tự đăng hoặc mua thêm credit. Đồng ý chạy cả lô?'):return
    elif auto_az and not st.confirm('Cho phép AUTO A–Z cho đúng dự án này: AI biên kịch, kiểm định, nhập, Muse tạo và kiểm tra Master/ảnh/video, dựng phim và chuẩn bị bộ xuất bản. Tool giữ giới hạn tài nguyên và các cổng kỹ thuật, không tự đăng phim. Có thể tạm dừng. Bạn đồng ý?'):return
    providers=chosen_providers()
    policy=normalize(mode.currentText(),enabled_providers=sorted(providers),priority=[x.strip().upper() for x in priority.text().split(',')],creativity=level.currentText())
    chosen_models={p:models[p].currentData() for p in providers&DIRECT}
    values=None
    if legacy:
        values={p:w.text() for p,w in keys.items()};values.update(output=output.value(),base=base.text().strip() if base is not None else None)
        for w in keys.values():w.clear()
    runtime=assemble_runtime(panel,home,pid,policy,chosen_models,previous=previous,legacy_values=values,studio_intelligence=intelligence.isChecked(),native_screenplay=native_output.isChecked(),creative_markdown=creative.isChecked())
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
        try:return execute(local,pid,runtime,notify,resume=resume,note=note,auto_fact_repair=panel_auto_repair,batch_attempts=batch_attempts,**(dict(recipe_options,auto_az=True) if auto_az else recipe_options))
        finally:local.close()
    panel_auto_repair=panel.auto_repair.isChecked()
    def done(rec):
        panel.active=None;panel.auto=None
        panel.status.setText('CP07 · '+rec['state']+' — '+('Nhập ZIP đã nhận để kiểm định.' if rec['state']=='DRAFT_READY' else 'Giữ checkpoint.'))
        panel.last_error.setText(rec.get('validation_error',''))
        if (auto_az or (previous and enabled(previous))) and st.r8.auto_state(pid).get('phase')=='ufs_authoring':
            st.r8.set_auto(pid,'ufs_import' if rec.get('state')=='DRAFT_READY' else 'hold')
            if rec.get('state')=='DRAFT_READY':panel.status.setText('AUTO A–Z · Đã nhận kịch bản; chờ kiểm định và nhập tự động.')
    if auto_az or (previous and enabled(previous)):st.r8.set_auto(pid,'ufs_authoring')
    panel.run(pid,'CP07 · Multi-AI screenplay',work,done)
