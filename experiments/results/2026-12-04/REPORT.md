# 首輪獨立重跑

[第二輪遮蔽奇偶式重跑與合計成本](GUARDED.md)

**最佳可重現端到端比率為 0.979×，未達 100,000×。** 最佳題是生成的 random-115。本地及 GitHub Actions 三個 seed 的中位數分別為 1.113× 及 0.979×。同一題以兩環境較低的中位數衡量。經典對照逐 seed 取原版 CaDiCaL 與 CaDiCaL 加無模型 GF(2) 消元中較快者。

| 實例 | 答案 | 本地 ML 相對經典 | Actions ML 相對經典 |
|---|---|---:|---:|
| tseitin-104 | UNSAT | 0.550× | 0.475× |
| tseitin-144 | SAT | 0.880× | 0.859× |
| mixed-120 | UNSAT | 0.663× | 0.490× |
| mixed-160 | SAT | 0.949× | 0.851× |
| random-115 | UNSAT | 1.113× | 0.979× |
| ramsey-5 | SAT | 0.843× | 0.876× |
| ramsey-6 | UNSAT | 0.985× | 0.858× |
| mols2 | UNSAT | 0.987× | 0.875× |
| mols3 | SAT | 0.965× | 0.907× |

Tseitin-104 和 mixed-120 六次原版 CaDiCaL 均達 6 秒預算。單獨對該求解器比較，兩環境共同支持的中位加速下界分別約為 10.13× 和 9.96×。經典消元更早完成 Lean 反證，表中的比率已計入這個對照。

## 資源和覆蓋

每個環境有 135 次冷啟動，涵蓋 9 題、3 個 seed 和 5 個模式。5 題是凍結後生成的新實例，4 題為 Ramsey 和 MOLS 小型公開回歸。訓練和新實例的 seed 與尺寸分開，部分生成機制相同。兩個環境的 135 個狀態完全一致。

| 模式 | 每環境已核對 | 本地 wall s | 本地 CPU core-s | Actions wall s | Actions CPU core-s |
|---|---:|---:|---:|---:|---:|
| 原版 CaDiCaL | 21/27 | 38.21 | 37.72 | 38.87 | 37.97 |
| 經典 GF(2) | 27/27 | 3.37 | 4.12 | 4.40 | 5.41 |
| 規則排序 | 27/27 | 3.98 | 7.91 | 6.42 | 13.58 |
| 凍結模型 | 27/27 | 4.08 | 8.26 | 6.44 | 13.54 |
| 模型加當題適應 | 27/27 | 4.10 | 8.16 | 6.38 | 13.46 |

每列加總同模式的實例及 seed。冷啟動包含載入、搜尋、引理生成與核對、輸家取消前的工作及證據落盤。逐題紀錄另列獨立重播時間、最大單一程序 RSS 和證據位元組。合計本地 66.18 CPU core-s、53.74 冷啟動秒，Actions 83.96 CPU core-s、62.51 冷啟動秒。兩組測量的 GPU 用量為零。

訓練涵蓋 40 個開發實例與 440 個提案，其中 304 個通過 Lean、200 個有配對效用標籤。資料生成 8.11 wall s，模型擬合 0.032 wall s，總計 28.64 CPU core-s。驗證集成本 MAE 為 5.25 ms，效用 MAE 10.89 ms。效用從同 seed 的起始匯入配對估計，與在線實際匯入時點有差異。這一輪尚未測得 CUDA 收益，提交時 Kaggle 帳戶的兩個 GPU batch 名額都在使用。[權重](../../../models/parity.json) · [訓練紀錄](training.json) · [Kaggle 重跑程式](../../kaggle_gpu.py)

## 證據和重跑

- [本地 135 筆逐題數據](local-cpu/per-instance.json) · [環境](local-cpu/environment.json) · [統計](local-cpu/summary.json)
- [Actions 135 筆逐題數據](actions-cpu/per-instance.json) · [環境](actions-cpu/environment.json) · [統計](actions-cpu/summary.json)
- [GitHub Actions 執行紀錄](https://github.com/davidlueng986-alt/ml-combinatorial-search/actions/runs/47273041467) · [129 份完整證據與軌跡封存](https://github.com/davidlueng986-alt/ml-combinatorial-search/actions/runs/47273041467/artifacts/15812241345)。ZIP SHA-256 為 `162e5ef6505554c2fd328d20ece51a2245003a674590f826ce04617e80b0faf2`。Actions 封存有保存期限。
- [永久的非空引理注入樣本](nonempty-injection/certificate.json) 包含由原 CNF 推出、經 CaDiCaL 接收的 216 條非空子句，以及可在原 CNF 重播的完整 LRAT。這是單獨的證據鏈測試。
- 權重和程式凍結於 [f28fb80](https://github.com/davidlueng986-alt/ml-combinatorial-search/commit/f28fb80c61211aed05bf58d1b7d4bbc9d07aaeed)，[新輸入和規格](../../blind/manifest.json) 鎖定於 [e25669f](https://github.com/davidlueng986-alt/ml-combinatorial-search/commit/e25669f6f556dcaeb8ff59dd43590bb867b36711)。兩個版本的 SAT 求解和模型程式相同。

使用 Python 3.12、Lean 4.19.0 及 Linux C++17 工具鏈。在凍結版 checkout 執行 benchmark 可重跑表中數字。最新 main 另可重播 Z3／CP-SAT 有限片段和非空外部引理。

```bash
git clone https://github.com/davidlueng986-alt/ml-combinatorial-search
cd ml-combinatorial-search
git checkout --detach e25669f6f556dcaeb8ff59dd43590bb867b36711
python -m pip install -r requirements.txt
export OPENBLAS_NUM_THREADS=1
bash scripts/build.sh
python -m experiments.benchmark --inputs experiments/blind --out runs/repeat \
  --weights models/parity.json --timeout 6 --modes baseline gauss rule learned frozen
python -m experiments.export_evidence --run runs/repeat --out runs/evidence
python -m mlcs verify --input experiments/blind/tseitin-104.cnf \
  --evidence runs/evidence/tseitin-104/17/learned
```

用最新 `main` 重播永久樣本。

```bash
case_dir=experiments/results/2026-12-04/nonempty-injection
python -m mlcs verify --input "$case_dir/original.cnf" --evidence "$case_dir"
python -m unittest discover -s tests -v
```
