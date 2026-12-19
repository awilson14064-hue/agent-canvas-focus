# The director stays an ordinary Bash terminal with its normal user profile.
[[ -f ~/.bashrc ]] && source ~/.bashrc
[[ -t 1 && ${TERM:-} == xterm-kitty ]] && printf '\033[=0u'
printf '\033[1;38;2;138;236;226mAGENT CANVAS\033[0m  /  veRn    ·    director\n'
printf '\033[38;2;168;187;212mCtrl+Shift+G  theme    N  views    O  settings    S  studio\033[0m\n'
printf '\033[38;2;131;157;192m%s\033[0m\n\n' "${CANVAS_NOTE:-Local shell}"
PS1='\[\e[38;2;138;236;226m\]director\[\e[38;2;136;156;183m\] · \w\[\e[0m\] $ '
