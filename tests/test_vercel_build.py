"""The Vercel site only gets the files its Dockerfile copies, so check that nothing it needs is left out."""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def copy_like_vercel(to):
    for line in (ROOT / "Dockerfile.vercel").read_text().splitlines():
        if not line.startswith("COPY "):
            continue
        *files, folder = line.split()[1:]
        for name in files:
            source, target = ROOT / name, to / folder
            if source.is_dir():
                shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy(source, target)


def test_the_plan_works_with_only_the_files_vercel_gets(tmp_path):
    copy_like_vercel(tmp_path)
    ask = {"device_id": "cpap_airsense11", "battery_id": "jackery_explorer_1000",
           "outage_low": 10, "outage_high": 40, "fips": "26031"}
    done = subprocess.run([sys.executable, "-m", "src.plan", "prompt"], cwd=tmp_path,
                          input=json.dumps(ask), capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["prompt"]


def test_both_models_load_with_only_the_files_vercel_gets(tmp_path):
    copy_like_vercel(tmp_path)
    code = "from src import live; print(len(live.MODEL_FILE.read_text()) > 0, len(live.CHECKIN_FILE.read_text()) > 0)"
    done = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
    assert done.stdout.split() == ["True", "True"], done.stderr


def test_every_file_the_server_imports_is_copied(tmp_path):
    copy_like_vercel(tmp_path)
    wanted = re.findall(r'from "\./([\w-]+\.js)"', (ROOT / "server.js").read_text())
    assert "python-helper.js" in wanted
    assert [f for f in wanted if not (tmp_path / f).exists()] == []


def test_the_python_helper_runs_with_only_the_files_vercel_gets(tmp_path):
    copy_like_vercel(tmp_path)
    ask = json.dumps({"module": "live", "command": "url", "input": '{"fips": "26031"}'})
    done = subprocess.run([sys.executable, "-m", "src.helper"], cwd=tmp_path, input=ask + "\n",
                          capture_output=True, text=True)
    assert json.loads(done.stdout)["url"], done.stderr
