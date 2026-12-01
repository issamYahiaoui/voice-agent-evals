# Short README demo. Regenerate with `make demo` (needs vhs, ttyd and ffmpeg); CI does it on release.
Output assets/demo.gif
Output assets/demo.mp4

Require uv

Set Shell "bash"
Set FontSize 18
Set Width 1200
Set Height 760
Set Padding 24
Set Theme "GitHub Dark"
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
