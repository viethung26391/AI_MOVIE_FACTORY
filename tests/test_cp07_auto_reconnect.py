import pytest
from app.cp07_auto_reconnect import transient
@pytest.mark.parametrize('error',['NO_READY_PROVIDER_PRE_SEND','MUSE_RECOVERY_PENDING_OR_UNVERIFIED_NO_RESEND','Không kết nối được Muse2API cục bộ: 127.0.0.1 [WinError 10061]'])
def test_gateway_resume_safe_error(error):assert transient(error)
@pytest.mark.parametrize('error',['TASK_ID_PAYLOAD_MISMATCH','MUSE_REFUSED','Cinema draft scene invalid','Connection refused 8.8.8.8','UNKNOWN','SCREENPLAY_STAGE_UNRESOLVED_NO_RESEND'])
def test_no_auto_resume_on_integrity_or_refusal(error):assert not transient(error)
