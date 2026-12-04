# 原生輸入的核驗樣本

此目錄保存 Z3 位元向量 SAT／UNSAT 及 CP-SAT 整數最優值 1 的原輸入、確定性 CNF 編碼和 Lean 證據。先按 repo README 構建 `build/replay`。CP-SAT 的輸入以十六進制保存，其解碼 bytes 雜湊會在重播時重新核對。

```bash
root=experiments/results/2026-12-04/typed-evidence
python -m mlcs verify --backend z3 --input "$root/bv-sat/source.smt2" --evidence "$root/bv-sat"
python -m mlcs verify --backend z3 --input "$root/bv-unsat/source.smt2" --evidence "$root/bv-unsat"
cp_input=$(mktemp --suffix=.pb)
python -c 'from pathlib import Path; import sys; Path(sys.argv[2]).write_bytes(bytes.fromhex(Path(sys.argv[1]).read_text()))' \
  "$root/cp/source.pb.hex" "$cp_input"
python -m mlcs verify --backend cpsat --input "$cp_input" --evidence "$root/cp"
rm "$cp_input"
```

CP-SAT 最小化 `2*x+y`。witness 取 `x=-2`、`y=5`，同時符合受 guard 啟用的 `x+y>=3`。另一份 Lean 反證排除所有 `2*x+y<=0` 的可行解。

Python 轉譯器是型別證據的信任邊界。重播從原輸入再產生相同 CNF，獨立核對 SAT witness 的原約束，並由 Lean 核對 CNF witness 和反證。
