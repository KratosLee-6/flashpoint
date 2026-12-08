# Repository ownership

> **Public-repository status (owner decision, 2026-12-08).** The complete project was imported into this
> public repository `flashpoint` from the private development repository (called "AI--boom" below) as a
> **snapshot without commit history**. Read the rules underneath with that in mind, and keep these
> public-repository rules:
> - This repository is world-readable: never commit credentials, personal data, or server/payment
>   operations handover documents (the domain-and-server handover note was deliberately left out).
> - Public-only files (`README.md`, `VERSION.md`, `LICENSE`, `docs/`, `assets/`, `screenshots/`) differ from
>   the private repository on purpose; keep them when syncing later snapshots.
> - Website "source" links point to this repository.
> - The "闪光站防护体系" suite package (`skillhub-skill/flashpoint-defense-suite/` and its zip) is sold separately
>   and is not published here. The six component packs stay because the built-in library and the tests use them.
>   On a public checkout, 4 tests in `app/fusion/test_collision_distance.py` fail for that reason.
> - One more deliberate difference from the private repository: the `VOLC_SECRETKEY` fixture in
>   `lightpack/tests/test_retest.py` carries no `AKLT` prefix here, because GitHub push protection rejects
>   that shape whether or not the value is real. Keep this difference when syncing.

- This checkout is AI--boom: the complete AI Flashpoint product, research, UI/VI, architecture, roadmap, standalone app and delivery records belong here.
- DSH Spark plugin implementation and its companion Studio belong in https://github.com/KratosLee-6/dsh-plugin-spark. Do not treat that repository as the full product or copy its source tree here.
- Read README.md, REPOSITORY-SCOPE.md and 05_建设规划/26-产品总览与建设路线.md before cross-repository changes. Keep existing historical plans; annotate current status rather than silently rewriting past evidence.
- Keep product and plugin versions, acceptance tests and release claims separate. Reference a pinned plugin commit when planning integration; plugin CI is not full-app acceptance.
- The Tauri desktop shell and the Web app are two forms of ONE product: feature, design, goal, result and **version number must stay identical** (owner ruling 2026-09-29). `app/VERSION` is the single source for both; `app/verify_build.py` asserts it against Web (package.json / index.html footer / manifest / README) and desktop (`packages/shell/package.json`, `tauri.conf.json`, `Cargo.toml`). Change the version in `app/VERSION` only. Do not start a separate `desktop/x.y.z` version line.
- Do not copy product seed, private planning, customer material, credentials or runtime data into the public plugin repository.
- Preserve unrelated user changes. Stage only files belonging to the requested work.
- For app runtime changes, use the relevant existing tests: `node --test app/runtime.test.cjs app/app.test.cjs app/storage.test.cjs` and `python app/verify_build.py`. Documentation-only changes need link and diff checks, not invented runtime claims.

- Main-app browser regression: install locked dev dependencies in app, build with `python app/build.py --reuse-seed`, then run `npm --prefix app run test:ui`. Fixtures and screenshots must use synthetic content; never upload user browser profiles or private seed in test evidence.
