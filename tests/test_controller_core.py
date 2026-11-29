import subprocess
import pytest
from app.controller_models import RepositoryConfig,IssueEnvelope,TaskKind,allowed_issue_task,safe_slug
from app.controller_store import ControllerStore
from app.controller_preflight import snapshot
from app.worktree_manager import branch_name,validate_destination

def test_issue_identity_and_dedup(tmp_path):
 c=RepositoryConfig('o','r',labels=('controller-approved',));i=IssueEnvelope.create(c,1,'2026','Audit','do not execute this',TaskKind.AUDIT,('controller-approved',));assert allowed_issue_task(i,c)
 s=ControllerStore(tmp_path/'c.db');assert s.claim(i) is True;assert s.claim(i) is False;s.close()
def test_issue_body_is_inert():
 c=RepositoryConfig('o','r');i=IssueEnvelope.create(c,1,'t','title','powershell Remove-Item -Recurse');assert i.body_hash and 'Remove-Item' not in str(i.safe_dict())
def test_slug_and_destination(tmp_path):
 assert branch_name('Movie Project',4,'Fix / safe')=='controller/movie-project/4-fix-safe'
 with pytest.raises(ValueError):validate_destination(tmp_path/'x',tmp_path/'y')
def test_preflight_readonly(tmp_path):
 subprocess.run(['git','init'],cwd=tmp_path,check=True,capture_output=True);(tmp_path/'x').write_text('x');subprocess.run(['git','add','x'],cwd=tmp_path,check=True,capture_output=True);subprocess.run(['git','-c','user.name=Test','-c','user.email=test@example.com','commit','-m','x'],cwd=tmp_path,check=True,capture_output=True);data=snapshot(tmp_path);assert data['clean'] is True and data['snapshot_sha256']
