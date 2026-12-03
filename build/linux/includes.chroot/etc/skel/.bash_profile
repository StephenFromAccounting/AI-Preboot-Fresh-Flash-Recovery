# Fresh Flash: on the first console, start the agent and show its interface full-screen.
[ -f ~/.bashrc ] && . ~/.bashrc

freshflash-ui() {
  local url
  url="$(cat /run/freshflash/url 2>/dev/null)"
  if [ -z "$url" ]; then echo "Agent not running. Start it with: sudo freshflash-start"; return 1; fi
  cage -d -- firefox-esr --kiosk "$url"
}

if [ "$(tty)" = "/dev/tty1" ] && [ -z "${FF_STARTED:-}" ]; then
  export FF_STARTED=1
  clear
  echo "AI Preboot Fresh Flash Recovery"
  echo "Everything comes from something."
  echo
  if sudo /usr/local/bin/freshflash-start; then
    freshflash-ui || true
  fi
  echo
  echo "Interface closed.  freshflash-ui = reopen it   |   sudo freshflash-start --console = text mode"
  echo "Other consoles: Ctrl+Alt+F2..F6"
fi
