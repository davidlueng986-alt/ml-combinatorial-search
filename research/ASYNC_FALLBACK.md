# Asynchronous Heterogeneous Pipeline and Fallback

更新：2026-11-29（Asia/Taipei）。狀態：研究架構規格；尚未實作或驗收。

## 目標

追求盲測資料集獨立重跑的最佳端到端加速 **≥10^5 倍，並追求更高**，同時讓傳統 CPU 搜尋持續運行、完全不等待 GPU 推論。

這裡的「零 GPU 等待」指搜尋迴圈沒有依賴 GPU 完成的阻塞步驟；資料處理、傳播及資源競爭仍有成本。架構本身不是五個數量級加速的證據。

## 為何 fallback 需要兩層？

**第一層：立即可用的傳統動作。** Adaptive solver 在 GPU 無結果、不適用、故障或建議處理超出預算時，立即使用原有 VSIDS、lookahead 或該 solver 的傳統啟發式。

**第二層：保留完整基線的進度。** 若需要接近不退步的時間保障，另有一條從起點持續運行的、未被 ML 修改的完整 SOTA baseline。

單一搜尋切回傳統 heuristic，不能復原已改變的 partial assignment、活動分數、learned clauses、重啟與分支歷史。ML 若先把搜尋帶進很難的子樹，即使推論耗時為零，fallback 也可能比原 baseline 晚完成。重新啟動 baseline 同樣無法追回已消耗的時間。

## 元件與資源

| 元件 | 職責 | 必要隔離 |
|---|---|---|
| **B：受保護 baseline** | 固定版本、配置、編碼及 seed 的完整傳統 solver，自開始便運行 | 不等模型載入；不接受 ML 分支、引理或修改搜尋軌跡的 instrumentation |
| **A：adaptive CPU solver** | 精確搜尋，使用已就緒建議及已驗證引理；否則走傳統規則 | 不等 GPU／驗證器／佇列空間；整合工作有界 |
| **G：GPU workers** | TTO、策略／value 推論、候選解與引理生成 | 不直接改寫 A／B 狀態；GPU 初始化與資料搬運在旁路 |
| **V：候選／引理驗證 workers** | 證明或驗證引理、編碼橋接與作用域 | 不佔用基線保留資源；只把完成驗證的剪枝資訊交給 A |
| **Final verification／仲裁** | 對原題要求完成驗證，回傳先完成的有效結果 | 基線驗證具有保留服務；不能排在候選洪流後面，不能等 GPU 清理 |

B 原始進度由專用資源保護；A 可提供快照與回饋給 G。強基線不需要為 ML 反覆暫停、掃描整張公式或建立大型快照。

## 資料流

```mermaid
flowchart TD
    I["原始問題"] --> B["受保護 SOTA CPU"]
    I --> A["Adaptive CPU 搜尋"]
    A -->|"有界快照與回饋"| G["GPU TTO 與候選生成"]
    G -->|"已就緒的搜尋建議"| A
    G --> V["旁路引理驗證"]
    V -->|"已驗證且適用的引理"| A
    B --> VB["保留資源的最終驗證"]
    A --> VA["Adaptive 最終驗證"]
    VB --> R["回傳先完成驗證的結果"]
    VA --> R
```

兩條最終驗證路徑可以使用相同驗證標準，但基線服務不能被 A 的工作量餓死。未驗證的候選到達，不構成取消 B 的理由。

## A 的非阻塞決策

- 在原 solver 的合法決策位置，以有界操作檢查「已就緒」建議。
- 有效的策略建議只改變搜尋順序；仍需維持完整求解所需機制。
- 無結果、過期、不適用或超出本次整合預算，立即走傳統規則。
- 維持可用的輕量 fallback 狀態；不要求每次先做一份昂貴 lookahead，再無條件重算 ML 動作。
- 推論、模型更新、編碼轉換與 Lean 證明在 workers 執行；搜尋執行緒不等待 future、RPC、GPU event 或證明完成。

這是設計不變式；OS 排程停頓和記憶體競爭另行測量，不能把「沒有顯式 wait」當成 wall-time 零退步。

## 佇列、快照及引理

1. **有界且可丟棄。** 限制 snapshot、candidate、verified lemma 的容量與大小；滿載時跳過、合併或丟棄，不反向阻塞 CPU。建議緩衝可用 latest-ready slot；同步成本仍要實測。
2. **有界複製。** 用增量／抽樣及不可變小片段，避免整個公式的同步序列化。若無法在預算內產生一致快照，跳過這次發送，不讀取未同步的 solver 內部記憶體。
3. **版本與作用域。** 每個結果攜帶 instance hash、encoding／formula version、assumptions、任務識別與證據引用。局部引理不能無條件變成全域引理。
4. **過期與有效性分開。** 舊 branching advice 可能失效；已證全域引理不一定因 restart 失效。依證明範圍及公式關係判斷，不能只看時間戳。
5. **有界整合。** 限制每輪接收條數、literals／bytes 與處理預算；在允許的 safe point 注入。大引理可拒絕／延後；新增 propagation 和 proof logging 的成本要追蹤。
6. **正確性與效用分開。** Verified 不等於有用。已證但負效用的冗餘引理可在 A 按合法機制停用，永不寫入 B。
7. **分流與優先級。** 候選證明、已證引理、最終證據各自排程；基線完成證據不受大量候選堵塞。
8. **結果優先交付。** 一旦完成原題驗證便回傳；背景取消與清理不阻塞結果交付，其資源使用仍計入實驗。

## CUDA／推論呼叫的位置

CUDA 官方文件指出，帶 Async 名稱的 API 也可能因參數、內部資源或資料搬運發生同步／阻塞。因此把 GPU runtime、模型推論及 GPU 資料傳輸移出 CPU 搜尋執行緒；workers 自己處理這些等待，solver 只接收已就緒訊息。[1]

Streams／events 可在 GPU 工作器內組織並行，但不代表共用硬件無干擾，也不自動給 CPU 最壞完成時間保障。[2]

## 可成立的條件性時間界

定義所有時間都包含相同標準的原題最終驗證。兩條並行路線的完成時間，指各路線若未因另一方成功而被取消時的完成時間；未完成視為無窮。這是推導中的時間定義，未實際完成的路線不得填造實測時間：

- T_B：指定完整 baseline 單獨執行的完成時間。
- T_B_parallel：B 在整個系統內的完成時間。
- T_A_parallel：A 在系統內取得有效且已驗證結果的完成時間；未完成視為無窮。
- ε_resource：啟動、服務與資源干擾對 B 的額外延誤上界。
- δ_delivery：已有完整結果後的仲裁及交付延誤上界。

若能確立 T_B_parallel ≤ T_B + ε_resource，且回傳先完成者，則：

T_system ≤ min(T_B_parallel, T_A_parallel) + δ_delivery  
T_system ≤ T_B + ε_resource + δ_delivery

這是對明確假設的推導；不是本專案已驗證的實機定理。嚴格 T_system ≤ T_B 僅在相應零干擾／零交付開銷模型等額外條件下成立。

隔離涵蓋 CPU、RAM、cache／記憶體頻寬、I/O、證書驗證、GPU host threads、功率／散熱及失敗域。CPU affinity 或 priority 本身不足以證明全部資源無干擾；需要更強隔離時可把 ML／驗證 workers 放到獨立主機，並披露新增資源。

ε、δ 須有明確、有意義且事先登記的界或測量目標；不能事後把所有退步填入 ε 再宣稱原本保證成立。有限實驗只能提供該測試範圍的證據。

## 同總資源限制

保有完整 baseline 資源又運行 A／G／V，可能需要額外硬件或使用確實閒置資源。因此同時報：

1. 基線資源受保護下的完成時間與額外成本。
2. 全部資源相同時，對強傳統 solver／portfolio 的比較。

若只給 baseline 服務份額 q < 1，在工作量固定、切換不改變效率、可搶佔的理想模型下才有 T_system ≤ T_B/q + δ 型界；真實 cache／I/O 干擾下，CPU 配額本身連這個 wall-time 界都不保證。不得用此取代嚴格零退步承諾。

## 驗收情境

| 情境 | 要驗證的行為 |
|---|---|
| GPU 從未回覆／很慢／中途故障 | A fallback 持續搜尋；B 自始持續執行 |
| 模型冷啟動或 GPU 初始化很慢 | 不延後 B 啟動；載入成本照規則計時 |
| 佇列滿載、消息洪流或大快照 | 有界丟棄／跳過，不阻塞 CPU |
| 錯實例、分支假設失效、無效證據 | 拒絕不適用結果，維持原題正確性 |
| ML 建議刻意導向差的搜尋路徑 | A 可以變慢，B 仍保持獨立進度 |
| 大量正確但無效益的引理 | 有界整合，不修改 B，記錄 propagation 負擔 |
| GPU 傳輸與驗證 workers 高負載 | 檢查 B 的服務、吞吐與最終時間偏移 |
| B 或 A 先完成原題驗證 | 立即交付，不等另一條路徑退出／GPU 清理 |

尚未執行上述測試；驗收紀錄應保存於 experiments。

## 來源

[1] NVIDIA, [CUDA Runtime API: API Synchronization Behavior](https://docs.nvidia.com/cuda/cuda-runtime-api/api-sync-behavior.html)。  
[2] NVIDIA, [CUDA Programming Guide: Asynchronous Execution](https://docs.nvidia.com/cuda/cuda-programming-guide/02-basics/asynchronous-execution.html)。  
本文的 fallback 反例、競賽界及元件設計為本專案推導與提案，並非聲稱上述文件已證明本架構。
