import pytest
from app.cp07_supplemental_draft import review_metadata
from app.cp07_unified_router import RouteError

PID='MOV_6AAF233DD8'
MARK='HF16_NATIVE_'+'a'*32
JOB='b'*64
RAW=('# Screenplay\n- Project: `'+PID+'`, title "Film"\n- Request reference: `'+MARK+'`\n').encode()

def test_evidence_only():
    m=review_metadata(PID,JOB,{'marker':MARK},RAW)
    assert m['status']=='REVIEW_ONLY_NOT_APPROVED'
    assert not m['provider_source_verified']
    assert not m['may_resume_original_job']
    assert m['original_job_state']=='REFUSED'

@pytest.mark.parametrize('raw',[b'',RAW.replace(PID.encode(),b'MOV_OTHER'),RAW.replace(MARK.encode(),b'wrong'),RAW+b'\x00'])
def test_bad_document(raw):
    with pytest.raises(RouteError):
        review_metadata(PID,JOB,{'marker':MARK},raw)
