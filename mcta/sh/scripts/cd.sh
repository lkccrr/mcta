#!/bin/bash
# cd：在当前目录或 mt.sh 指定的第 N 层目录执行 cd 后所跟的命令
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
"$@"
