# Project workflow

- Run the pytest suite before pushing a project update. When Chewing 0.11.0
  and the GUI dependencies are available, run the integration suite with
  `CHEWING_TWEAKER_REQUIRE_INTEGRATION=1 QT_QPA_PLATFORM=offscreen python -m pytest`.
- Commit completed, tested project updates with an English commit message
  and push them to `origin/main` (`ccs96307/chewing-tweaker`). Keep normal
  Git history and report any push or CI failure.
- Use temporary dictionaries in tests. Keep personal vocabulary, backups,
  datasets and credentials out of version control.
- Treat upstream release monitoring as read-only. Ask before upgrading
  packages, changing input-method settings, or restarting the user's
  session or computer as part of an upgrade.
