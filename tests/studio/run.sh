#!/bin/sh
# Tests for the logic of the studio that needs no browser. They run with Node.js, which also
# checks the syntax of all scripts, or on a Mac without it with the JavaScript of the system.
cd "$(dirname "$0")" || exit 1
jsc=/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc
status=0
if command -v node > /dev/null; then
  run=node
  for script in $(find ../../src/cortege/web -name '*.js'); do
    # From a file name, --check would not find the errors in a module.
    node --input-type=module --check - < "$script" || { echo "FAIL $script"; status=1; }
  done
else
  run="$jsc -m"
fi
for test in *.test.js; do
  if $run "./$test"; then echo "ok   $test"; else echo "FAIL $test"; status=1; fi
done
exit $status
