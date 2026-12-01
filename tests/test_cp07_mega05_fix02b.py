from pathlib import Path
import pytest
from app.cp07_mega05_fix02b import configured_root,locked_gpt_selection
from app.cp07_unified_router import digest,RouteError
from app.gpt_gateway_link import EFFORTS

def test_shared_install_root_is_explicit_and_absolute(tmp_path):
    default=tmp_path/'test-home'
    shared=tmp_path/'shared'
    assert configured_root('ROOT',default,environ={})==default
    assert configured_root('ROOT',default,environ={'ROOT':str(shared)})==shared.resolve()
    with pytest.raises(ValueError,match='ABSOLUTE_REQUIRED'):
        configured_root('ROOT',default,environ={'ROOT':'relative'})
    assert not shared.exists()

def owner(account='A',model='gpt-6.2-astra',effort='high'):
    return {'connections':{'GPT':{'model_id':model,'connection_id':'GPT_'+digest({'account':account,'model':model,'effort':effort})[:32]}}}

def accounts():
    return [{'id':'B','connected':True,'models':[['gpt-6.2-astra','Astra']]},
            {'id':'A','connected':True,'models':[['gpt-6.1-terra','Terra'],['gpt-6.2-astra','Astra']]}]

def test_restore_exact_saved_account_model_and_effort():
    assert locked_gpt_selection(owner(),accounts(),EFFORTS)==('A','gpt-6.2-astra','high')
    assert locked_gpt_selection(owner(effort='medium'),accounts(),EFFORTS)==('A','gpt-6.2-astra','medium')

@pytest.mark.parametrize('condition',['wrong_account','missing_model','logged_out','ambiguous'])
def test_no_fallback(condition):
    rows=accounts()
    if condition=='wrong_account':rows=rows[:1]
    elif condition=='missing_model':rows[1]['models']=rows[1]['models'][:1]
    elif condition=='logged_out':rows[1]['connected']=False
    else:rows.append(rows[1].copy())
    with pytest.raises(RouteError,match='CP07_LOCKED_GPT_UNAVAILABLE'):
        locked_gpt_selection(owner(),rows,EFFORTS)
