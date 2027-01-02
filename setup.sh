#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if [ ! -d emela ]; then
  git clone git@github.com:TwoSquirrels/emela.git emela
  git -C emela remote add upstream https://github.com/emela-lang/emela.git
  git -C emela fetch upstream main
fi

if [ ! -d emela-2 ]; then
  git -C emela worktree add --detach ../emela-2 main
fi

if [ ! -d spec ]; then
  git clone https://github.com/emela-lang/spec.git spec
fi

if [ ! -d x ]; then
  git clone git@github.com:TwoSquirrels/emela-x.git x
  git -C x remote add upstream https://github.com/emela-lang/x.git
  git -C x fetch upstream main
fi

if [ ! -d x-2 ]; then
  git -C x worktree add --detach ../x-2 main
fi
