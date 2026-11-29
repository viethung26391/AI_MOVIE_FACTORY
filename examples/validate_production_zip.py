"""Read-only secure validator: python examples/validate_production_zip.py PACKAGE.zip"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.production import inspect_production_zip
if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('Usage: validate_production_zip.py PRODUCTION_PACKAGE.zip')
    manifest,plan=inspect_production_zip(Path(sys.argv[1]))
    from app.package_guard import validate_episodes,check_duration
    validate_episodes(plan);check_duration(plan)
    print('VALID STATIC PACKAGE schema '+manifest['schema_version']+'; request/DB/dialogue policy checks require Studio:')
    print('Project:',plan['project_id'],'Request:',plan['request_id'])
    for field in ('characters','environments','scenes','shots','assets'):
        print(field,len(plan[field]))
