# Short README demo. Regenerate with `make demo` (needs vhs, ttyd and ffmpeg); CI does it on release.
Output assets/demo.gif
Output assets/demo.mp4

Require uv

Set Shell "bash"
Set FontSize 18
Set Width 1200
Set Height 760
Set Padding 24
# Greyscale palette so the recording matches the black and white site: colours become lightness.
Set Theme { "name": "Ink", "black": "#0a0a0a", "red": "#ffffff", "green": "#f5f5f5", "yellow": "#e0e0e0", "blue": "#d6d6d6", "magenta": "#e0e0e0", "cyan": "#d6d6d6", "white": "#f5f5f5", "brightBlack": "#9a9a9a", "brightRed": "#ffffff", "brightGreen": "#ffffff", "brightYellow": "#eeeeee", "brightBlue": "#e0e0e0", "brightMagenta": "#eeeeee", "brightCyan": "#e0e0e0", "brightWhite": "#ffffff", "background": "#0a0a0a", "foreground": "#f5f5f5", "selection": "#2e2e2e", "cursor": "#f5f5f5" }
Set TypingSpeed 35ms

Hide
Type "unset UV_NATIVE_TLS; export PS1='$ ' CALLER_TRANSPORT=loopback && clear" Enter
Show

Type "sed -n '9,20p' scenarios/order_status.call.yaml" Sleep 300ms Enter
Sleep 4s
Type "uv run caller run scenarios --report out/report.html" Sleep 300ms Enter
Sleep 7s
Type "uv run pytest scenarios -q" Sleep 300ms Enter
Sleep 5s
