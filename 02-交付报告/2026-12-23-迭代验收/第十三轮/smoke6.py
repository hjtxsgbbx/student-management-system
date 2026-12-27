from pathlib import Path
import sys,os,subprocess
sys.path.insert(0,'tools')
from local_test_server import test_server
from run_all_tests import test_environment
env=test_environment()
app=Path(sys.argv[1]).resolve()
with test_server(verification_fixture=True,jar=app,env=env) as base:
    client={**env,'SMS_BASE_URL':base,'SMS_ISOLATED_BASE_URL':base,'PYTHONIOENCODING':'utf-8'}
    r=subprocess.run([sys.executable, '-B','-X','utf8','tools/smoke_test.py'],env=client)
    sys.exit(r.returncode)
