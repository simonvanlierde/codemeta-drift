# Recipes for this repo alone; the rest of the justfile comes from the project template.

# No reviewers, so the unattended Monday run is never held. The secret itself goes in by hand.
# Create the schema-watch environment for the watcher's token: deployments from main only. Safe to rerun.
watch-env:
    #!/usr/bin/env bash
    set -euo pipefail
    gh api -X PUT "repos/{owner}/{repo}/environments/schema-watch" \
        -F "deployment_branch_policy[protected_branches]=false" \
        -F "deployment_branch_policy[custom_branch_policies]=true" >/dev/null
    policies=$(gh api "repos/{owner}/{repo}/environments/schema-watch/deployment-branch-policies" --jq '.branch_policies[].name')
    if ! grep -qxF main <<<"$policies"; then
        gh api -X POST "repos/{owner}/{repo}/environments/schema-watch/deployment-branch-policies" -f name=main -f type=branch >/dev/null
    fi
    echo "Configured environment 'schema-watch'. Add the secret: gh secret set MAPPING_WATCH_TOKEN --env schema-watch"

# Run at the end of `just check`.
local-check:
    @node --test site/*.test.mjs

# Build the coverage page into _site and load it in Chromium: page errors, the matrix, sideways overflow, axe, Lookup and the theme shared with the docs.
site-smoke codemeta='../codemeta':
    pnpm install --frozen-lockfile
    pnpm exec playwright install chromium
    uv run site/build.py --out _site --codemeta {{ quote(codemeta) }}
    rm -rf _site/docs && just docs && cp -R _docs _site/docs
    node --test site/smoke/

# Fails on a survivor not in tests/mutation-baseline.txt, and on a listed one that no longer
# survives, so the list stays true. Give mutmut patterns (`just mutation 'codemeta_drift.checks.x_name__mutmut_*'`)
# to mutate only those; that run fails on an unlisted survivor or a mutant with no tests, and skips the
# check for stale baseline entries, so run `just mutation` before a release.

# Mutation-test the modules in pyproject's [tool.mutmut].
# Patterns arrive as "$@", never pasted into the script: mutation-diff builds them from file names.
[positional-arguments]
mutation *names:
    #!/usr/bin/env bash
    set -euo pipefail
    # sort and comm must agree on the ǁ in class-method mutant names, so use byte order.
    export LC_ALL=C
    # mutmut reuses results from mutants/ even after the tests change, so start clean.
    rm -rf mutants
    # The patterns hold *, so keep the shell from expanding them as file names.
    set -f
    uv run mutmut run "$@"
    results=$(uv run mutmut results)
    survivors=$(sed -n 's/^ *\(.*\): survived$/\1/p' <<<"$results" | sort)
    uncovered=$(sed -n 's/^ *\(.*\): no tests$/\1/p' <<<"$results" | sort)
    listed=$(grep -v '^#' tests/mutation-baseline.txt | awk '{ print $1 }' | sort)
    new=$(comm -23 <(echo "$survivors" | sed '/^$/d') <(echo "$listed"))
    echo "$(echo "$survivors" | grep -c . || true) survivors; not in tests/mutation-baseline.txt:"
    echo "${new:-none}"
    echo "mutants with no tests (uncovered):"
    echo "${uncovered:-none}"
    if [ "$#" -eq 0 ]; then
        gone=$(comm -13 <(echo "$survivors") <(echo "$listed" | sed '/^$/d'))
        echo "listed but no longer surviving (drop them):"
        echo "${gone:-none}"
        [ -z "$new$gone" ]
    else
        [ -z "$new$uncovered" ]
    fi

# The same check for the functions this branch changed since it split off a git ref (origin/main unless given).
mutation-diff base='origin/main':
    #!/usr/bin/env bash
    set -euo pipefail
    patterns=$(uv run python {{ quote(justfile_directory() / "just" / "mutation_diff.py") }} "$(git merge-base {{ quote(base) }} HEAD)")
    if [ -z "$patterns" ]; then echo "no changed function in a mutated module"; exit 0; fi
    set -f
    {{ quote(just_executable()) }} --justfile {{ quote(justfile()) }} mutation $patterns

# Write each tag's SSSOM export to a temp file and validate it with the pinned reference tool (needs network for uvx).
sssom-validate:
    #!/usr/bin/env bash
    set -euo pipefail
    out=$(mktemp -d)
    trap 'rm -rf "$out"' EXIT
    for mapping in examples/mapping-*.json; do
        uv run codemeta-drift hub sssom "$mapping" --out "$out/spokes.sssom.tsv"
        uvx --python 3.13 --from sssom==0.4.21 sssom validate "$out/spokes.sssom.tsv"
    done
