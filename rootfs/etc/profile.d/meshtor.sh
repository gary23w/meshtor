export HISTFILE=/dev/null
export ALL_PROXY=socks5h://127.0.0.1:9150
export all_proxy="$ALL_PROXY"
export https_proxy=http://127.0.0.1:8118
export HTTPS_PROXY="$https_proxy"
export NO_PROXY=localhost,127.0.0.1,::1
export no_proxy="$NO_PROXY"
if [ -z "$DISPLAY" ] && [ "$(tty)" = /dev/tty1 ] && [ "$(id -u)" -ge 1000 ] &&
   id -nG | grep -qw meshdesk; then
 export XDG_SESSION_TYPE=x11
 exec startx /usr/local/bin/live-desktop -- :0 vt1 -nolisten tcp
fi
