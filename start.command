#!/bin/bash
# 双击：选择一个已有的检索表工程文件夹并打开界面。
# 也可以直接把文件夹拖到这个脚本上。
cd "$(dirname "$0")" || exit 1

PROJ="$1"
if [ -z "$PROJ" ]; then
  HERE="$(pwd)"
  PROJ=$(/usr/bin/osascript -e "POSIX path of (choose folder with prompt \"打开哪个检索表工程？\" default location (POSIX file \"$HERE\"))") || exit 0
fi

if [ ! -f "$PROJ/project.json" ]; then
  echo "这个文件夹里没有 project.json：$PROJ"
  echo "要新建工程，请双击「new-project.command」。"
  read -r -p "按回车退出"
  exit 1
fi

exec python3 run.py ui "$PROJ"
