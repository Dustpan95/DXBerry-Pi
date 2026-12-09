#!/bin/bash
# Build the broadcast codec without radio, audio, network or cryptography backends.
set -eu
src=$(realpath "${1:?pinned Mercury checkout}")
out=$(realpath -m "${2:?asset directory}")
[[ $(git -C "$src" rev-parse HEAD) == 2433fa0d2141af4671b5b0d0391566667720c1c5 ]]
mkdir -p "$out"
cd "$src"
b=datalink_broadcast
cc -O2 -fPIC -shared -Wl,-z,relro,-z,now,-z,defs -I"$b" -I"$b/raptorq/include" -I"$b/raptorq/deps" \
  "$b/bcast_file.c" "$b/bcast_aead.c" "$b"/raptorq/lib/*.c "$b"/raptorq/deps/obl/*.c \
  -lm -o "$out/mercury-broadcast.so"
git archive --format=tar.gz --prefix=mercury/ -o "$out/mercury-broadcast-source.tar.gz" HEAD -- datalink_broadcast LICENSE
