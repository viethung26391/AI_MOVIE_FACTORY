from pathlib import Path
import pytest
from gateway_core import workflow,request_prompt,ProbeError,read_zip,parse
from test_gateway_hf10 import req,package
ROOT=Path(__file__).parent

@pytest.mark.parametrize("version", (82,83))
def test_research_gate_and_legacy(version):
    raw,m,t=req();wf=workflow((ROOT/f'workflow_v{version}.zip').read_bytes())
    with pytest.raises(ProbeError,match='RESEARCH_PACK_REQUIRED'):request_prompt(raw,wf)
    request_prompt(raw,workflow((ROOT/'workflow_v81.zip').read_bytes()))
    f=read_zip(raw);f.pop('manifest.json');f['context/research_evidence.json']={'schema':'HF16_RESEARCH_V1','project_id':'P1','request_id':'R1','base_revision':2,'status':'NOT_REQUIRED','plan':{'required':False},'facts':[],'sources':[]}
    new=package(m,f);_,_,prompt=request_prompt(new,wf);assert 'RESEARCH_POLICY.md' in prompt and 'context/research_evidence.json' in prompt
    f['context/research_evidence.json']['project_id']='OTHER'
    with pytest.raises(ProbeError,match='RESEARCH_PACK_INVALID'):request_prompt(package(m,f),wf)
