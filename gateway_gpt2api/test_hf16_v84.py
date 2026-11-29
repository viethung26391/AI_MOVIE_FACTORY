import hashlib
from pathlib import Path
import pytest
from gateway_core import workflow,request_prompt,ProbeError,read_zip
from test_gateway_hf10 import req,package

def test_v84_rejects_link_only_and_tampered_capsule():
 raw,m,t=req();wf=workflow((Path(__file__).parent/'workflow_v84.zip').read_bytes());f=read_zip(raw);f.pop('manifest.json');f['context/research_evidence.json']={'schema':'HF16_RESEARCH_V1','project_id':'P1','request_id':'R1','base_revision':2,'status':'NOT_REQUIRED','plan':{'required':False},'facts':[],'sources':[]}
 with pytest.raises(ProbeError,match='SKILL_CAPSULE_REQUIRED'):request_prompt(package(m,f),wf)
 c={'schema':'HF16_SKILL_CAPSULE_V84','task':'SCREENPLAY','references':[{'id':x,'text':'actual craft instruction','text_sha256':hashlib.sha256(b'actual craft instruction').hexdigest()} for x in ('KIT_TASK_TEMPLATE','KIT_RULE_CARDS')]};f['context/hf16_skill_capsule.json']=c
 assert 'actual craft instruction' in request_prompt(package(m,f),wf)[2]
 c['references'][0]['text']='changed'
 with pytest.raises(ProbeError,match='SKILL_REFERENCE_INVALID'):request_prompt(package(m,f),wf)
