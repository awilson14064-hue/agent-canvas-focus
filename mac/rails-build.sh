#!/bin/bash
set -eu
cd "$(dirname "$0")"
clang -O3 -fobjc-arc -Wno-deprecated-declarations -dynamiclib -framework Cocoa -framework QuartzCore -framework CoreVideo -framework Metal Rails.m -o Rails.dylib.tmp
mv Rails.dylib.tmp Rails.dylib
