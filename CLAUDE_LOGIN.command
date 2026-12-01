#!/bin/zsh
/Users/morgan/.local/bin/claude auth login
status=$?
echo
echo "Claude login finished (exit $status). You may close this window after confirming success."
read -k 1 '?Press any key to close...'
exit $status
