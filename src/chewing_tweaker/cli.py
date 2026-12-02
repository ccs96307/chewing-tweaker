"""Command-line entry point for Chewing Tweaker."""

import argparse
from pathlib import Path
import sys

from .backup import snapshot
from .dictionary import TweakerError, official, pronunciation
from .environment import PACKAGE, Environment, engine_processes, package_version
from .i18n import error_text, language, translate
from .libchewing import Engine, Result
from .service import Service


def show_result(result: Result, t, *, prefix: str = "") -> str:
    order = t("frequency", "詞頻") if result.sorted_by_frequency else t("dictionary", "辭典順序")
    labels = (t("Preedit", "自動組字"), t("Enter commit", "按 Enter 送出"),
              t("Menu", "候選選單"), t("Engine verified", "引擎已驗證"))
    return "\n".join([
        f"{prefix}{labels[3]} ({order})",
        f"{labels[0]}  {result.preedit}",
        f"{labels[1]}  {result.committed}",
        f"{labels[2]}  {' → '.join(result.menu)}",
    ])


def parser(t):
    command = argparse.ArgumentParser(
        prog="chewing-tweaker",
        description=t("Inspect and customize Chewing dictionaries.", "檢視與調整新酷音辭典。"),
    )
    command.add_argument("--lang", choices=("en", "zh-TW"),
                         help=t("Interface language.", "介面語言。"))
    command.add_argument("--user-dict", type=Path,
                         help=t("User trie path. Defaults to the detected path.", "使用者詞庫路徑，預設自動選取。"))
    command.add_argument("--system-dir", type=Path,
                         help=t("Use a system dictionary directory for isolated testing.", "指定隔離測試用的系統辭典目錄。"))
    sub = command.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help=t("Show versions and paths.", "顯示版本與路徑。"))
    export = sub.add_parser("export", help=t("Export a dictionary as text.", "匯出辭典為文字。"))
    export.add_argument("dictionary", choices=("word", "tsi", "user"))
    search = sub.add_parser("search", help=t("Find entries by phrase or Bopomofo.", "依字詞或注音搜尋。"))
    search.add_argument("query", nargs="?")
    search.add_argument("--phonetic")
    candidates = sub.add_parser("candidates", help=t("Verify actual engine output.", "驗證引擎實際輸出。"))
    candidates.add_argument("--phonetic", required=True)
    candidates.add_argument("--sort", choices=("default", "off", "on", "both"), default="default")

    freq = sub.add_parser("set-frequency", help=t("Set one user frequency.", "設定一筆使用者詞頻。"))
    freq.add_argument("--frequency", required=True, type=int)
    priority = sub.add_parser("prioritize", help=t("Promote a verified single character.", "驗證並提升單字優先順序。"))
    for item in (freq, priority):
        item.add_argument("--phrase", required=True)
        item.add_argument("--phonetic", required=True)

    backup = sub.add_parser("backup", help=t("Create a private backup.", "建立私有備份。"))
    restore = sub.add_parser("restore", help=t("List or restore backups.", "列出或還原備份。"))
    restore.add_argument("backup_id", nargs="?")
    restore.add_argument("--list", action="store_true")
    for item in (backup, restore):
        item.add_argument("--target", choices=("user", "word"), default="user")
    for item in (freq, priority, restore):
        modes = item.add_mutually_exclusive_group()
        modes.add_argument("--dry-run", action="store_true",
                           help=t("Validate and preview without installation (default).", "驗證並預覽，不安裝變更（預設）。"))
        modes.add_argument("--apply", action="store_true",
                           help=t("Install after explicit confirmation.", "明確確認後安裝變更。"))
        item.add_argument("--yes", action="store_true",
                          help=t("Explicitly confirm installation with --apply.", "搭配 --apply 明確確認安裝。"))
    return command


def doctor(service, t, lang) -> int:
    print(t("User dictionary", "使用者詞庫"), service.env.user)
    print(t("User word override", "使用者字庫覆寫"), service.env.override)
    versions = {}
    for name, probe in (("chewing-cli", lambda: official("--version").strip()),
                        ("libchewing", lambda: Engine().version().decode()),
                        ("IBus Chewing", lambda: package_version("ibus-chewing"))):
        try:
            versions[name] = probe()
            print(f"{name}\t{versions[name]}")
        except TweakerError as error:
            print(f"{name}\t{error_text(lang, error)}")

    supported_tools = versions.get("chewing-cli") == f"chewing-cli {PACKAGE}"
    supported_engine = supported_tools and versions.get("libchewing") == PACKAGE
    user = snapshot(service.env.user).data
    if user is None:
        format_name = t("file does not exist", "檔案尚不存在")
        supported_format = True
    elif user.startswith(b"0") and b"\x0c\x04CHEW\x02\x01\x00" in user[:16]:
        format_name = "CHEW v0"
        supported_format = True
    else:
        format_name = t("unsupported", "不受支援")
        supported_format = False
    print(t("Detected user format", "偵測到的詞庫格式"), format_name)
    yes, no = t("available", "可用"), t("unavailable", "無法使用")
    print(t("Dictionary editing", "辭典編輯"), yes if supported_tools and supported_format else no)
    print(t("Engine verification", "引擎驗證"), yes if supported_engine and supported_format else no)
    print(t("Running input method processes", "執行中的輸入法程序"),
          ", ".join(engine_processes()) or t("none detected", "未偵測到"))
    try:
        for name, path in service.env.files().items():
            print(f"{name}\t{path}")
    except TweakerError as error:
        print(error_text(lang, error))
        return 1
    return 0 if supported_engine and supported_format else 1


def run(args, t, lang) -> int:
    if args.system_dir and not args.user_dict:
        print(t("--system-dir requires an isolated --user-dict path.", "--system-dir 須搭配隔離測試用的 --user-dict 路徑。"), file=sys.stderr)
        return 2
    service = Service(Environment.detect(args.user_dict, args.system_dir))
    if args.command == "doctor":
        return doctor(service, t, lang)
    if args.command == "export":
        sys.stdout.write(service.export(args.dictionary))
        return 0
    if args.command == "search":
        query = args.query.strip() if args.query is not None else None
        if not query and args.phonetic is None:
            print(t("Provide a phrase or --phonetic.", "請提供字詞或 --phonetic。"), file=sys.stderr)
            return 2
        phonetic = pronunciation(args.phonetic) if args.phonetic is not None else None
        results = service.search(query or None, phonetic)
        print(t("Phrase\tBopomofo\tword.dat\ttsi.dat\tUser", "字詞\t注音\t系統字庫\t系統詞庫\t使用者"))
        for (phrase, phonetic), frequencies in results.items():
            values = (str(frequencies.get(name, "–")) for name in ("word", "tsi", "user"))
            print(phrase, " ".join(phonetic), *values, sep="\t")
        return 0
    if args.command == "candidates":
        choices = {"default": (None,), "off": (False,), "on": (True,), "both": (False, True)}
        for index, setting in enumerate(choices[args.sort]):
            if index:
                print()
            print(show_result(service.candidates(pronunciation(args.phonetic), setting), t))
        return 0
    if args.command == "backup":
        print(service.backup(args.target))
        return 0

    if args.yes and not args.apply:
        print(t("--yes requires --apply.", "--yes 須搭配 --apply。"), file=sys.stderr)
        return 2
    if args.command == "restore":
        if args.list:
            if args.backup_id or args.apply:
                print(t("Use --list by itself.", "--list 請單獨使用。"), file=sys.stderr)
                return 2
            for item in service.history(args.target).list():
                print(item)
            return 0
        if not args.backup_id:
            print(t("Provide a backup ID or --list.", "請提供備份編號或 --list。"), file=sys.stderr)
            return 2
        plan = service.restore(args.target, args.backup_id)
    elif args.command == "set-frequency":
        plan = service.set_frequency(args.phrase, pronunciation(args.phonetic), args.frequency)
        print(f"{args.phrase} · {args.phonetic} · {t('User frequency', '使用者詞頻')} {args.frequency:,}")
    else:
        plan = service.prioritize(args.phrase, pronunciation(args.phonetic))
        print(show_result(plan.before, t, prefix=t("Before · ", "變更前 · ")))
        print()
        print(show_result(plan.after, t, prefix=t("After · ", "變更後 · ")))
    print(f"{t('Target', '目標')}  {plan.target}")
    if not plan.changes_file:
        print(t("No change needed.", "無須變更。"))
        return 0
    if not args.apply:
        print(t("Preview only. Use --apply to install.", "僅預覽。使用 --apply 安裝變更。"))
        return 0
    if args.system_dir and plan.target.is_relative_to(service.env.live_dir.resolve()):
        print(t("Use the detected system paths when editing the live dictionary.",
                "編輯使用中的辭典時，請使用自動偵測的系統路徑。"), file=sys.stderr)
        return 2
    if service.may_restart_ibus(plan.target):
        print(t("If Chewing is running, IBus will briefly stop and restart.",
                "若新酷音正在執行，儲存時會短暫停止並重新啟動 IBus。"))
    if not args.yes:
        token = "APPLY"
        if not sys.stdin.isatty():
            print(t("Use --apply --yes for explicit noninteractive confirmation.",
                    "非互動操作須使用 --apply --yes 確認。"), file=sys.stderr)
            return 2
        decision = input(t(f"Enter {token} to confirm: ", f"請輸入 {token} 確認："))
        if decision != token:
            print(t("Cancelled.", "已取消。"))
            return 1
    backup_id = service.apply(plan)
    if backup_id is None:
        print(t("No change needed.", "無須變更。"))
    else:
        print(t("Applied. Reversal backup", "已套用。還原用備份"), backup_id)
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    lang = language()
    for index, arg in enumerate(argv):
        if arg.startswith("--lang="):
            lang = arg.split("=", 1)[1]
        elif arg == "--lang" and index + 1 < len(argv):
            lang = argv[index + 1]

    def t(english, chinese):
        return translate(lang, english, chinese)

    try:
        return run(parser(t).parse_args(argv), t, lang)
    except (TweakerError, OSError, UnicodeError, EOFError) as error:
        print(f"{t('Error', '錯誤')} · {error_text(lang, error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
