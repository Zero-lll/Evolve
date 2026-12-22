"""Offline after npm cache warmup. Never reuse a previous bundle or journal."""
from pathlib import Path
import argparse
import os
import re
import json
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ['apps/wechat', 'services/coach', 'services/speech', 'services/legacy-journal',
           'tools/wechat', 'tests/wechat', 'docs/showcase/memory_replay.py',
           'backend/app/evolve', 'backend/app/services/agent_intent.py', 'experiments/v4_2', 'experiments/v4_3']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path)
    parser.add_argument('--tts',type=Path)
    parser.add_argument('--asr',type=Path)
    parser.add_argument('--replay',type=Path)
    parser.add_argument('--voice-audit',action='store_true')
    parser.add_argument('--mp3',action='store_true')
    parser.add_argument('--layout', action='store_true', help='Render local WXML previews using Edge and Playwright')
    args = parser.parse_args()
    if args.layout and not args.out:
        parser.error('--layout requires --out')
    if bool(args.tts)!=bool(args.asr) or (args.replay and args.tts):
        parser.error('use --tts and --asr together, or --replay')
    speech = (['--tts',str(args.tts.resolve()),'--asr',str(args.asr.resolve())] if args.tts
              else ['--replay',str(args.replay.resolve())] if args.replay else [])
    if args.voice_audit and (not args.mp3 or not args.out):
        parser.error('--voice-audit requires --mp3 and --out')
    if args.mp3:
        if not args.tts:
            parser.error('--mp3 requires local --tts and --asr models')
        speech.append('--mp3')
    env = {k:v for k,v in os.environ.items() if not k.startswith(('EV_', 'EVOLVE_', 'PHONE_', 'DB_', 'MODEL_'))}
    env.update(TZ='Asia/Shanghai', PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', NO_COLOR='1')
    py = sys.executable
    npm = (['node', os.environ['NPM_CLI']] if os.getenv('NPM_CLI')
           else [shutil.which('npm.cmd' if os.name=='nt' else 'npm') or 'npm'])
    with tempfile.TemporaryDirectory(prefix='wechat-check-') as temp:
        work = Path(temp)
        for name in SOURCES:
            src, dst = ROOT/name, work/name
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src,dst,ignore=shutil.ignore_patterns('node_modules','__pycache__','.env*','results'))
            else:
                shutil.copyfile(src,dst)
        deps = work/'.venv/py4'
        deps.mkdir(parents=True)
        for name in ['package.json','package-lock.json']:
            shutil.copyfile(work/'services/coach'/name,deps/name)

        counts = {}

        def run(*cmd, suite=False, minimum=None):
            result = subprocess.run(cmd, cwd=work, env=env, text=True, encoding='utf8',
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(result.stdout, flush=True)
            result.check_returncode()
            if minimum:
                match = re.search(r'# tests (\d+)' if suite else r'Ran (\d+) tests',result.stdout)
                if not match or int(match[1]) < minimum:
                    raise SystemExit('Incomplete test suite')
                counts['node' if suite else cmd[1]] = int(match[1])
            if 'skipped=' in result.stdout or (suite and
                    ('# skipped 0' not in result.stdout or not re.search(r'# tests [1-9]',result.stdout))):
                raise SystemExit('Missing tests or skipped cases')

        run(*npm,'ci','--prefix',str(deps),'--ignore-scripts','--no-audit','--no-fund','--prefer-offline')
        run(py,'tools/wechat/package_coach.py')
        run(py,'-m','zipfile','-e','.venv/ev4/bundle.zip','.venv/verify41/evolve-v4')
        run('node','--test','--test-reporter=tap','tests/wechat/*.test.js',suite=True,minimum=48)
        for source in (work/'apps/wechat').glob('*.js'):
            run('node','--check',str(source))
        run(py,'tests/wechat/test_planning.py',minimum=23)
        run(py,'experiments/v4_2/test_metrics.py',minimum=4)
        run(py,'experiments/v4_2/outcomes.py')
        if args.mp3:
            codec = work/'services/speech/codec'
            run(*npm,'ci','--prefix',str(codec),'--ignore-scripts','--no-audit','--no-fund','--prefer-offline')
            shutil.copyfile(codec.parent/'audio.js',codec/'audio.js')
        run(py,'experiments/v4_2/speech.py','--out','scores',*speech)
        if args.voice_audit:
            run(py,'experiments/v4_3/voice_audit.py',str(args.tts.resolve()),str(args.asr.resolve()),'scores')
        run(py,'docs/showcase/memory_replay.py')
        run('node','experiments/v4_3/habits.cjs','scores/habits.json')
        run('node','experiments/v4_3/replay.cjs','scores/model.json')
        run('node','experiments/v4_2/plans.cjs','plans.json')
        if args.layout:
            run('node','experiments/v4_2/layout.cjs',str(args.out.resolve()/'layout'))
        if args.out:
            args.out.mkdir(parents=True,exist_ok=True)
            (args.out/'tests.json').write_text(json.dumps(dict(passed=counts,failed=0,skipped=0),
                                                         indent=2)+'\n','utf8')
            shutil.copytree(work/'scores',args.out,dirs_exist_ok=True)
            shutil.copyfile(work/'plans.json',args.out/'plans.json')


if __name__ == '__main__':
    main()
