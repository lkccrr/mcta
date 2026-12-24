#!/bin/bash
# cd: run the command following cd in the current directory or at depth N selected by mt.sh
#   用法：mt.sh cd 命令 [参数...]      在当前目录执行
#         mt.sh N cd 命令 [参数...]    在第 N 层每个子目录里执行一次
#   例：mt.sh cd pwd
#       mt.sh 1 cd cp CONTCAR POSCAR
#       mt.sh 2 cd bash -c 'echo "$PWD" > name.txt'  （管道/重定向等复杂命令用 bash -c）
if [ "$#" -eq 0 ]; then
  echo 'cd: 缺少要执行的命令' >&2
  echo '用法: mt.sh [N] cd 命令 [参数...]' >&2
  exit 2
fi
if [ "$1" = "-h" ] || [ "$1" = "--help" ]; then
  echo 'cd: run the command following cd in the current directory or at depth N'
  echo 'Usage: mt.sh cd COMMAND [args...]'
  echo '       mt.sh N cd COMMAND [args...]'
  echo 'Example: mt.sh cd pwd'
  exit 0
fi
"$@"
