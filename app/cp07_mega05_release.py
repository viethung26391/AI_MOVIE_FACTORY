"""Install only the pinned MEGA05 FIX01 Gateway delta with the MEGA01 release gate."""
import argparse,subprocess,sys
from pathlib import Path
from . import cp07_mega01_release as gate,gpt_gateway_link as link
OLD='9a278404214361060e98c3b77c601ed8587a0436'
NEW='92ebcfa6751beefb3345caa3c33ea47f24861718'
OLD_BLOBS=dict(gate.BLOBS)
NEW_BLOBS={'hf16_native_artifacts.py':'a728e4a1bcd57de1bec6d94ce1b391f357b67807',
           'hf16_text_jobs.py':'d3a96fea2cd466945b9bf1e6cd2e717cb4167ce4'}
def configure(repo):
    old_caps=gate.enhanced
    for name,sha in OLD_BLOBS.items():
        gate.require(subprocess.check_output(['git','rev-parse',OLD+':'+name],cwd=repo,text=True).strip()==sha,'GATEWAY_OLD_TREE')
        raw=subprocess.check_output(['git','cat-file','blob',sha],cwd=repo)
        gate.require(gate.git_blob(raw)==sha,'GATEWAY_OLD_BLOB')
        gate.BASELINE[name]=link.sha(raw)
    gate.GATEWAY_COMMIT=NEW
    gate.BLOBS=dict(NEW_BLOBS)
    gate.enhanced=lambda c:old_caps(c) and c.get('inline_json_receipt_v1') is True
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',required=True,type=Path);p.add_argument('--gateway-home',required=True,type=Path)
    p.add_argument('--report-root',required=True,type=Path);p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    configure(a.repo)
    args=['--repo',str(a.repo),'--gateway-home',str(a.gateway_home),'--report-root',str(a.report_root)]
    if a.apply:args.append('--apply')
    return gate.main(args)
if __name__=='__main__':raise SystemExit(main())
