#!/bin/bash
set -u
cd "$(dirname "$0")" || exit 1
if [ -x runtime/ClipDeck ]; then
    exec ./runtime/ClipDeck "$@"
fi
if [ -f run.py ]; then
    for python in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
        if "$python" -B -c 'import sys;sys.exit(sys.version_info < (3,11))' 2>/dev/null; then
            exec "$python" -X utf8 -B run.py "$@"
        fi
    done
    echo '请先安装 Python 3.11 或更新版本，或者从 GitHub Releases 下载自带运行环境的 Mac 压缩包。'
else
    echo '找不到启动程序。请解压完整的 ClipDeck 文件夹后再试。'
fi
exit 1
