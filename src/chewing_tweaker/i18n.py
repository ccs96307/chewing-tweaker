"""Shared English and Traditional Chinese messages."""

import os
import re

from .ibus import RestartError


def language() -> str:
    locale = next((os.environ[key] for key in ("LC_ALL", "LC_MESSAGES", "LANG")
                   if os.environ.get(key)), "")
    return "zh-TW" if locale.lower().startswith("zh") else "en"


def translate(lang: str, english: str, chinese: str) -> str:
    return chinese if lang == "zh-TW" else english


ERRORS = {
    "Enter Bopomofo syllables separated by spaces.": "請輸入注音，並以空白分隔各音節。",
    "Install chewing-tools to use chewing-cli.": "請安裝 chewing-tools，以使用 chewing-cli。",
    "Could not read the chewing-cli result.": "無法讀取 chewing-cli 的結果。",
    "The dictionary export is missing required metadata.": "辭典匯出缺少必要的中繼資料。",
    "Round-trip validation found changed entries or metadata.": "回讀驗證發現詞條或中繼資料遭變更。",
    "Round-trip validation found an unexpected entry order.": "回讀驗證發現詞條順序有異。",
    "Round-trip validation found changed binary metadata.": "回讀驗證發現二進位中繼資料遭變更。",
    "Unsupported or inconsistent CHEW v0 dictionary structure.": "CHEW v0 辭典結構不受支援或不一致。",
    "The effective CHEWING_PATH does not prioritize the user override directory.": "目前的 CHEWING_PATH 未將使用者覆寫目錄列為首選。",
    "The required libchewing C API could not be loaded.": "無法載入所需的 libchewing C API。",
    "Engine verification requires 1–11 standard keyboard syllables.": "引擎驗證需要 1 至 11 個標準鍵盤音節。",
    "The isolated system directory contains a path separator.": "隔離的系統辭典目錄名稱包含路徑分隔符號。",
    "libchewing could not create an isolated context.": "libchewing 無法建立隔離的輸入環境。",
    "Could not disable learning in the isolated context.": "無法關閉隔離環境中的自動學習。",
    "Could not set candidate frequency sorting.": "無法設定候選字詞頻排序。",
    "Could not read candidate frequency sorting.": "無法讀取候選字詞頻排序設定。",
    "libchewing rejected a standard keyboard key.": "libchewing 拒絕了標準鍵盤按鍵。",
    "libchewing rejected the first-tone key.": "libchewing 拒絕了第一聲按鍵。",
    "libchewing could not compose the requested pronunciation.": "libchewing 無法組出指定的注音。",
    "libchewing could not open the candidate menu.": "libchewing 無法開啟候選選單。",
    "libchewing returned an incomplete candidate menu.": "libchewing 傳回的候選選單不完整。",
    "libchewing rejected the Enter key.": "libchewing 拒絕了 Enter 鍵。",
    "The dictionary must be a regular file.": "辭典必須是一般檔案。",
    "The target must be a user-owned file with one hard link.": "目標必須是由目前使用者擁有且只有一個硬連結的檔案。",
    "The dictionary changed while it was being read.": "讀取時辭典已變更。",
    "The backup directory must be private and user-owned.": "備份目錄必須為目前使用者私有。",
    "Choose a user-owned dictionary outside system directories and symlinks.": "請選擇系統目錄以外、由使用者擁有的實際檔案路徑。",
    "The target directory must be user-owned.": "目標目錄必須由目前使用者擁有。",
    "Invalid backup ID.": "備份編號無效。",
    "The backup is missing or failed its integrity check.": "找不到備份，或備份未通過完整性檢查。",
    "The dictionary changed since preview. Run the command again.": "預覽後辭典已變更，請重新執行。",
    "The dictionary changed before replacement.": "辭典在替換前已變更。",
    "Automatic restart is unavailable for this engine. Close the input method engine before applying.": "此輸入法引擎無法自動重啟。請先關閉引擎，再套用變更。",
    "Could not stop the IBus session before saving.": "儲存前無法停止 IBus。",
    "Could not restore the IBus session automatically.": "無法自動恢復 IBus。",
    "The input method engine is still running. The dictionary was not replaced.": "輸入法引擎仍在執行，辭典未被替換。",
    "Dictionary discovery changed since preview. Run the command again.": "預覽後發現不同的辭典來源，請重新執行。",
    "A dependent dictionary changed since preview. Run the command again.": "預覽後有相依辭典變更，請重新執行。",
    "Candidate order changed during shutdown. Preview the change again.": "輸入法停止時候選順序已改變，請重新預覽。",
    "There is no dictionary to back up.": "沒有可備份的辭典。",
    "The requested dictionary does not exist.": "指定的辭典不存在。",
    "Use one written character per syllable, up to 11 syllables.": "每個字須對應一個音節，最多 11 個音節。",
    "Frequency must be between 0 and 9,999,999.": "詞頻必須介於 0 至 9,999,999。",
    "Open Chewing once to migrate the legacy dictionary before editing.": "請先啟動一次新酷音，轉換舊版辭典後再編輯。",
    "Open Chewing once to migrate the legacy dictionary before verification.": "請先啟動一次新酷音，轉換舊版辭典後再驗證。",
    "Verified priority changes support one character and one syllable.": "已驗證的候選優先設定支援一個字及一個音節。",
    "The active word dictionary changed while preparing the preview.": "準備預覽時，目前使用的字庫已變更。",
    "The requested character does not occur in word.dat with that pronunciation.": "字庫 word.dat 找不到符合指定讀音的字。",
    "The override changed phrase records or binary metadata.": "覆寫會改變詞條內容或二進位中繼資料。",
    "The override did not lead both composition and the default candidate menu.": "覆寫後，指定字未同時成為自動組字結果及預設候選首選。",
    "A system dictionary disappeared during discovery.": "探索路徑時發現系統辭典已不存在。",
    "The edited dictionary exceeds the CHEW trie size limit.": "編輯後的辭典超過 CHEW trie 大小上限。",
}


def error_text(lang: str, error: Exception) -> str:
    message = str(error)
    if isinstance(error, RestartError):
        lines = [translate(lang, message, ERRORS[message])]
        if error.backup_id:
            lines.insert(0, translate(lang, "Dictionary saved. Reversal backup", "辭典已儲存。還原用備份")
                         + f"  {error.backup_id}")
        if error.save_error is not None:
            lines.append(error_text(lang, error.save_error))
        lines.append(translate(lang, "Start IBus manually with", "可手動啟動 IBus") + f"\nsystemctl --user start {error.unit}")
        return "\n".join(lines)
    if lang != "zh-TW":
        return message
    if message in ERRORS:
        return ERRORS[message]
    patterns = (
        (r"Unsupported or duplicate metadata on line (.*)\.", "第 {} 行的中繼資料不受支援或重複。"),
        (r"Invalid dictionary entry on line (.*)\.", "第 {} 行的辭典詞條無效。"),
        (r"Duplicate phrase and pronunciation on line (.*)\.", "第 {} 行有重複的詞條及注音。"),
        (r"Cannot find (.*) in the Chewing data paths\.", "新酷音的資料路徑下找不到 {}。"),
        (r"Dictionary editing requires chewing-cli (.*)\.", "編輯辭典需要 chewing-cli {}。"),
        (r"Engine verification requires libchewing (.*)\.", "引擎驗證需要 libchewing {}。"),
        (r"chewing-cli (.*) rejected the dictionary \(exit (.*)\)\.", "chewing-cli {} 拒絕了辭典（結束碼 {}）。"),
    )
    for pattern, localized in patterns:
        match = re.fullmatch(pattern, message)
        if match:
            return localized.format(*match.groups())
    return message
