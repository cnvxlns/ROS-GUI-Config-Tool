#!/usr/bin/env python3
"""리포의 config/ 템플릿으로 Config App 의 설정 루트를 만든다.

config/ 는 템플릿이다. Config App 은 설정 루트의 parameter file 을 고쳐 쓰고
params/ 에 git 이력을 쌓으므로, 리포 안의 config/ 를 그대로 쓰면 추적 중인 파일이
바뀌고 중첩 저장소가 생긴다. 그래서 저장소 밖에 복사본을 만들어 쓴다.

    python3 tools/init_config_root.py ~/ros_config            # 개발 호스트
    python3 tools/init_config_root.py --empty <경로>         # 등록된 센서 없이 (run_node.sh)
    sudo python3 tools/init_config_root.py /opt/ros_config    # 배포

이미 내용이 있는 경로는 거부한다. 그 안의 적용 이력을 덮지 않기 위해서다.
실차 연동(run_config_app.sh)은 tools/live_config.py 가 따로 설정 루트를 만든다.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "config"
sys.path.insert(0, str(REPO / "src" / "ros_config"))

from ros_config.gitparams import enclosing_worktree  # noqa: E402

#: 설정 루트에 필요한 것만 복사한다. overlays/ 는 스키마 생성 입력이고
#: live_env.sh 는 실행 스크립트가 읽는 셸 파일이라 설정 루트에 둘 이유가 없다.
RUNTIME_ENTRIES = ("services.yaml", "params", "schemas", "rules")


#: 등록된 노드가 없으면 저장할 parameter file 도 없어 모든 노드가 조회 전용이 된다.
EMPTY_SERVICES = """\
# 아직 등록한 센서가 없다. 발견한 노드는 모두 조회 전용이다.
# 센서 값을 웹에서 바꾸려면 화면의 등록 절차에 나오는 조각을 여기에 넣는다.
subsystems: {}
"""


def create_config_root(dest: Path, template: Path = TEMPLATE, *, empty: bool = False) -> Path:
    """template 의 설정을 dest 로 복사하고 params/ 를 git 저장소로 만든다.

    empty 면 스키마와 규칙만 복사한다. 템플릿에 적힌 센서가 없는 차량에서 쓴다.
    """
    dest = dest.expanduser().resolve()
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"{dest} 에 이미 내용이 있다. 적용 이력을 덮지 않도록 빈 경로만 받는다.")
    worktree = enclosing_worktree(dest)
    if worktree is not None:
        raise ValueError(f"{dest} 가 git 저장소 {worktree} 안에 있다. 저장소 밖 경로를 지정하라.")

    dest.mkdir(parents=True, exist_ok=True)
    for name in ("schemas", "rules") if empty else RUNTIME_ENTRIES:
        source = template / name
        if source.is_dir():
            shutil.copytree(source, dest / name, ignore=shutil.ignore_patterns(".git"))
        elif source.is_file():
            shutil.copy2(source, dest / name)
    if empty:
        (dest / "services.yaml").write_text(EMPTY_SERVICES, encoding="utf-8")

    params = dest / "params"
    params.mkdir(exist_ok=True)
    git = ["git", "-C", str(params), "-c", "user.name=rosconfig", "-c", "user.email=rosconfig@localhost"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "--all"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "initial: 기준 설정"], check=True)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dest", type=Path, help="만들 설정 루트 (저장소 밖의 빈 경로)")
    parser.add_argument("--template", type=Path, default=TEMPLATE, help="복사할 템플릿 (기본: 리포의 config/)")
    parser.add_argument("--empty", action="store_true", help="센서를 등록하지 않는다 (모든 노드가 조회 전용)")
    args = parser.parse_args()
    try:
        root = create_config_root(args.dest, args.template, empty=args.empty)
    except (FileExistsError, ValueError) as error:
        raise SystemExit(str(error)) from None
    print(f"설정 루트를 만들었다: {root}")
    print(f"실행할 때 ROS_CONFIG_ROOT={root} 로 지정한다.")


if __name__ == "__main__":
    main()
