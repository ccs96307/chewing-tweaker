# Chewing Tweaker 新酷音辭典調整工具

[English](README.md)

在 Linux 搜尋新酷音辭典、設定使用者詞頻，並在隔離的 libchewing 環境中驗證候選優先順序。命令列與選用的 Qt 圖形介面共用編輯及備份功能。

## 安裝

測試環境為 Ubuntu 26.04 amd64、libchewing 與 chewing-cli 0.11.0、IBus Chewing 2.1.7。支援 Chewing 0.11.0 的 CHEW v0 辭典格式。

```sh
sudo apt install chewing-tools ibus-chewing pipx
cd ~/Projects/chewing-tweaker
pipx install .
```

如果要用圖形介面，請改用 `pipx install '.[gui]'`，再執行
`chewing-tweaker-gui --lang zh-TW`。命令列使用 `chewing-tweaker --lang zh-TW`，也可以依系統語系自動選擇。Ubuntu 的 X11 工作階段若缺少 Qt 的 xcb 相依套件，請安裝 `libxcb-cursor0`。

視窗下方的「字體大小」會即時套用，重開程式後仍會保留。

![Chewing Tweaker 預覽單字優先順序](docs/screenshot.png)

## 搜尋與檢查

```sh
chewing-tweaker doctor
chewing-tweaker search '嗎'
chewing-tweaker search --phonetic 'ㄇㄚ˙'
chewing-tweaker candidates --phonetic 'ㄇㄚ˙' --sort both
chewing-tweaker export user > user.txt
```

結果分別顯示系統字庫、系統詞庫及使用者詞頻。多音節請以空白分隔。輕聲接受 `ㄇㄚ˙` 和 `˙ㄇㄚ` 兩種寫法。匯出的文字可能含有私人詞彙。

使用 IBus 新酷音的標準鍵盤時，圖形介面的搜尋欄會直接保留輸入的注音。每個音節用聲調鍵結束，第一聲用空白鍵，再按 Enter 搜尋。切換為英文模式後，仍可正常輸入英文字母及數字。

## 預覽、套用與還原

```sh
chewing-tweaker set-frequency --phrase '嗎' --phonetic 'ㄇㄚ˙' --frequency 9999999
chewing-tweaker prioritize --phrase '嗎' --phonetic 'ㄇㄚ˙'
```

上述指令預設只預覽。要儲存變更，請加上 `--apply` 並輸入 `APPLY` 確認。非互動操作可用 `--apply --yes`。在圖形介面按「套用已驗證變更」後也會要求確認。

若新酷音正在受支援的 systemd 使用者 IBus 服務中執行，工具會暫停 IBus、確認引擎結束、備份並安裝辭典，然後重新啟動 IBus 並恢復原本的輸入法選擇。若儲存失敗，工具仍會嘗試恢復 IBus。這段時間 IBus 輸入會短暫中斷。未由 systemd 管理的 IBus 或 Fcitx 則需先手動關閉引擎。編輯離線副本時不會重啟 IBus。

`prioritize` 只支援字庫中已收錄的單字與讀音。工具會分別測試自動組字、Enter 送出及預設候選選單。三者都能把指定字放在第一位時，才允許安裝使用者的 `dictionary.d/word.dat`。字庫覆寫是完整副本，系統字庫更新後仍會優先使用這份副本。可還原最早的覆寫備份來移除副本，再以新版辭典預覽。GUI 提供「移到首選」。

```sh
chewing-tweaker backup
chewing-tweaker restore --list
chewing-tweaker restore --target word --list
chewing-tweaker restore --target word BACKUP_ID --apply
```

原始檔及其權限保存在 `${XDG_STATE_HOME:-~/.local/state}/chewing-tweaker`。首次覆寫前的備份記錄檔案不存在，因此還原這筆備份會移除覆寫檔。還原前也會建立備份。使用 `--user-dict /path/to/copy/chewing.dat` 可以指定測試用副本。

候選驗證使用標準鍵盤與全新的 libchewing 環境。連續輸入、斷詞或不同輸入法設定可能會影響結果。舊格式辭典需先由新酷音自行轉換。原創程式碼採 MIT 授權，上游程式庫與資料沿用各自的授權。本專案未隨附上游辭典或個人辭典。

研究與測試說明請參閱 [研究紀錄](docs/research.md) 和 [架構及測試](docs/architecture.md)。
