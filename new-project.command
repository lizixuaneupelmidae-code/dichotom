#!/bin/bash
# 双击：新建一个空白工程并打开界面。
cd "$(dirname "$0")" || exit 1

HERE="$(pwd)"
PARENT=$(/usr/bin/osascript -e "POSIX path of (choose folder with prompt \"新工程放在哪个文件夹？\" default location (POSIX file \"$HERE\"))") || exit 0

NAME=$(/usr/bin/osascript -e 'text returned of (display dialog "新工程的文件夹名（也是默认标题，之后可在界面顶部改）" default answer "新检索表" buttons {"取消", "创建"} default button "创建" with title "新建检索表工程")') || exit 0
[ -z "$NAME" ] && exit 0

exec python3 run.py new "${PARENT}${NAME}" --title "$NAME" --open
