#!/bin/bash
# 像用户那样打开打包好的苹果电脑版，点几下、按几个键，每一步截一张图
app="$1"
mkdir -p check
log="$HOME/Library/Application Support/ChoirSinger/speed.txt"
command -v cliclick > /dev/null || brew install -q cliclick
shot() { sleep "${2:-2}"; screencapture -x "check/$1.png"; }
place() { osascript -e "tell application \"System Events\" to tell process \"ChoirSinger\" to get {position, size} of window 1"; }

open -a "$PWD/$app" examples/evening-wind.musicxml
shot opened 25
pgrep -x ChoirSinger > /dev/null || { echo "软件没有打开"; exit 1; }
osascript -e 'tell application "System Events" to tell process "ChoirSinger" to set frontmost to true'
IFS=', ' read -r x y w h <<< "$(place)"
echo "::notice::window $x $y $w $h"
cliclick "c:$((x + 30)),$((y + 45))"         # 第一个菜单
shot menu
cliclick kp:esc
cliclick "c:$((x + w / 3)),$((y + h / 2))"
shot clicked
cliclick kd:cmd t:p ku:cmd                    # ⌘P：导出 PDF
shot pdf 4
cliclick "c:$((x + 556)),$((y + 326))"       # “取消”
sleep 2
open -a "$PWD/$app" examples/wanfeng-zh.musicxml       # 已经开着：多一个标签
shot second 6
osascript -e 'tell application "System Events" to tell process "ChoirSinger" to get name of every window'
cat "$log" | tee check/speed.txt
ps -axo rss,comm | grep ChoirSinger
grep -q "score drawn" "$log" && ! grep -q "failed" "$log" || { echo "五线谱没有画出来"; exit 1; }
osascript -e 'quit app "ChoirSinger"'
sleep 4
shot quit 1
pgrep -x ChoirSinger > /dev/null && echo "::warning::退出后还在运行" || echo "::notice::退出正常"
exit 0
