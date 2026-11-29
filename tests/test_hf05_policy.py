from app.cinema_policy import validate_sheets,qc_decision,trim_window,ROLES
import pytest

def test_hf05_prompts():
    validate_sheets({'characters':[{'key':'C'}]},False)
    with pytest.raises(ValueError):validate_sheets({'characters':[{'key':'C'}]},True)
    validate_sheets({'characters':[{'key':'C','professional_master_prompts':{r:{'prompt':'bespoke'} for r in ROLES['character']}}]},True)

def test_hf05_qc_and_trim():
    assert qc_decision({'asr_uncertain':True},['TRANSCRIPT_DIFF'])=='REVIEW'
    assert qc_decision({},['SHORT_SPEECH_ESTIMATE'])=='REVIEW'
    assert qc_decision({},['TRANSCRIPT_DIFF'])=='CONTENT_FAIL'
    assert trim_window(10,[(1.2,8)],.8,8.5)==(.8,8.5)
    with pytest.raises(ValueError):trim_window(10,[(1.2,8)],1.2,8.5)
